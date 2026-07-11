#!/usr/bin/env python3
"""
build_industry_signals.py
=========================
建立各產業的法人aggregate方向，作為市場感知回測的第三層過濾。
（時間序列邏輯已整合進 industry_flow_analysis.py；本腳本保留作為獨立工具）

邏輯：
  Level 1：大盤方向（TWII MA20 vs MA60）
  Level 2：個股法人信心分數（個股層級法人流向）
  Level 3：產業方向（該檔股票所屬產業的aggregate法人流向）

輸出：
  industry_signals_timeseries.json（Phase 2 回測滾動時間序列，與 industry_flow_analysis.py 共用同檔）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_3INSTI.*.csv       → STOCK_DIR/三大法人買賣超日報（法人日交易）
    inst_full_history.json → BACKTEST_DIR（法人歷史快取）
    StockIndustry.json      → STOCK_DIR（產業分類）
  輸出：
    industry_signals_timeseries.json → BACKTEST_DIR（與 industry_flow_analysis.py 共用）
"""

import json, os, csv, re, bisect
from collections import defaultdict
from pathlib import Path

from config import STOCK_DIR, FINMIND_INST_DIR, INDUSTRY_SIGNALS_JSON, INST_HISTORY

INDUSTRY_JSON = SI_JSON

def load_stock_industry():
    with open(INDUSTRY_JSON, encoding="utf-8") as f:
        return json.load(f)

def load_all_inst_history():
    cache = INST_HISTORY
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            return json.load(f)
    data = defaultdict(dict)
    files = sorted(
        [f for f in os.listdir(INST_DIR)
         if f.startswith("TWSE_3INSTI.") and f.endswith(".csv")],
        reverse=True)
    for fname in files:
        m = re.search(r'(\d{8})', fname)
        if not m: continue
        date_str = m.group(1)
        fpath = os.path.join(INST_DIR, fname)
        try:
            with open(fpath, encoding="utf-8-sig") as f:
                reader = csv.reader(f); next(reader); next(reader)
                for row in reader:
                    if not row or len(row) < 18: continue
                    code = row[0].strip().strip("=").strip('"').strip()
                    if not code.isdigit() or len(code) != 4: continue
                    def n(s):
                        s = s.replace(",","").strip()
                        return int(s) if s and s not in ['-',''] else 0
                    data[code][date_str] = {
                        "foreign_net": n(row[4]),
                        "inv_net":    n(row[10]),
                        "dealer_net": n(row[11]),
                        "total_net":  n(row[17]),
                    }
        except: continue
    return {code: dict(dates) for code, dates in data.items()}

def build_industry_signals(inst_history, stock_industry, lookback=5):
    """
    建立 {date_str: {industry: {total_net, score}}}
    score = 0~100（相對該產業自己的歷史）
    """
    industry_by_date = defaultdict(lambda: defaultdict(float))
    industry_all_values = defaultdict(list)

    all_inst_dates = set()
    for code, date_data in inst_history.items():
        industry = stock_industry.get(code, "其他")
        for date_str, vals in date_data.items():
            all_inst_dates.add(date_str)
            net = vals.get("total_net", 0)
            industry_by_date[date_str][industry] += net
            industry_all_values[industry].append(net)

    all_dates_sorted = sorted(all_inst_dates)

    # Compute historical median per industry (as baseline)
    industry_median = {}
    for ind, values in industry_all_values.items():
        vals = sorted(values)
        industry_median[ind] = vals[len(vals)//2] if vals else 0

    # Build signals for each date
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

            # Score relative to this industry's own median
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

def main():
    print("Building industry signals...")
    stock_industry = load_stock_industry()
    inst_history = load_all_inst_history()

    print(f"  Stock-industry: {len(stock_industry)} stocks")
    print(f"  Inst history:   {len(inst_history)} stocks")

    signals = build_industry_signals(inst_history, stock_industry, lookback=5)

    out_path = OUT_TS
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(signals, f, ensure_ascii=False)

    all_dates = sorted(signals.keys())
    industries = set()
    for d in signals.values():
        industries.update(d.keys())

    print(f"  Industry signals: {len(all_dates)} dates x {len(industries)} industries")
    print(f"  Saved: {OUT_TS}")

    # Sample
    latest = all_dates[-1]
    print(f"\n  Sample ({latest}, top industries by |net|):")
    day = signals[latest]
    top = sorted(day.items(), key=lambda x: -abs(x[1]["total_net"]))[:8]
    for ind, vals in top:
        flag = '▲' if vals['bullish'] else '▼' if vals['bearish'] else '-'
        print(f"    {ind:<16} net={vals['total_net']:>+15,} score={vals['score']} {flag}")

if __name__ == "__main__":
    main()
