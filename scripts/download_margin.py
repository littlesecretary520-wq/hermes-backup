"""
download_margin.py — 融資融券資料下載（FinMind TaiwanStockMarginPurchaseShortSale）

使用場景：
  - 08:00 晨報管線（run_0800_pipeline.py Phase 1 step 1）
  - 資料寫入 ~/Documents/StockInfos/Margin/
  - 由 twse_whale_analysis.py 讀取（load_margin 函式），參與大戶動向分析

更新頻率：
  - 每日 08:00 執行一次（盤前），抓到最近有實值交易日（約近7日內）
  - 盤後（17:00）FinMind 也會更新，但 17:00 pipeline 目前不重跑此腳本
  - 若 FINMIND_TOKEN 未設定則跳过，不中斷管線

資料格式：
  { date: "YYYY-MM-DD", stocks: { code: { MarginPurchaseTodayBalance, ShortSaleTodayBalance, ... } }, summary: {...} }

限制/注意事項：
  - FinMind 一次最多查詢 90 天，超出會 400
  - 4xx 立即停用，不重試
  - 股票白名單改從 TWSE MI INDEX CSV 全市場解析（~1100 檔上市普通股），不再依賴 StockList.csv
  - 上櫃（TPEx）融資融券原則上可從 FinMind 取得，但名單龐大，目前僅覆蓋上市
  - 快取以「最後一筆有實值日期」命名，避免空白檔問題

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    StockList.csv → STOCK_DIR（股票代碼白名單）
  輸出：
    {YYYYMMDD}.json → MARGIN_DIR（stock_picker.py 的 load_margin() 讀取）

相關檔案：
  - 輸出：~/Documents/StockInfos/Margin/YYYYMMDD.json
  - 消費者：twse_whale_analysis.py（load_margin 函式）
"""

import os
import json
import ssl
import time
import urllib.request
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

# ── 路徑設定 ──────────────────────────────────────────
from config import MARGIN_DIR, STOCK_LIST_CSV, STOCK_DIR

SCRIPTS_DIR = Path(__file__).parent

API = "https://api.finmindtrade.com/api/v4/data"
HEADERS = {"User-Agent": "Mozilla/5.0"}

# ── Token 讀取 ─────────────────────────────────────────
def get_token() -> str:
    env_path = Path.home() / ".hermes" / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "FINMIND" in line:
                return line.split("=", 1)[1].strip()
    return os.environ.get("FINMIND_TOKEN", "")


def finmind_get(dataset: str, data_id: str, start_date: str,
                end_date: str = None, token: str = "") -> list:
    """統一的 FinMind API 呼叫。4xx → 立即停用，5xx → 可 retry。"""
    params = f"token={token}&dataset={dataset}&data_id={data_id}&start_date={start_date}"
    if end_date:
        params += f"&end_date={end_date}"
    url = f"{API}?{params}"
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                raw = json.loads(r.read())
                if raw.get("status") == 200:
                    return raw.get("data", [])
                if raw.get("status") in (400, 401, 402, 403, 422):
                    return []
        except Exception as e:
            err_str = str(e)
            if any(code in err_str for code in ("400", "401", "402", "403", "422")):
                return []
            if attempt < 2:
                time.sleep(2 ** attempt)
            else:
                return []
    return []


# ── 個股清單 ────────────────────────────────────────────

def normalize_code(raw: str) -> str:
    """6位帶前導零 → 4位；已是4位 → 直接回傳"""
    raw = raw.strip().lstrip("=").strip('"').strip()
    if len(raw) == 6 and raw.isdigit():
        return raw.lstrip("0") or raw
    if len(raw) == 4 and raw.isdigit():
        return raw
    return ""


def load_twse_codes_from_mi_index() -> list:
    """
    從 TWSE MI INDEX CSV（全市場）讀取上市普通股代碼。

    邏輯與 stock_picker.py load_twse_prices() 一致：
    - stock data 從 line ~59453 開始
    - 代號 6 位前導零 → 4 位（如 001101 → 1101）
    - 排除 ETF（009/008/007/00 開頭）
    - 排除非數字代號

    回傳：list of 4碼代號字串
    """
    files = list(STOCK_DIR.glob("TWSE_MI_INDEX.*.csv"))
    if not files:
        print("  ⚠️ TWSE_MI_INDEX CSV 未找到，退而使用 StockList.csv")
        return load_stock_codes()
    mi_csv = max(files, key=lambda p: p.stat().st_mtime)

    with open(mi_csv, encoding="utf-8-sig") as f:
        content = f.read()
    lines = content.split("\n")

    codes = []
    for line in lines[59453:]:
        l = line.strip()
        if not l:
            continue
        if any(x in l for x in ("備註", "當證券", "除境外", "除權", "除息")):
            continue
        parts = l.split('","')
        if len(parts) < 2:
            continue
        code = normalize_code(parts[0])
        if not code:
            continue
        if code.startswith(("009", "008", "007", "00")):
            continue
        codes.append(code)

    print(f"  TWSE MI INDEX 解析出 {len(codes)} 檔上市普通股")
    return codes


