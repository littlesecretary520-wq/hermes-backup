#!/usr/bin/env python3
"""
國巨 StockList 財報分析腳本
使用 FinMind API（https://api.finmindtrade.com）免費台股數據
Token 自動從 ~/.hermes/.env 讀取（load_dotenv）

分析維度：
  - 月營收 YoY / QoQ 成長
  - 季度 EPS、稅後淨利
  - 毛利率、營益率趨勢
  - ROE / 負債比
  - P/E 與 P/B

使用場景：每季財報更新後主動分析，針對異常值發送摘要
限制：FinMind 財報通常落後 1~2 季（參考最新已揭露資料）
相關檔案：C:/Users/Claw/Documents/StockInfos/StockList.csv

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    StockList.csv → STOCK_DIR（股票代碼清單）
  輸出：
    analyze_financial_report.txt → SYNC_DIR（FIN_RPT）
"""

import os
import sys
import json
import time
import sqlite3
import datetime
import urllib.request
from pathlib import Path
from dotenv import load_dotenv
from config import SYNC_DIR, STOCK_DIR, FINMIND_TOKEN

# ── 設定 ────────────────────────────────────────────────────────────────────
BASE_DIR     = STOCK_DIR
STOCK_LIST   = STOCK_DIR / "StockList.csv"
OUT_REPORT   = SYNC_DIR / "analyze_financial_report.txt"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}
API = "https://api.finmindtrade.com/api/v4/data"

def _token():
    return FINMIND_TOKEN

# FinMind datasets
DS_FIN   = "TaiwanStockFinancialStatements"  # 季度財報（EPS/淨利/毛利率…）
DS_REV   = "TaiwanStockMonthRevenue"          # 月營收
DS_PER   = "TaiwanStockPER"                  # P/E、P/B
DS_PRICE = "TaiwanStockPrice"                #  股價（取最新收盤價）

# ── 工具 ────────────────────────────────────────────────────────────────────

def api_get(dataset: str, data_id: str, start_date: str) -> list:
    """從 FinMind 取 JSON，失敗自動重試 2 次。402/403 直接放棄（不重試浪費時間）。Token 自動帶入。"""
    token = _token()
    params = f"token={token}&dataset={dataset}&data_id={data_id}&start_date={start_date}"
    url = f"{API}?{params}"
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = json.loads(r.read())
                if raw.get("status") == 200:
                    return raw.get("data", [])
                # 如果是 dataset 名稱錯誤，直接回空
                if "enum" in raw.get("detail", ""):
                    return []
                # 402/403 不重試，直接放棄
                if raw.get("status") in (402, 403):
                    return []
        except Exception as e:
            err_str = str(e)
            # 402/403 不重試
            if "402" in err_str or "403" in err_str:
                return []
            if attempt < 2:
                time.sleep(2 ** attempt)
            else:
                print(f"      ⚠️  API 失敗 [{dataset} {data_id}]: {e}", file=sys.stderr)
    return []


def to_float(v) -> float | None:
    try:
        f = float(v)
        return None if f == 0 else f
    except (TypeError, ValueError):
        return None


def pct(a, b) -> str:
    """YoY / QoQ 百分比，b 為基準。"""
    if a is None or b is None or b == 0:
        return "N/A"
    diff = (a - b) / abs(b) * 100
    sign = "+" if diff > 0 else ""
    return f"{sign}{diff:.1f}%"


# ── 讀股名 ─────────────────────────────────────────────────────────────────

def load_stocklist(path: Path) -> list[dict]:
    """解析 StockList.csv，回傳 [(代號, 名稱), …]"""
    stocks = []
    with open(path, encoding="utf-8-sig") as f:
        for row in f:
            parts = row.strip().split(",")
            if len(parts) >= 2 and parts[0].isdigit() and len(parts[0]) == 4:
                stocks.append({"id": parts[0], "name": parts[1]})
    return stocks


# ── 營收分析 ────────────────────────────────────────────────────────────────

