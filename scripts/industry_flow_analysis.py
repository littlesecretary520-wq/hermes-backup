"""
台股產業資金流向分析腳本（整合版）。

整合了 build_industry_signals.py 的時間序列邏輯，一次產出三份：
  1. industry_flow_{DATE}.txt       — 人類可讀晨報（compose_final_report.py 讀取）
  2. industry_signals_daily.json    — 每日快照（與 Phase 2 回測共用 schema）
  3. industry_signals_timeseries.json — 近 N 日滾動時間序列（Phase 2 回測專用）

使用場景：
  - 17:00 pipeline step（整合進既有的 10 步管線）
  - 或獨立 cron job：每週一至五 17:00

輸入：
  - TWSE_3INSTI.YYYYMMDD.csv（上市三大法人）
  - TPEX_3INSTI.YYYYMMDD.json（上櫃三大法人）
  - StockIndustry.json（股票→產業對照）
  - inst_full_history.json（法人歷史快取，用於時間序列 rolling 計算）

輸出（三個固定檔名）：
  - IndustryFlow/industry_flow_YYYYMMDD.txt    → INDUSTRY_FLOW_DIR（人類可讀報告）
  - industry_signals_daily.json                 → BACKTEST_DIR（即時每日快照）
  - industry_signals_timeseries.json            → BACKTEST_DIR（Phase 2 回測滾動時間序列）

限制/注意事項：
  - TPEx 三大法人需走 SSL bypass（openapi）
  - TWSE CSV 編碼：utf-8-sig（不是 cp950）
  - 产业分类以 StockIndustry.json 為準；名單外股票跳過
  - 三大法人數字有千分位逗號，需 replace

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_3INSTI.*.csv     → STOCK_DIR/三大法人買賣超日報（上市法人）
    TPEX_3INSTI.*.json   → STOCK_DIR/三大法人買賣超日報（上櫃法人）
    StockIndustry.json    → STOCK_DIR（股票→產業對照）
    inst_full_history.json → BACKTEST_DIR（法人歷史快取）
  輸出：
    IndustryFlow/industry_flow_YYYYMMDD.txt      → INDUSTRY_FLOW_DIR（人類可讀報告）
    industry_signals_daily.json                  → BACKTEST_DIR（即時每日快照）
    industry_signals_timeseries.json            → BACKTEST_DIR（滾動時間序列）
"""

import csv
import json
import os
import ssl
import urllib.request
import glob
import re
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

# ── 路徑（使用 config.py）──────────────────────────────────────────────────
from config import STOCK_DIR, BACKTEST_DIR, INDUSTRY_FLOW_DIR, INDUSTRY_SIGNALS_JSON, INDUSTRY_SIGNALS_DAILY_JSON, INST_HISTORY, FINMIND_INST_DIR
IND_JSON      = STOCK_DIR / "StockIndustry.json"
FINMIND_DIR   = FINMIND_INST_DIR
OUT_RPT       = INDUSTRY_FLOW_DIR / f"industry_flow_{datetime.now().strftime('%Y%m%d')}.txt"
OUT_DAILY     = INDUSTRY_SIGNALS_DAILY_JSON       # 新：每日快照
OUT_TS        = INDUSTRY_SIGNALS_JSON             # 新：時間序列

# ── 讀取股票→產業對照 ─────────────────────────────────────────────────────

def load_industry_map():
    """回傳 {代碼: 產業名}"""
    if not IND_JSON.exists():
        return {}
    with open(IND_JSON, encoding="utf-8") as f:
        raw = json.load(f)
    return {k: v for k, v in raw.items() if k.strip()}

# ── FinMind 三大法人讀取（Primary source，每日更新） ───────────────────────