def load_stock_codes() -> list:
    """從 StockList.csv 讀取股票代碼清單（純數字4碼）。"""
    codes = []
    if STOCK_LIST_CSV.exists():
        with open(STOCK_LIST_CSV, encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split(",")
                if parts and parts[0].isdigit() and len(parts[0]) == 4:
                    codes.append(parts[0])
    # 加上常見大藍籌（確保主要個股都有）
    extra = ["2330", "2317", "2303", "2412", "2884", "2892", "5880",
             "2891", "2883", "2882", "2478", "2002", "1301", "1326",
             "1216", "1704", "2201", "6505", "2027", "2610", "4904"]
    for c in extra:
        if c not in codes:
            codes.append(c)
    return codes


# ── 主程式 ────────────────────────────────────────────
def main():
    today = date.today()
    token = get_token()

    # 嘗試取得今日或近期資料
    margin_data = {}  # {stock_id: {date: row}}

    # 先試當天，再試近7天
    found_date = None
    for days_back in range(8):
        check_date = today - timedelta(days=days_back)
        date_str = check_date.strftime("%Y-%m-%d")

        # 對龍頭股測試（2330）能否拿到實值
        test_rows = finmind_get(
            "TaiwanStockMarginPurchaseShortSale",
            "2330",
            date_str, date_str,
            token
        )
        real_vals = [r for r in test_rows if r.get("MarginPurchaseTodayBalance") is not None]
        if real_vals:
            found_date = date_str
            print(f"  測試 {date_str}: 有 {len(real_vals)} 筆記錄（2330示範），以此日為準")
            break
        print(f"  {date_str}: 無實值，往前找...")
    else:
        print("  ⚠️ 近8天內均無融資融券實值，可能今日非交易日")
        # 仍嘗試抓最新一筆（可能全為None）
        found_date = today.strftime("%Y-%m-%d")

    if not token:
        print("  ❌ FINMIND_TOKEN 未設定，請確認 ~/.hermes/.env")
        return

    codes = load_twse_codes_from_mi_index()
    print(f"  共 {len(codes)} 檔股票待查詢（TWSE MI INDEX 全市場）")

    success_count = 0
    fail_count = 0
    no_data_count = 0

    for i, code in enumerate(codes, 1):
        rows = finmind_get(
            "TaiwanStockMarginPurchaseShortSale",
            code,
            found_date, found_date,
            token
        )
        # 只留有實值的
        real_rows = [r for r in rows if r.get("MarginPurchaseTodayBalance") is not None or
                     r.get("ShortSaleTodayBalance") is not None]
        if rows and not real_rows:
            # 有日期但全為 None，只留一筆記錄（標記為空）
            margin_data[code] = {"date": rows[-1]["date"], "empty": True}
            no_data_count += 1
        elif real_rows:
            # 取最新一筆有實值的
            latest = real_rows[-1]
            margin_data[code] = latest
            success_count += 1
        else:
            fail_count += 1

        if i % 20 == 0:
            print(f"  進度 {i}/{len(codes)}，成功 {success_count} 檔", flush=True)
        time.sleep(0.1)  # 避免 FinMind 速率限制

    # 輸出：最後一筆有實值日期作為檔名
    out_path = MARGIN_DIR / f"{found_date.replace('-', '')}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "date": found_date,
            "stocks": margin_data,
            "summary": {
                "total": len(codes),
                "with_data": success_count,
                "empty": no_data_count,
                "failed": fail_count
            }
        }, f, ensure_ascii=False, indent=2)

    print(f"\n  ✅ 儲存：{out_path.name}（{found_date}）")
    print(f"  成功：{success_count} 檔｜空殼：{no_data_count} 檔｜失敗：{fail_count} 檔")


if __name__ == "__main__":
    print(f"\n📥  融資融券資料下載（FinMind Margin）")
    print(f"  日期：{date.today()}")
    main()