def analyze_revenue(stock_id: str) -> dict:
    """
    取近 14 個月的月營收，分析：
      - 最新月營收 & 單月 YoY
      - 近 3 月均量 vs去年同期均量（季底效應）
      - 季營收 YoY
    """
    data = api_get(DS_REV, stock_id, start_date="2024-01-01")
    if not data:
        return {}

    # 按日期排序，取最新 14 筆
    data.sort(key=lambda x: x["date"])
    recent = data[-14:] if len(data) >= 14 else data

    latest = recent[-1]
    ly_same = None  #去年同期同月
    for r in data:
        if (int(r["revenue_year"]) == int(latest.get("revenue_year", 0)) - 1 and
                r["revenue_month"] == latest["revenue_month"]):
            ly_same = r
            break

    # 近3月（可能跨年）
    last3 = recent[-3:]
    ly3 = []
    for r in data:
        if int(r["revenue_year"]) == int(latest["revenue_year"]) - 1 and \
           r["revenue_month"] in [x["revenue_month"] for x in last3]:
            ly3.append(r)
    avg3 = sum(to_float(r["revenue"]) for r in last3) / len(last3) if last3 else 0
    avg3_ly = sum(to_float(r["revenue"]) for r in ly3) / len(ly3) if ly3 else 0

    return {
        "latest_revenue":  to_float(latest["revenue"]),
        "latest_month":   f"{latest['revenue_year']}/{latest['revenue_month']:02d}",
        "yoy_revenue":     pct(to_float(latest["revenue"]), to_float(ly_same["revenue"]) if ly_same else None),
        "avg3_revenue":    avg3,
        "avg3_yoy":        pct(avg3, avg3_ly),
        "trend": "▲" if to_float(latest["revenue"]) and avg3 > avg3_ly else "▼",
    }


# ── 季度財報分析 ────────────────────────────────────────────────────────────

def analyze_financial(stock_id: str) -> dict:
    """
    取近 8 季 IFRS 財報，分析：
      - EPS（基本每股盈餘）
      - 毛利率、營益率
      - 稅後淨利 QoQ / YoY
      - ROE（權益報酬率）
    FinMind origin_name 中文對照：
      BasicEPS                    基本每股盈餘
      DilutedEPS                  稀釋每股盈餘
      GrossProfit                 營業毛利（毛額）
      OperatingIncome             營業利益
      IncomeAfterTaxes            本期淨利
      TotalConsolidatedProfit     合併總損益
      Revenue                      營業收入
      EquityAttributableToOwnersOfParent 歸屬母公司業主權益
    """
    data = api_get(DS_FIN, stock_id, start_date="2023-01-01")
    if not data:
        return {}

    # 依日期分組，每季一筆
    by_quarter = {}
    for row in data:
        d = row["date"]  # "2025-03-31"
        # 找到對應季
        month = int(d.split("-")[1])
        year  = int(d.split("-")[0])
        q = (month - 1) // 3 + 1
        key = f"{year}Q{q}"
        if key not in by_quarter:
            by_quarter[key] = {"date": d, "year": year, "q": q}
        by_quarter[key][row["type"]] = to_float(row["value"])

    quarters = sorted(by_quarter.keys())[-8:]  # 最近 8 季
    if not quarters:
        return {}

    # 取最新完整季
    latest_q = quarters[-1]
    prev_q   = quarters[-2] if len(quarters) >= 2 else None
    ly_q     = quarters[-5] if len(quarters) >= 5 else None  # 去年同期

    def val(q_key, k):
        return by_quarter.get(q_key, {}).get(k)

    def net_profit(q_key):
        # 優先用合併總損益，否則用本期淨利
        v = val(q_key, "TotalConsolidatedProfitForThePeriod") or \
            val(q_key, "TotalConsolidatedProfit") or \
            val(q_key, "IncomeAfterTaxes")
        return v

    cur_np   = net_profit(latest_q)
    prev_np  = net_profit(prev_q) if prev_q else None
    ly_np    = net_profit(ly_q) if ly_q else None

    cur_rev  = val(latest_q, "Revenue") or val(latest_q, "OperatingIncome")
    cur_gp   = val(latest_q, "GrossProfit")
    cur_op   = val(latest_q, "OperatingIncome")
    cur_eps  = val(latest_q, "EPS") or val(latest_q, "BasicEPS") or val(latest_q, "DilutedEPS")
    prev_eps = val(prev_q, "EPS") or val(prev_q, "BasicEPS") or val(prev_q, "DilutedEPS") if prev_q else None
    ly_eps   = val(ly_q, "EPS") or val(ly_q, "BasicEPS") or val(ly_q, "DilutedEPS") if ly_q else None
    equity   = val(latest_q, "EquityAttributableToOwnersOfParent")

    # 毛利率 = 毛利 / 營收
    gross_margin = (cur_gp / cur_rev * 100) if (cur_gp and cur_rev) else None
    # 營益率 = 營益 / 營收
    op_margin    = (cur_op / cur_rev * 100) if (cur_op and cur_rev) else None
    # ROE = 稅後淨利 / 歸屬母公司業主權益
    roe          = (cur_np / equity * 100) if (cur_np and equity) else None

    # ROE qoq
    def roe_of(q_key):
        np_v = net_profit(q_key)
        eq_v = val(q_key, "EquityAttributableToOwnersOfParent")
        return (np_v / eq_v * 100) if (np_v and eq_v) else None

    cur_roe_qoq = (roe - roe_of(prev_q)) if (roe and prev_q and roe_of(prev_q) is not None) else None
    roe_yoy     = (roe - roe_of(ly_q)) if (roe and ly_q and roe_of(ly_q) is not None) else None

    return {
        "quarter":        latest_q,
        "eps":            cur_eps,
        "eps_qoq":        pct(cur_eps, prev_eps) if prev_eps else "N/A",
        "eps_yoy":        pct(cur_eps, ly_eps) if ly_eps else "N/A",
        "net_profit":     cur_np,
        "net_profit_qoq": pct(cur_np, prev_np) if prev_np else "N/A",
        "net_profit_yoy": pct(cur_np, ly_np) if ly_np else "N/A",
        "gross_margin":   f"{gross_margin:.1f}%" if gross_margin else "N/A",
        "op_margin":      f"{op_margin:.1f}%" if op_margin else "N/A",
        "roe":            f"{roe:.1f}%" if roe else "N/A",
        "roe_qoq":        f"{cur_roe_qoq:+.1f}%" if cur_roe_qoq is not None else "N/A",
        "roe_yoy":        f"{roe_yoy:+.1f}%" if roe_yoy is not None else "N/A",
        "revenue":        cur_rev,
    }


