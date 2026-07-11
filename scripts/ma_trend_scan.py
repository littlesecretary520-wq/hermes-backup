"""
ma_trend_scan.py — 全市場多均線趨勢掃描

使用場景：
  - 17:00 管線（run_1700_analysis_pipeline.py）Step 5
  - 讀取 history/*.json 全市場個股，
  - 篩選：MA5 > MA20 > MA60 且此條件維持 ≥10 日
  - 且 MA5 今日 > 前日（維持向上）
  - 結果寫入 SYNC_DIR / ma_trend_alert.csv

篩選邏輯：
  - 取最近 65 筆日線（確保有足夠計算 MA60 的資料）
  - 從第 65-10=55 筆開始往後檢查，找出連續滿足 MA5>MA20>MA60 的起始點
  - 起始點距今 ≥10 日 → 通過
  - 最後檢查今日 MA5 > 前日 MA5 → 維持向上

限制/注意事項：
  - ETF（00/001/002/003/004/005/006 開頭）已過濾
  - 計算失敗（資料不足）的股票略過
  - 非台股代號（無 4 碼數字）略過

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：HISTORY_DIR / {code}.json（全市場歷史股價）
  輸出：MA_TREND_CSV → SYNC_DIR / ma_trend_alert.csv
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import HISTORY_DIR, SYNC_DIR, STOCK_LIST_CSV, MA_TREND_CSV

MIN_DAYS = 10        # 條件需維持最少日數
LOOKBACK = 65        # 取最近 N 筆算均線


def load_white_list():
    """從 StockList.csv 建立白名單（股票代號集合），過濾非台股."""
    white = set()
    if STOCK_LIST_CSV.exists():
        with open(STOCK_LIST_CSV, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                c = r.get("股票代號", "").strip()
                if c and c.isdigit() and len(c) == 4:
                    white.add(c)
    return white


def simple_ma(values, n):
    """計算最近 n 筆收盤價的簡單移動平均."""
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def scan_stock(code, records):
    """
    掃描單一檔股票。

    records：依日期遞增排序的 list[dict]
    回傳：dict 或 None（不通過）
    """
    # 取最近 LOOKBACK 筆（不夠就跳過）
    recent = records[-LOOKBACK:] if len(records) >= LOOKBACK else None
    if not recent:
        return None

    closes = [float(r["close"]) for r in recent]

    # 從第 (MIN_DAYS) 天往後檢查，確認近 MIN_DAYS 日都滿足條件
    # index: recent[0] = 最舊, recent[-1] = 今日
    ma5_list  = []
    ma20_list = []
    ma60_list = []

    for i in range(MIN_DAYS - 1, len(closes)):
        w5  = closes[i - 4:i + 1]
        w20 = closes[i - 19:i + 1]
        w60 = closes[i - 59:i + 1]
        m5  = sum(w5)  / 5
        m20 = sum(w20) / 20
        m60 = sum(w60) / 60
        ma5_list.append((i, m5))
        ma20_list.append((i, m20))
        ma60_list.append((i, m60))

    # 建查詢表：index → (ma5, ma20, ma60)
    table = {}
    for (i, v) in ma5_list:
        table.setdefault(i, {})["ma5"] = v
    for (i, v) in ma20_list:
        table.setdefault(i, {})["ma20"] = v
    for (i, v) in ma60_list:
        table.setdefault(i, {})["ma60"] = v

    # 檢查最近 MIN_DAYS 日是否連續滿足 MA5 > MA20 > MA60
    last_idx = len(closes) - 1
    sustain_ok = True
    for offset in range(MIN_DAYS):
        idx = last_idx - offset
        if idx not in table:
            sustain_ok = False
            break
        row = table[idx]
        if not ("ma5" in row and "ma20" in row and "ma60" in row):
            sustain_ok = False
            break
        if not (row["ma5"] > row["ma20"] > row["ma60"]):
            sustain_ok = False
            break

    if not sustain_ok:
        return None

    # MA5 今日 > 前日（維持向上）
    ma5_today  = ma5_list[-1][1]
    ma5_prev   = ma5_list[-2][1] if len(ma5_list) >= 2 else None
    if ma5_prev is None or ma5_today <= ma5_prev:
        return None

    # 計算今日 MA5/MA20/MA60 數值
    today_row = table.get(last_idx, {})
    ma5_v  = today_row.get("ma5",  0)
    ma20_v = today_row.get("ma20", 0)
    ma60_v = today_row.get("ma60", 0)

    # 維持天數（從倒數 MIN_DAYS 起算，向前數連續）
    sustain_days = MIN_DAYS

    # 漲跌（%）
    close_today = closes[-1]
    close_1d_ago = closes[-2] if len(closes) >= 2 else close_today
    chg_pct = ((close_today - close_1d_ago) / close_1d_ago * 100) if close_1d_ago else 0

    return {
        "股票代號":   code,
        "MA5":       round(ma5_v, 2),
        "MA20":      round(ma20_v, 2),
        "MA60":      round(ma60_v, 2),
        "MA5向上":   f"+{round(ma5_today - ma5_prev, 2):.2f}",
        "收盤價":    round(close_today, 2),
        "漲跌%":    round(chg_pct, 2),
        "維持天數":  sustain_days,
    }


def main():
    print(f"── MA 趨勢掃描（MA5>MA20>MA60 維持≥{MIN_DAYS}日） ──")

    white_list = load_white_list()
    results = []

    files = list(HISTORY_DIR.glob("*.json"))
    total = len(files)
    print(f"  共 {total} 檔歷史檔，開始掃描...")

    for f in files:
        code = f.stem
        # ETF 過濾（00 開頭或名單外）
        if code.startswith(("00", "001", "002", "003", "004", "005", "006")):
            continue
        if white_list and code not in white_list:
            continue

        try:
            records = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue

        if not isinstance(records, list) or len(records) < LOOKBACK:
            continue

        result = scan_stock(code, records)
        if result:
            results.append(result)

    # 排序：維持天數降序，再收盤價降序
    results.sort(key=lambda r: (r["維持天數"], r["收盤價"]), reverse=True)

    # 寫入 CSV
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = ["股票代號", "MA5", "MA20", "MA60", "MA5向上", "收盤價", "漲跌%", "維持天數"]

    with open(MA_TREND_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    print(f"  ✅ 符合條件：{len(results)} 檔")
    if results:
        print(f"  📁 結果已寫入：{MA_TREND_CSV.name}")
        for r in results[:5]:
            print(
                f"    {r['股票代號']}  MA5={r['MA5']} MA20={r['MA20']} MA60={r['MA60']} "
                f"↑{r['MA5向上']}  收{r['收盤價']}  {r['漲跌%']:+.2f}%  維{r['維持天數']}日"
            )
        if len(results) > 5:
            print(f"    …還有 {len(results) - 5} 檔（見 CSV）")
    else:
        print("  今日無符合條件的股票")


if __name__ == "__main__":
    main()