def load_finmind_inst(date_str: str):
    """
    讀取 FinMind 三大法人日頻資料（Institutional/{date}.json）。
    date_str 格式：YYYYMMDD 或 YYYY-MM-DD 皆可。
    回傳：{code: {foreign, inv, dealer, total}}，None 表示無檔。
    """
    # 標準化為 YYYYMMDD
    ds = date_str.replace("-", "")
    path = FINMIND_DIR / f"{ds}.json"
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    result = {}
    for code, vals in data.get("stocks", {}).items():
        result[code.strip()] = vals
    return result


# ── TWSE 三大法人讀取（Fallback，週頻） ─────────────────────────────────

def load_twse_inst(date_str):
    """
    讀取 TWSE_3INSTI.{date_str}.csv，回傳 {code: {foreign, inv, dealer, total}}
    欄位：[0]代碼 [4]外陸資 [7]投信 [11]自營商 [18]三大法人合計

    若找不到精確日期的檔案，往前找最近一個。
    """
    # 先找精確對應
    pattern = STOCK_DIR / f"TWSE_3INSTI.{date_str}.csv"
    files = glob.glob(str(pattern))
    if not files:
        # 往前找最近一個 TWSE_3INSTI 檔
        all_files = glob.glob(str(STOCK_DIR / "TWSE_3INSTI.*.csv"))
        if not all_files:
            return {}
        # 取出日期，排序
        dated = []
        for f in all_files:
            m = re.search(r'TWSE_3INSTI\.(\d{8})\.csv', os.path.basename(f))
            if m and m.group(1) <= date_str:
                dated.append((m.group(1), f))
        if not dated:
            return {}
        dated.sort(key=lambda x: x[0], reverse=True)
        files = [dated[0][1]]
        print(f"  ⚠️ TWSE 無 {date_str}，使用 {dated[0][0]}")

    inst = {}
    with open(files[0], encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.reader(f)
        next(reader, None)
        for r in reader:
            if len(r) < 19:
                continue
            code_raw = r[0].strip().strip('="')
            code = code_raw.strip()
            if not code or not code.isdigit():
                continue

            def parse_int(val):
                try:
                    return int(val.replace(",", "").strip())
                except:
                    return 0

            inst[code] = {
                "foreign":  parse_int(r[4]),
                "inv":      parse_int(r[7]),
                "dealer":   parse_int(r[11]),
                "total":    parse_int(r[18]),
            }
    return inst

# ── TPEx 三大法人讀取（單日） ─────────────────────────────────────────────

def load_tpex_inst(date_str):
    """
    讀取 TPEX_3INSTI.{date_str}.json，回傳 {code: {foreign, inv, dealer, total}}
    """
    import calendar
    # 民國年→西元年
    year = int(date_str[:4]) - 1911
    month = date_str[4:6]
    day = date_str[6:8]
    roc_date = f"{year}/{month}/{day}"
    base = STOCK_DIR / "三大法人買賣超日報"
    pattern = base / f"TPEX_3INSTI.{date_str}.json"
    if not pattern.exists():
        return {}
    inst = {}
    with open(pattern, encoding="utf-8") as f:
        data = json.load(f)
    for item in data:
        if item.get("Date", "").strip() != roc_date:
            continue
        code = item.get("SecuritiesCompanyCode", "").strip()
        if not code:
            continue
        inst[code] = {
            "foreign": 0,
            "inv":     0,
            "dealer":  int(item.get("NetBuySell", 0) or 0),
            "total":   int(item.get("NetBuy", 0) or 0),
        }
    return inst

# ── 聚合各產業資金流向（近N日） ──────────────────────────────────────────

def calc_industry_flow(days=5):
    """
    聚合近 `days` 個交易日的三大法人數據，按產業分組。

    資料來源策略：
    - Primary：FinMind Institutional/{date}.json（每日更新，21:00後有資料）
    - Fallback：TWSE_3INSTI CSV（週頻，每週五更新）

    TWSE 三大法人每週僅一個檔案，因此每個日期都重複使用同一份週資料。
    FinMind 為每日獨立更新。

    回傳：{產業: {foreign_net, inv_net, dealer_net, total_net, stock_count, signal}}
    """

    industry_map = load_industry_map()
    industry_stocks = defaultdict(set)
    for code, ind in industry_map.items():
        industry_stocks[ind].add(code)
    all_industries = list(industry_stocks.keys())

    # 近 N 個交易日（包含今天）
    today = datetime.now()
    dates = []
    for i in range(0, 30):  # 從 0 開始：今天也算
        d = today - timedelta(days=i)
        if d.weekday() >= 5:
            continue
        dates.append(d.strftime("%Y%m%d"))
        if len(dates) >= days:
            break

    # TWSE：只取一次（每週更新一次，取最近有效檔）→ 當 Fallback
    twse_data = {}
    all_twse_files = glob.glob(str(STOCK_DIR / "TWSE_3INSTI.*.csv"))
    if all_twse_files:
        dated = []
        for f in all_twse_files:
            m = re.search(r'TWSE_3INSTI\.(\d{8})\.csv', os.path.basename(f))
            if m:
                dated.append((m.group(1), f))
        dated.sort(key=lambda x: x[0], reverse=True)
        twse_ds, twse_file = dated[0]
        print(f"  TWSE 法人（Fallback）：使用 {twse_ds}（週頻）")
        twse_data = load_twse_inst_raw(twse_file)
    else:
        print("  ⚠️ 無 TWSE 三大法人資料（完全依賴 FinMind）")

    # 聚合
    ind_agg = {ind: {"foreign": 0, "inv": 0, "dealer": 0, "total": 0, "stocks": set()}
               for ind in all_industries}

    finmind_sources = 0
    twse_sources = 0

    for ds in dates:
        # Primary：FinMind（YYYYMMDD 格式）
        finmind = load_finmind_inst(ds)
        if finmind:
            finmind_sources += 1
            for code, vals in finmind.items():
                ind = industry_map.get(code)
                if not ind or ind == "未分類":
                    continue
                ind_agg[ind]["foreign"] += vals.get("foreign", 0)
                ind_agg[ind]["inv"]     += vals.get("inv", 0)
                ind_agg[ind]["dealer"]  += vals.get("dealer", 0)
                ind_agg[ind]["total"]   += vals.get("total", 0)
                ind_agg[ind]["stocks"].add(code)
        else:
            # Fallback：TWSE（每個日期都加同一份週資料）
            twse_sources += 1
            for code, vals in twse_data.items():
                ind = industry_map.get(code)
                if not ind or ind == "未分類":
                    continue
                ind_agg[ind]["foreign"] += vals["foreign"]
                ind_agg[ind]["inv"]     += vals["inv"]
                ind_agg[ind]["dealer"]  += vals["dealer"]
                ind_agg[ind]["total"]   += vals["total"]
                ind_agg[ind]["stocks"].add(code)

    print(f"  資料來源：FinMind {finmind_sources} 天 × TWSE {twse_sources} 天（fallback）")
    return ind_agg


def load_twse_inst_raw(file_path):
    """給定檔案路徑，直接讀取 TWSE 法人 CSV（不回溯找檔）。"""
    inst = {}
    with open(file_path, encoding="utf-8-sig", errors="ignore") as f:
        reader = csv.reader(f)
        next(reader, None)
        for r in reader:
            if len(r) < 19:
                continue
            code = r[0].strip().strip('="').strip()
            if not code or not code.isdigit():
                continue
            def parse_int(val):
                try:
                    return int(val.replace(",", "").strip())
                except:
                    return 0
            inst[code] = {
                "foreign": parse_int(r[4]),
                "inv":     parse_int(r[7]),
                "dealer":  parse_int(r[11]),
                "total":   parse_int(r[18]),
            }
    return inst

# ── 產業訊號判斷 ─────────────────────────────────────────────────────────

def classify_signal(foreign, inv, dealer, total):
    """
    根據三大法人方向組合，給出產業訊號。
    資金流向強度分級（以 total 為主，foreign 為輔）
    """
    # 轉萬張
    total_w = total / 10000
    foreign_w = foreign / 10000

    if total_w >= 5:
        direction = "📥 主力流入"
    elif total_w <= -5:
        direction = "📤 主力流出"
    elif total_w >= 1:
        direction = "↗ 溫和買超"
    elif total_w <= -1:
        direction = "↘ 溫和賣超"
    else:
        direction = "➡ 觀望"

    # 機構共識
    signs = [1 if foreign > 0 else -1, 1 if inv > 0 else -1, 1 if dealer > 0 else -1]
    agree_count = sum(1 for s in signs if s == (1 if total > 0 else -1))
    if agree_count == 3:
        consensus = "三方共識"
    elif agree_count == 2:
        consensus = "兩方一致"
    else:
        consensus = "分歧"

    return direction, consensus, round(total_w, 1), round(foreign_w, 1)

# ── 強度評分（rank-based，0~100） ────────────────────────────────────────

def rank_score(value, all_values):
    """給定 value 和全體 list，回傳 0~100 的百分位排名分數"""
    sorted_vals = sorted(all_values)
    idx = 0
    for i, v in enumerate(sorted_vals):
        if v >= value:
            idx = i
            break
    else:
        idx = len(sorted_vals) - 1
    return round(idx / max(1, len(sorted_vals) - 1) * 100, 1)

# ── 時間序列函式（合併自 build_industry_signals.py）────────────────────────

def _load_inst_timeseries():
    """
    讀取 inst_full_history.json（法人歷史快取）。
    回傳：{code: {date_str: {foreign_net, inv_net, dealer_net, total_net}}}
    """
    import bisect
    cache = BACKTEST_DIR / "inst_full_history.json"
    if not cache.exists():
        print("  ⚠️ 無 inst_full_history.json，跳過時間序列")
        return {}
    with open(cache, encoding="utf-8") as f:
        import json as _json
        return _json.load(f)

def _build_timeseries(inst_history, industry_map, lookback=5):
    """
    建立 {date_str: {industry: {total_net, score, bullish, bearish}}}
    與 build_industry_signals.py 相同邏輯，但整合在此避免重複執行。
    """
    industry_by_date = defaultdict(lambda: defaultdict(float))
    industry_all_values = defaultdict(list)
    industry_stocks_map = defaultdict(set)

    # 建立股票→產業對照
    for code, ind in industry_map.items():
        industry_stocks_map[ind].add(code)

    all_inst_dates = set()
    for code, date_data in inst_history.items():
        industry = industry_map.get(code, "其他")
        for date_str, vals in date_data.items():
            all_inst_dates.add(date_str)
            net = vals.get("total_net", 0)
            industry_by_date[date_str][industry] += net
            industry_all_values[industry].append(net)

    all_dates_sorted = sorted(all_inst_dates)

    # 歷史中位數
    industry_median = {}
    for ind, values in industry_all_values.items():
        vals = sorted(values)
        industry_median[ind] = vals[len(vals)//2] if vals else 0

    signals = {}
    for date_str in all_dates_sorted:
        idx = all_dates_sorted.index(date_str)
        window_dates = all_dates_sorted[max(0, idx-lookback+1):idx+1]

        day_signals = {}
        for ind in industry_by_date.get(date_str, {}):
            rolling_net = sum(
                industry_by_date.get(d, {}).get(ind, 0)
                for d in window_dates
            )
            med = industry_median.get(ind, 0)
            if rolling_net > med * 1.5 and rolling_net > 0:
                score = 70
            elif rolling_net > med * 1.2 and rolling_net > 0:
                score = 60
            elif rolling_net > 0:
                score = 55
            elif rolling_net < med * 0.5 and rolling_net < 0:
                score = 30
            elif rolling_net < 0:
                score = 40
            else:
                score = 50
            day_signals[ind] = {
                "total_net": int(rolling_net),
                "score": score,
                "bullish": rolling_net > 0,
                "bearish": rolling_net < 0,
            }
        signals[date_str] = day_signals

    return signals

# ── 產出報告 ─────────────────────────────────────────────────────────────

def generate_report(ind_agg, out_path, days=5):
    """產出文字報告（.txt）+ 每日快照（.json）+ 時間序列（.json）"""

    today_str = datetime.now().strftime("%Y/%m/%d")
    weekday = ["週一","週二","週三","週四","週五","週六","週日"][datetime.now().weekday()]

    # 過濾有意義的產業（至少3檔股票）
    valid = {k: v for k, v in ind_agg.items() if len(v["stocks"]) >= 3}

    # Rank-based 分數
    totals = [v["total"] for v in valid.values()]
    foreigns = [v["foreign"] for v in valid.values()]

    rows = []
    for ind, v in valid.items():
        direction, consensus, total_w, foreign_w = classify_signal(
            v["foreign"], v["inv"], v["dealer"], v["total"]
        )
        score = rank_score(v["total"], totals)
        score_f = rank_score(v["foreign"], foreigns)
        rows.append({
            "industry":       ind,
            "stock_count":    len(v["stocks"]),
            "total_net":      total_w,
            "foreign_net":    foreign_w,
            "inv_net":        round(v["inv"] / 10000, 1),
            "dealer_net":    round(v["dealer"] / 10000, 1),
            "direction":      direction,
            "consensus":      consensus,
            "score":          score,
            "foreign_score":  score_f,
            "signal":         direction.split()[0] if direction else "➡",
        })

    # 排序：total_net 高→低
    rows.sort(key=lambda r: r["total_net"], reverse=True)

    # ── 文字報告 ──
    lines = []
    lines.append(f"## 📊 台股產業資金流向｜{today_str} {weekday}")
    lines.append("")
    lines.append(f"- 統計區間：近 {days} 個交易日")
    lines.append(f"- 單位：萬張（買超為正，賣超為負）")
    lines.append(f"- 共 {len(rows)} 個產業（樣本數≥3檔）")
    lines.append("")

    # 主榜（Markdown 表格）
    lines.append("### 產業資金流向排名")
    lines.append("")
    lines.append("| 產業 | 主力 | 外資 | 投信 | 自營 | 共識 |")
    lines.append("| --- | ---: | ---: | ---: | ---: | --- |")

    for r in rows:
        ind = r["industry"]
        if len(ind) > 12:
            ind = ind[:12] + "…"
        lines.append(
            f"| {ind} | "
            f"{r['total_net']:>+7.1f} | "
            f"{r['foreign_net']:>+7.1f} | "
            f"{r['inv_net']:>+7.1f} | "
            f"{r['dealer_net']:>+7.1f} | "
            f"{r['consensus']} |"
        )

    # 資金集中度分析
    lines.append("")
    lines.append("### 資金集中度觀察")

    pos = [r for r in rows if r["total_net"] > 0]
    neg = [r for r in rows if r["total_net"] < 0]
    top_in = pos[:3] if pos else []
    top_out = neg[-3:] if neg else []

    if top_in:
        names = "、".join([r["industry"][:8] for r in top_in])
        lines.append(f"- 📥 資金淨流入：{names}")
    if top_out:
        names = "、".join([r["industry"][:8] for r in top_out])
        lines.append(f"- 📤 資金淨流出：{names}")

    # 強弱產業
    lines.append("")
    lines.append("### 強弱產業訊號")
    strong = [r for r in rows if r["score"] >= 80]
    weak   = [r for r in rows if r["score"] <= 20]
    if strong:
        lines.append(f"- 🟢 強勢產業（score≥80）：{', '.join(r['industry'][:10] for r in strong[:5])}")
    if weak:
        lines.append(f"- 🔴 弱勢產業（score≤20）：{', '.join(r['industry'][:10] for r in weak[:5])}")

    # 法人三大機構共識與分歧
    lines.append("")
    lines.append("### 機構行為解讀")
    agree3 = [r for r in rows if r["consensus"] == "三方共識"]
    diff    = [r for r in rows if r["consensus"] == "分歧"]
    if agree3:
        buy_agree = [r for r in agree3 if r["total_net"] > 0]
        sell_agree = [r for r in agree3 if r["total_net"] < 0]
        if buy_agree:
            lines.append(f"- ✅ 三方共識偏多：{', '.join(r['industry'][:10] for r in buy_agree[:4])}")
        if sell_agree:
            lines.append(f"- ⚠️ 三方共識偏空：{', '.join(r['industry'][:10] for r in sell_agree[:4])}")
    if diff:
        lines.append(f"- ⚡ 機構分歧產業：{', '.join(r['industry'][:10] for r in diff[:4])}")

    # 預判未來
    lines.append("")
    lines.append("### 未來走向預判")
    inflow_industries = [r for r in rows if r["total_net"] > 3]
    outflow_industries = [r for r in rows if r["total_net"] < -3]
    if inflow_industries:
        names = "、".join([r["industry"][:10] for r in inflow_industries[:4]])
        lines.append(f"- 📈 持續吸金產業：{names}")
        lines.append("  → 短線有機會，可留意相關個股")
    if outflow_industries:
        names = "、".join([r["industry"][:10] for r in outflow_industries[:4]])
        lines.append(f"- 📉 持續失血產業：{names}")
        lines.append("  → 避開或等待止穩訊號")
    if not inflow_industries and not outflow_industries:
        lines.append("- ➡ 市場無明顯方向，資金分散")

    lines.append("")
    lines.append(f"- 📅 報告時間：{datetime.now().strftime('%Y/%m/%d %H:%M')}")
    lines.append("- ⚠️ 僅供參考，不構成投資建議")

    report_text = "\n".join(lines)
    INDUSTRY_FLOW_DIR.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report_text)

    # ── industry_signals_daily.json（即時每日快照）────────────────────────────
    json_daily = {}
    for r in rows:
        ind = r["industry"]
        json_daily[ind] = {
            "score":          r["score"],
            "foreign_score":  r["foreign_score"],
            "total_net":      r["total_net"],
            "foreign_net":    r["foreign_net"],
            "signal":         r["signal"],
            "consensus":      r["consensus"],
        }
    with open(OUT_DAILY, "w", encoding="utf-8") as f:
        json.dump(json_daily, f, ensure_ascii=False, indent=2)

    # ── industry_signals_timeseries.json（滾動時間序列，來自 build_industry_signals 邏輯）──
    # 合并到 industry_flow_analysis.py：讀取 inst_full_history 做滾動計算
    inst_ts = _load_inst_timeseries()
    signals_ts = _build_timeseries(inst_ts, industry_map, lookback=5)
    with open(OUT_TS, "w", encoding="utf-8") as f:
        json.dump(signals_ts, f, ensure_ascii=False)

    return report_text


# ── 主程式 ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"📊 產業資金流向分析｜{datetime.now().strftime('%Y/%m/%d %H:%M')}")
    print(f"  股票→產業對照：{IND_JSON}")

    industry_map = load_industry_map()
    print(f"  載入 {len(industry_map)} 檔的產業對照")

    ind_agg = calc_industry_flow(days=5)
    print(f"  完成 {len(ind_agg)} 個產業的資金聚合")

    report = generate_report(ind_agg, OUT_RPT, days=5)
    print(f"\n報告已寫入：{OUT_RPT}")
    print(f"每日快照已寫入：{OUT_DAILY}")
    print(f"時間序列已寫入：{OUT_TS}")
    print()
    print(report)