# ── P/E 分析 ────────────────────────────────────────────────────────────────

def analyze_per(stock_id: str) -> dict:
    """取最新 P/E 與股價（往前找最近有交易的日期）。"""
    per_data = api_get(DS_PER, stock_id, start_date="2025-01-01")

    per = None
    if per_data:
        latest_per = sorted(per_data, key=lambda x: x["date"])[-1]
        per = to_float(latest_per.get("PER"))

    # 股價往前找最近交易日（最多往前 7 天）
    price = None
    import datetime as _dt
    for days_back in range(8):
        check_date = (_dt.date.today() - _dt.timedelta(days=days_back)).isoformat()
        price_data = api_get(DS_PRICE, stock_id, start_date=check_date)
        if price_data:
            latest = sorted(price_data, key=lambda x: x["date"])[-1]
            price = to_float(latest.get("close"))
            if price:
                break

    return {"price": price, "per": per}


# ── 主分析 ────────────────────────────────────────────────────────────────

def analyze_one(stock: dict, quiet: bool = False) -> dict:
    """對單一股票整合所有維度，回傳分析結果 dict。"""
    sid  = stock["id"]
    name = stock["name"]
    if not quiet:
        print(f"  {sid} {name}...", end="", flush=True)

    rev  = analyze_revenue(sid)
    fin  = analyze_financial(sid)
    per  = analyze_per(sid)

    if not quiet:
        print(" ✓")
    return {
        "id":      sid,
        "name":    name,
        "revenue": rev,
        "financial": fin,
        "per":     per,
    }


