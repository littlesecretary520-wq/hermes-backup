#!/usr/bin/env python3
"""
財報變動比對腳本 — 有更新才產出報告
使用 FinMind API（https://api.finmindtrade.com）免費台股數據
Token 自動從 ~/.hermes/.env 讀取（load_dotenv）

使用場景：
  每日 17:30 執行（收盘后），主動檢查 StockList 全市場財報是否有變動，
  有變動才產出差異報告並發送 Telegram，無變動則安靜结束。

限制：
  - FinMind 財報通常落後 1~2 季，資料來源為已公開揭露的最近期數據。
  - API 速率限制：全市場 1955 檔使用並發控制（max_workers=8），避免被切斷。
  - 「有更新」的定義：最新季度代號改變、當月營收有數值、關鍵比率偏離超過 5%。

輸入/輸出（使用 config 常數，不硬編碼）：
  輸入：
    StockList.csv → STOCK_LIST_CSV（股票代碼清單）
    financial_state.json → FIN_STATE_JSON（上一次執行的公司狀態）
  輸出：
    financial_diff_report.txt → FIN_DIFF_RPT（差異報告）
    financial_state.json → FIN_STATE_JSON（更新後的狀態）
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
from config import STOCK_LIST_CSV, FIN_STATE_JSON, FIN_DIFF_RPT, FINMIND_TOKEN

# 成長/價值分類（從 screen_stocks.py 共享過來）
sys.path.insert(0, str(Path(__file__).parent))
from screen_stocks import load_growth_value_sets, classify_growth_value

# ── 設定 ────────────────────────────────────────────────────────────────────
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}
API = "https://api.finmindtrade.com/api/v4/data"

# 顯著性閾值（%，超過才列入報告）
SIGNIFICANT_REV_CHANGE_PCT = 5.0   # 營收變化%
SIGNIFICANT_EPS_CHANGE     = 0.1   # EPS 絕對變化（元）
SIGNIFICANT_MARGIN_CHANGE  = 2.0   # 毛利率/營益率變化%
SIGNIFICANT_ROE_CHANGE     = 1.0   # ROE 變化%
SIGNIFICANT_PE_CHANGE      = 2.0   # P/E 變化

# API 並發數
MAX_WORKERS = 8


# ── 工具 ────────────────────────────────────────────────────────────────────

def _token():
    return FINMIND_TOKEN


def api_get(dataset: str, data_id: str, start_date: str) -> list:
    """從 FinMind 取 JSON，失敗自動重試 2 次。"""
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
                if "enum" in raw.get("detail", ""):
                    return []
                if raw.get("status") in (402, 403):
                    return []
        except Exception as e:
            err_str = str(e)
            if "402" in err_str or "403" in err_str:
                return []
            if attempt < 2:
                time.sleep(2 ** attempt)
            else:
                print(f"    ⚠️  API 失敗 [{dataset} {data_id}]: {e}", file=sys.stderr)
    return []


def to_float(v) -> float | None:
    try:
        f = float(v)
        return None if f == 0 else f
    except (TypeError, ValueError):
        return None


def pct_diff(a, b) -> float | None:
    """a 相对 b 的百分比變化，b 為基準。b=0 或 None 時回 None。"""
    if a is None or b is None or b == 0:
        return None
    return (a - b) / abs(b) * 100


def quarter_key(date_str: str) -> str:
    """'2025-03-31' → '2025Q1'"""
    parts = date_str.split("-")
    year = int(parts[0])
    month = int(parts[1])
    q = (month - 1) // 3 + 1
    return f"{year}Q{q}"


def significant_diff(new_val, old_val, threshold) -> bool:
    """判斷新舊值是否有顯著差異。None vs anything 皆視為有差異。"""
    if new_val is None and old_val is None:
        return False
    if new_val is None or old_val is None:
        return True
    return abs(new_val - old_val) >= threshold


# ── 狀態讀寫 ────────────────────────────────────────────────────────────────

def load_state(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(path: Path, state: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ── 讀股名 ─────────────────────────────────────────────────────────────────

def load_stocklist(path: Path) -> list[dict]:
    stocks = []
    with open(path, encoding="utf-8-sig") as f:
        for row in f:
            parts = row.strip().split(",")
            if len(parts) >= 2 and parts[0].isdigit() and len(parts[0]) == 4:
                stocks.append({"id": parts[0], "name": parts[1]})
    return stocks


# ── 營收分析 ────────────────────────────────────────────────────────────────

def fetch_revenue(stock_id: str) -> dict:
    """取近 14 個月月營收，回傳最新一筆。"""
    data = api_get("TaiwanStockMonthRevenue", stock_id, start_date="2024-01-01")
    if not data:
        return {}
    data.sort(key=lambda x: x["date"])
    recent = data[-14:] if len(data) >= 14 else data
    if not recent:
        return {}
    latest = recent[-1]
    return {
        "revenue": to_float(latest["revenue"]),
        "revenue_month": f"{latest['revenue_year']}/{int(latest['revenue_month']):02d}",
        "revenue_year": int(latest["revenue_year"]),
        "revenue_month_num": int(latest["revenue_month"]),
    }


# ── 季度財報分析 ────────────────────────────────────────────────────────────

def fetch_quarterly(stock_id: str) -> dict:
    """取近 8 季 IFRS 財報，回傳最新季關鍵指標。"""
    data = api_get("TaiwanStockFinancialStatements", stock_id, start_date="2023-01-01")
    if not data:
        return {}

    by_quarter = {}
    for row in data:
        d = row["date"]
        key = quarter_key(d)
        if key not in by_quarter:
            by_quarter[key] = {"date": d}
        by_quarter[key][row["type"]] = to_float(row["value"])

    quarters = sorted(by_quarter.keys())[-8:]
    if not quarters:
        return {}

    latest_q = quarters[-1]
    prev_q = quarters[-2] if len(quarters) >= 2 else None
    ly_q = quarters[-4] if len(quarters) >= 4 else None  #去年同期（落後落後）

    def val(q_key, k):
        return by_quarter.get(q_key, {}).get(k)

    # 淨利優先順序
    def net_profit(q_key):
        return (val(q_key, "TotalConsolidatedProfitForThePeriod")
                or val(q_key, "TotalConsolidatedProfit")
                or val(q_key, "IncomeAfterTaxes"))

    cur_rev = val(latest_q, "Revenue") or val(latest_q, "OperatingIncome")
    cur_gp = val(latest_q, "GrossProfit")
    cur_op = val(latest_q, "OperatingIncome")
    cur_eps = val(latest_q, "EPS") or val(latest_q, "BasicEPS") or val(latest_q, "DilutedEPS")
    equity = val(latest_q, "EquityAttributableToOwnersOfParent")

    gross_margin = (cur_gp / cur_rev * 100) if (cur_gp and cur_rev) else None
    op_margin = (cur_op / cur_rev * 100) if (cur_op and cur_rev) else None
    roe = (net_profit(latest_q) / equity * 100) if (net_profit(latest_q) and equity) else None

    # prev quarter metrics
    prev_eps = val(prev_q, "EPS") or val(prev_q, "BasicEPS") if prev_q else None
    prev_np = net_profit(prev_q) if prev_q else None
    prev_gp = val(prev_q, "GrossProfit") if prev_q else None
    prev_rev = val(prev_q, "Revenue") or val(prev_q, "OperatingIncome") if prev_q else None
    prev_op = val(prev_q, "OperatingIncome") if prev_q else None
    prev_equity = val(prev_q, "EquityAttributableToOwnersOfParent") if prev_q else None
    prev_gross_margin = (prev_gp / prev_rev * 100) if (prev_gp and prev_rev) else None
    prev_op_margin = (prev_op / prev_rev * 100) if (prev_op and prev_rev) else None
    prev_roe = (prev_np / prev_equity * 100) if (prev_np and prev_equity) else None

    return {
        "quarter": latest_q,
        "eps": cur_eps,
        "prev_eps": prev_eps,
        "net_profit": net_profit(latest_q),
        "prev_net_profit": prev_np,
        "gross_margin": gross_margin,
        "prev_gross_margin": prev_gross_margin,
        "op_margin": op_margin,
        "prev_op_margin": prev_op_margin,
        "roe": roe,
        "prev_roe": prev_roe,
        "revenue": cur_rev,
    }


# ── P/E 分析 ────────────────────────────────────────────────────────────────

def fetch_per(stock_id: str) -> dict:
    """取最新 P/E 與股價。"""
    per_data = api_get("TaiwanStockPER", stock_id, start_date="2025-01-01")
    per = None
    if per_data:
        latest_per = sorted(per_data, key=lambda x: x["date"])[-1]
        per = to_float(latest_per.get("PER"))

    import datetime as _dt
    price = None
    for days_back in range(8):
        check_date = (_dt.date.today() - _dt.timedelta(days=days_back)).isoformat()
        price_data = api_get("TaiwanStockPrice", stock_id, start_date=check_date)
        if price_data:
            latest = sorted(price_data, key=lambda x: x["date"])[-1]
            price = to_float(latest.get("close"))
            if price:
                break

    return {"price": price, "per": per}


# ── 單一股票完整抓取 ────────────────────────────────────────────────────────

def fetch_stock(stock_id: str, stock_name: str) -> dict:
    """一次抓完營收 + 季度 + P/E，休息 0.3s 友善 API。"""
    rev = fetch_revenue(stock_id)
    q = fetch_quarterly(stock_id)
    per = fetch_per(stock_id)
    time.sleep(0.3)
    return {
        "id": stock_id,
        "name": stock_name,
        "revenue": rev,
        "quarterly": q,
        "per": per,
    }


# ── 差異比對 ────────────────────────────────────────────────────────────────

def build_key_metrics(fresh: dict) -> dict:
    """把 API 回應濃縮成要比對的關鍵指標。"""
    rev = fresh.get("revenue", {})
    q = fresh.get("quarterly", {})
    per = fresh.get("per", {})
    return {
        "quarter": q.get("quarter"),
        "revenue_month": rev.get("revenue_month"),
        "revenue": rev.get("revenue"),
        "eps": q.get("eps"),
        "net_profit": q.get("net_profit"),
        "gross_margin": q.get("gross_margin"),
        "op_margin": q.get("op_margin"),
        "roe": q.get("roe"),
        "per": per.get("per"),
        "price": per.get("price"),
    }


def detect_changes(fresh: dict, prev_state: dict | None) -> dict | None:
    """
    比對新舊狀態，回傳有變動的欄位描述 dict。
    若無任何顯著變化，回傳 None。
    """
    if prev_state is None:
        # 首次執行：視為全部都是新資料，全部視為變動
        prev_state = {}

    fresh_km = build_key_metrics(fresh)
    prev_km = prev_state.get("metrics", {})

    changes = {}

    # 1. 季度代號變了（新季度財報發布）
    if fresh_km["quarter"] != prev_km.get("quarter"):
        changes["quarter"] = {
            "from": prev_km.get("quarter"),
            "to":   fresh_km["quarter"],
        }

    # 2. 營收月份變了
    if fresh_km["revenue_month"] != prev_km.get("revenue_month"):
        changes["revenue_month"] = {
            "from": prev_km.get("revenue_month"),
            "to":   fresh_km["revenue_month"],
        }

    # 3. EPS 變化（顯著閾值）
    if significant_diff(fresh_km["eps"], prev_km.get("eps"), SIGNIFICANT_EPS_CHANGE):
        changes["eps"] = {
            "from": prev_km.get("eps"),
            "to":   fresh_km["eps"],
        }

    # 4. 淨利變化（QoQ）
    prev_np = prev_km.get("net_profit")
    cur_np = fresh_km["net_profit"]
    np_diff = pct_diff(cur_np, prev_np)
    if np_diff is not None and abs(np_diff) >= SIGNIFICANT_REV_CHANGE_PCT:
        changes["net_profit"] = {"from": prev_np, "to": cur_np, "pct": np_diff}

    # 5. 毛利率變化
    if significant_diff(fresh_km["gross_margin"], prev_km.get("gross_margin"), SIGNIFICANT_MARGIN_CHANGE):
        changes["gross_margin"] = {
            "from": prev_km.get("gross_margin"),
            "to":   fresh_km["gross_margin"],
        }

    # 6. 營益率變化
    if significant_diff(fresh_km["op_margin"], prev_km.get("op_margin"), SIGNIFICANT_MARGIN_CHANGE):
        changes["op_margin"] = {
            "from": prev_km.get("op_margin"),
            "to":   fresh_km["op_margin"],
        }

    # 7. ROE 變化
    if significant_diff(fresh_km["roe"], prev_km.get("roe"), SIGNIFICANT_ROE_CHANGE):
        changes["roe"] = {
            "from": prev_km.get("roe"),
            "to":   fresh_km["roe"],
        }

    # 8. P/E 變化
    if significant_diff(fresh_km["per"], prev_km.get("per"), SIGNIFICANT_PE_CHANGE):
        changes["per"] = {
            "from": prev_km.get("per"),
            "to":   fresh_km["per"],
        }

    return changes if changes else None


# ── 報告生成 ────────────────────────────────────────────────────────────────

def fmt_val(v, suffix="", precision=2):
    if v is None:
        return "N/A"
    if isinstance(v, float):
        return f"{v:{precision}}".rstrip('0').rstrip('.') + suffix
    return str(v) + suffix


def fmt_pct(v):
    if v is None:
        return "N/A"
    sign = "+" if v > 0 else ""
    return f"{sign}{v:.1f}%".replace("+", "▲").replace("-", "▼")


def generate_report(changes_by_stock: dict, all_fresh: dict, value_set: set = None, growth_set: set = None) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = []
    lines.append(f"# 📋 財報變動報告｜{now}")
    lines.append("")
    lines.append(f"> 共偵測到 **{len(changes_by_stock)} 檔** 股票有顯著財報變動")
    lines.append("")

    for stock_id, info in sorted(changes_by_stock.items(), key=lambda x: x[1]["name"]):
        name = info["name"]
        ch = info["changes"]
        fresh = all_fresh[stock_id]
        q = fresh.get("quarterly", {})
        rev = fresh.get("revenue", {})
        per = fresh.get("per", {})
        price_str = f"${per['price']:.1f}" if per.get("price") else "N/A"
        per_str = f"P/E {per['per']:.1f}" if per.get("per") else "P/E N/A"

        # 成長/價值標籤
        label = ""
        if value_set or growth_set:
            vs = value_set or set()
            gs = growth_set or set()
            label = classify_growth_value(stock_id, vs, gs)
        label_str = f"[{label}] " if label else ""

        lines.append(f"## 【{stock_id} {name}】{label_str}{price_str}  {per_str}")
        lines.append("")

        # 季度變動
        if "quarter" in ch:
            lines.append(f"- 📅 新季度：{ch['quarter']['from']} → **{ch['quarter']['to']}**")

        # 營收月份變動
        if "revenue_month" in ch:
            lines.append(f"- 📈 營收月份：{ch['revenue_month']['from']} → **{ch['revenue_month']['to']}**")
            rev_val = rev.get("revenue")
            if rev_val:
                rev_b = rev_val / 1e9
                lines.append(f"  - 最新營收：{rev_b:.2f}B")

        # EPS
        if "eps" in ch:
            old_eps = ch["eps"]["from"]
            new_eps = ch["eps"]["to"]
            diff = (new_eps - old_eps) if (new_eps and old_eps) else None
            diff_str = f" ({diff:+.2f})" if diff else ""
            lines.append(f"- 💰 每股盈餘(EPS)：{fmt_val(old_eps,'')} → **{fmt_val(new_eps,'')}**{diff_str}")

        # 淨利 QoQ
        if "net_profit" in ch:
            np_ch = ch["net_profit"]
            np_from = np_ch["from"]
            np_to = np_ch["to"]
            pct_ch = np_ch["pct"]
            lines.append(f"- 📊 稅後淨利：{fmt_val(np_from/1e8,'億')} → **{fmt_val(np_to/1e8,'億')}** {fmt_pct(pct_ch)}（QoQ）")

        # 毛利率
        if "gross_margin" in ch:
            old_gm = ch["gross_margin"]["from"]
            new_gm = ch["gross_margin"]["to"]
            lines.append(f"- 🏭 毛利率：{fmt_val(old_gm,'%')} → **{fmt_val(new_gm,'%')}**")

        # 營益率
        if "op_margin" in ch:
            old_om = ch["op_margin"]["from"]
            new_om = ch["op_margin"]["to"]
            lines.append(f"- ⚙️ 營益率：{fmt_val(old_om,'%')} → **{fmt_val(new_om,'%')}**")

        # ROE
        if "roe" in ch:
            old_roe = ch["roe"]["from"]
            new_roe = ch["roe"]["to"]
            lines.append(f"- 📈 賺錢效率(ROE)：{fmt_val(old_roe,'%')} → **{fmt_val(new_roe,'%')}**")

        # P/E
        if "per" in ch:
            old_per = ch["per"]["from"]
            new_per = ch["per"]["to"]
            lines.append(f"- 🔄 P/E：{fmt_val(old_per,'')} → **{fmt_val(new_per,'')}**")

        lines.append("")

    return "\n".join(lines)


# ── 主程式 ──────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="財報變動比對")
    parser.add_argument("--limit", type=int, default=0, help="限制最多掃描檔數（除错用，0=不限）")
    parser.add_argument("--force", action="store_true", help="強制產出報告，不論是否有變動")
    parser.add_argument("--watchlist-only", action="store_true", help="只掃 WatchList（精簡模式）")
    args = parser.parse_args()

    # 讀取股票清單
    if args.watchlist_only:
        from config import WATCH_LIST_CSV
        stock_list = load_stocklist(WATCH_LIST_CSV)
        list_name = "WatchList"
    else:
        stock_list = load_stocklist(STOCK_LIST_CSV)
        list_name = "StockList"

    if args.limit > 0:
        stock_list = stock_list[:args.limit]

    # 讀取上次狀態
    prev_state = load_state(FIN_STATE_JSON)
    prev_run_date = prev_state.get("_meta", {}).get("last_run")

    print(f"📋 財報變動比對｜{list_name}｜共 {len(stock_list)} 檔")
    if prev_run_date:
        print(f"   上次執行：{prev_run_date}")
    print()

    # 並發抓取
    from concurrent.futures import ThreadPoolExecutor, as_completed

    all_fresh = {}
    changed_stocks = {}

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(fetch_stock, s["id"], s["name"]): s
            for s in stock_list
        }
        done = 0
        for future in as_completed(futures):
            s = futures[future]
            done += 1
            if done % 200 == 0:
                print(f"   已處理 {done}/{len(stock_list)} ...")
            try:
                result = future.result()
                all_fresh[s["id"]] = result

                # 比對
                prev_stock = prev_state.get(s["id"])
                ch = detect_changes(result, prev_stock)
                if ch is not None:
                    changed_stocks[s["id"]] = {"name": s["name"], "changes": ch}

            except Exception as e:
                print(f"   ⚠️  {s['id']} {s['name']} 失敗：{e}")

    print(f"\n   掃描完成，共 {len(changed_stocks)} 檔有變動")

    # 更新狀態檔
    new_state = {"_meta": {"last_run": datetime.datetime.now().isoformat()}}
    for sid, fresh in all_fresh.items():
        new_state[sid] = {"metrics": build_key_metrics(fresh)}
    save_state(FIN_STATE_JSON, new_state)

    # 成長/價值分類集合（給報告標籤用）
    value_set, growth_set = None, None
    if changed_stocks:
        # 只在有變動回報時才載入節省時間
        value_set, growth_set = load_growth_value_sets()

    # 產出報告
    if changed_stocks or args.force:
        report = generate_report(changed_stocks, all_fresh, value_set, growth_set)
        print("\n" + "=" * 40)
        print(report)
        print("=" * 40)

        with open(FIN_DIFF_RPT, "w", encoding="utf-8-sig") as f:
            f.write(report)
        print(f"\n💾 報告已寫入：{FIN_DIFF_RPT}")
    else:
        print("\n✅ 無顯著變動，不產出報告（安靜结束）")
        # 仍寫一個空報告方便外部確認有執行過
        with open(FIN_DIFF_RPT, "w", encoding="utf-8-sig") as f:
            f.write(f"# 📋 財報變動報告｜{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n✅ 今日無顯著變動\n")
        sys.exit(0)

    sys.exit(0)


if __name__ == "__main__":
    main()
