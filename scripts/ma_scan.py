#!/usr/bin/env python3
"""
MA 起漲點掃描（每日收盤後執行）
條件：
  1. 連續5天 ma5 >= ma20 >= ma60
  2. 5天前不滿足 ma5 >= ma20 >= ma60
  3. 只掃最近一個交易日
"""

import pandas as pd
from pathlib import Path
import sys, json

DATA_DIR = Path("C:/Users/Claw/Documents/StockInfos")
OUT_DIR  = Path(__file__).parent

def fast_parse(path):
    rows = {}
    with open(path, encoding="utf-8-sig") as f:
        for l in f:
            l = l.strip()
            if not l:
                continue
            if l.startswith('="'):
                parts = l.split('","')
                if len(parts) >= 9:
                    sid = parts[0].strip('="')
                    try:
                        close = float(parts[8].replace(",",""))
                        vol = float(parts[2].replace(",","")) if len(parts) > 2 else 0.0
                        rows[sid] = {"close": close, "vol": vol, "name": parts[1]}
                    except:
                        pass
            elif l.startswith('"'):
                parts = l.split('","')
                if len(parts) >= 9:
                    sid = parts[0].strip('"')
                    try:
                        close = float(parts[8].replace(",",""))
                        vol = float(parts[2].replace(",","")) if len(parts) > 2 else 0.0
                        rows[sid] = {"close": close, "vol": vol, "name": parts[1]}
                    except:
                        pass
    return rows

def scan(closes):
    if len(closes) < 70:
        return None
    s = pd.Series(closes)
    ma5  = s.rolling(5, min_periods=5).mean()
    ma20 = s.rolling(20, min_periods=20).mean()
    ma60 = s.rolling(60, min_periods=60).mean()
    n = len(closes)
    for offset in range(5):
        idx = n - 5 + offset
        if idx < 64:
            continue
        ok5 = all(ma5.iloc[idx-d] >= ma20.iloc[idx-d] >= ma60.iloc[idx-d] for d in range(4,-1,-1))
        if not ok5:
            continue
        before = idx - 5
        if ma5.iloc[before] >= ma20.iloc[before] >= ma60.iloc[before]:
            continue
        return {
            "close": round(closes[idx], 2),
            "ma5":   round(ma5.iloc[idx], 2),
            "ma20":  round(ma20.iloc[idx], 2),
            "ma60":  round(ma60.iloc[idx], 2),
        }
    return None

def main():
    csv_files = sorted(Path(DATA_DIR).glob("TWSE_MI_INDEX.202*.csv"))
    if not csv_files:
        print("No CSV files found")
        sys.exit(1)

    price_index = {}
    all_sids = set()
    for csv_f in csv_files:
        date_str = csv_f.stem.split(".")[-1]
        rows = fast_parse(csv_f)
        if rows:
            price_index[date_str] = rows
            for sid in rows:
                all_sids.add(sid)

    dates = sorted(price_index.keys())
    sid_days = {sid: sum(1 for d in dates if sid in price_index.get(d, {})) for sid in all_sids}
    full_sids = {sid for sid, cnt in sid_days.items() if cnt >= len(dates) * 0.95}

    stock_series = {}
    for sid in full_sids:
        seq = [(d, price_index[d][sid]["close"]) for d in dates if sid in price_index[d]]
        if len(seq) >= 65:
            stock_series[sid] = seq

    scan_date = dates[-1]
    hits = []

    # 先收集所有候選的 MV5（5日均量）
    for sid, seq in stock_series.items():
        closes = [x[1] for x in seq]
        result = scan(closes)
        if result:
            # 取最近5天的成交量
            mv5 = sum(price_index[d].get(sid, {}).get("vol", 0.0)
                      for d in dates[-5:] if sid in price_index.get(d, {})) / 5.0
            name = price_index[scan_date].get(sid, {}).get("name", "")
            result["mv5"] = round(mv5, 0)
            hits.append({"stock_id": sid, "stock_name": name, **result})

    # 若超過10檔，依MV5排序取前10
    if len(hits) > 10:
        hits.sort(key=lambda x: x["mv5"], reverse=True)
        hits = hits[:10]

    # 輸出時依 MA5 排序
    hits.sort(key=lambda x: x["ma5"], reverse=True)

    out_csv = OUT_DIR / "ma_scan_latest.csv"
    pd.DataFrame(hits).to_csv(out_csv, index=False, encoding="utf-8-sig")

    # 輸出供 Hermes 呈現
    lines = [f"**MA 起漲點掃描（{scan_date}）**\n"]
    lines.append(f"符合條件：{len(hits)} 檔\n")
    lines.append("條件：連5天 ma5≥ma20≥ma60 且 5天前不滿足\n\n")
    if hits:
        lines.append("| 代號 | 名稱 | 收盤 | MA5 | MA20 | MA60 | MV5(張) |")
        lines.append("|------|------|------:|-----|------:|------:|--------:|")
        for h in hits:
            lines.append(f"| {h['stock_id']} | {h['stock_name']} | {h['close']} | {h['ma5']} | {h['ma20']} | {h['ma60']} | {int(h['mv5'])} |")
        if len(hits) > 10:
            lines.append(f"\n_...共 全{len(hits)} 檔，取 MV5 前 10 檔_")
    else:
        lines.append("_今日無符合條件的股票_")

    print("\n".join(lines))

if __name__ == "__main__":
    main()