def print_summary(results: list[dict], quiet: bool = False):
    """輸出格式化分析報告（Markdown）。"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    out_lines = []
    out_lines.append(f"## 📊 財報分析報告｜{now}")
    out_lines.append("")

    for r in results:
        sid  = r["id"]
        name = r["name"]
        rev  = r["revenue"]
        fin  = r["financial"]
        per  = r["per"]

        # 基本行情
        price_str = f"${per['price']:.0f}" if per.get("price") else "N/A"
        per_str   = f"P/E {per['per']:.1f}" if per.get("per") else "P/E N/A"

        # 營收亮點
        rev_info = ""
        if rev:
            yoy = rev.get("yoy_revenue", "N/A")
            trend = rev.get("trend", "")
            rev_info = f"📈 營收 {rev.get('latest_month','')} {rev.get('latest_revenue',0)/1e9:.1f}B  年增 {yoy} {trend}"

        # 財務亮點（Markdown 表格）
        fin_info = ""
        if fin:
            q       = fin.get("quarter", "")
            eps     = fin.get("eps")
            eps_qoq = fin.get("eps_qoq", "N/A")
            eps_yoy = fin.get("eps_yoy", "N/A")
            np_cur  = fin.get("net_profit")
            np_qoq  = fin.get("net_profit_qoq", "N/A")
            np_yoy  = fin.get("net_profit_yoy", "N/A")
            gm      = fin.get("gross_margin", "N/A")
            roe     = fin.get("roe", "N/A")
            roe_qoq = fin.get("roe_qoq", "N/A")
            roe_yoy = fin.get("roe_yoy", "N/A")

            def fmt_chg(val):
                if val == "N/A" or val is None:
                    return "-"
                try:
                    return f"{float(val):+.1f}%"
                except (TypeError, ValueError):
                    return str(val)

            def fmt_np(v):
                if v is None:
                    return "-"
                try:
                    return f"{v/1e8:.1f}億"
                except (TypeError, ValueError):
                    return str(v)

            def clean_roe(v):
                if v == "N/A" or v is None:
                    return "-"
                if isinstance(v, str):
                    return v.replace("%", "") + "%"
                try:
                    return f"{v:.1f}%"
                except (TypeError, ValueError):
                    return str(v)

            eps_str = f"{eps:.2f}" if eps else "-"
            fin_info = (
                f"📋 {q} 財務概況\n"
                f"| 項目 | 當季 | 季增 | 年增 |\n"
                f"| :--- | ---: | ---: | ---: |\n"
                f"| 每股盈餘 | {eps_str} | {fmt_chg(eps_qoq)} | {fmt_chg(eps_yoy)} |\n"
                f"| 淨利 | {fmt_np(np_cur)} | {fmt_chg(np_qoq)} | {fmt_chg(np_yoy)} |\n"
                f"| 毛利率 | {gm} | - | - |\n"
                f"| 賺錢效率(ROE) | {clean_roe(roe)} | {fmt_chg(roe_qoq)} | {fmt_chg(roe_yoy)} |\n\n"
                f"> 每 股盈餘＝公司一年幫每股賺多少錢，越高越好  \n"
                f"> 季增＝跟上季比（正=成長）  年增＝跟去年同期比（正=比去年好）  \n"
                f"> 毛利率＝營收扣成本後的比例，越高越會賺  \n"
                f"> 賺錢效率(ROE)＝股本投資報酬率，越高越會幫股東賺錢"
            )

        out_lines.append(f"### 【{sid} {name}】{price_str}  {per_str}")
        if rev_info:
            out_lines.append(f"- {rev_info}")
        if fin_info:
            out_lines.append(f"- {fin_info}")
        if not rev_info and not fin_info:
            out_lines.append(f"- ⚠️  暫無數據")
        out_lines.append("")

    report_text = "\n".join(out_lines)
    if not quiet:
        print(report_text)
    return report_text


# ── 入口 ──────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="StockList 財報分析")
    parser.add_argument("--stocks", nargs="*", help="只分析指定代號（如 2327 2347）")
    parser.add_argument("--output-json", metavar="PATH", help="同時寫出 JSON 檔")
    parser.add_argument("--quiet", action="store_true", help="抑制進度輸出，只輸出報告")
    args = parser.parse_args()

    stocks = load_stocklist(STOCK_LIST)
    if args.stocks:
        stocks = [s for s in stocks if s["id"] in args.stocks]

    if not args.quiet:
        print(f"📋 共 {len(stocks)} 檔待分析...\n")
    results = []
    for s in stocks:
        res = analyze_one(s, quiet=args.quiet)
        results.append(res)
        time.sleep(0.5)  # 友善調 API

    print_summary(results, quiet=args.quiet)

    # 寫報告檔（Markdown）
    report_text = print_summary(results, quiet=True)
    with open(OUT_REPORT, "w", encoding="utf-8-sig") as f:
        f.write(report_text)
    print(f"\n💾 報告已寫入：{OUT_REPORT}")

    if args.output_json:
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        if not args.quiet:
            print(f"\n💾 JSON 已寫入：{args.output_json}")

    sys.exit(0)


if __name__ == "__main__":
    main()
