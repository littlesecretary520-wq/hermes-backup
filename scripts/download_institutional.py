"""
download_institutional.py — FinMind 三大法人日頻資料下載

使用場景：
  每日 20:00~21:00 執行（盤後 21:00 FinMind 更新完成）
  資料寫入 ~/Documents/StockInfos/Institutional/
  作為 industry_flow_analysis.py / twse_whale_analysis.py 的 primary source

資料來源：
  FinMind TaiwanStockInstitutionalInvestorsBuySell
  法人類型對應：
    Foreign_Investor     → 外資（含陸資）
    Investment_Trust     → 投信
    Dealer_self         → 自營商（自己）
    Dealer_Hedging      → 自營商（避險）
    Foreign_Dealer_Self → 外資自行

限制/注意事項：
  - FinMind 一次最多查 90 天，超出 400
  - 4xx 不重試，直接停
  - 每檔間隔 0.3s，避免速率限制
  - **只下載 STOCK_LIST_CSV 中的 35 檔法人資料，不擴充至全體市場**
    （若要覆蓋全體市場，需修改 load_stock_codes() 改用 TWSE+TPEx universe）
  - 若當日已有一份 Institutional/{date}.json，直接跳過（ idempotent）

相關檔案：
  - 輸出：~/Documents/StockInfos/Institutional/YYYYMMDD.json
  - 消費者：industry_flow_analysis.py、twse_whale_analysis.py、compute_daily_composite.py

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    Institutional/{YYYYMMDD}.json（已存在則跳過，idempotent）
  輸出：
    Institutional/{YYYYMMDD}.json → FINMIND_INST_DIR
"""

import os
import json
import ssl
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from config import FINMIND_INST_DIR, FINMIND_TOKEN, STOCK_LIST_CSV

SCRIPTS_DIR = Path(__file__).parent

API = "https://api.finmindtrade.com/api/v4/data"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def get_token() -> str:
    env_path = Path.home() / ".hermes" / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "FINMIND" in line:
                return line.split("=", 1)[1].strip()
    return os.environ.get("FINMIND_TOKEN", "")


def finmind_get(dataset: str, data_id: str, start_date: str,
                end_date: str = None, token: str = "") -> list:
    """統一的 FinMind API 呼叫。4xx → 立即停用，5xx → retry 2次。"""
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


def load_stock_codes() -> list:
    """從 StockList.csv 讀取股票代碼清單（4位數字）。"""
    codes = []
    if STOCK_LIST_CSV.exists():
        with open(STOCK_LIST_CSV, encoding="utf-8") as f:
            for line in f:
                parts = line.strip().split(",")
                if parts and parts[0].isdigit() and len(parts[0]) == 4:
                    codes.append(parts[0])
    # 補充常見大藍籌
    extra = [
        "2330", "2317", "2303", "2412", "2884", "2892", "5880",
        "2891", "2883", "2882", "2478", "2002", "1301", "1326",
        "1216", "1704", "2201", "6505", "2027", "2610", "4904",
        "2454", "2382", "3034", "2449", "2308", "2345", "3711",
        "2408", "2492", "1476", "2108", "1477", "2395", "6669",
    ]
    for c in extra:
        if c not in codes:
            codes.append(c)
    return codes


def aggregate_row(rows: list) -> dict:
    """
    將一檔股票當日所有法人類型的 rows 聚合成一筆記錄。
    輸出格式與 TWSE_3INSTI CSV 欄位對齊：
      foreign, inv, dealer, total（單位：張）
    """
    foreign = 0   # Foreign_Investor
    inv = 0       # Investment_Trust
    dealer = 0     # Dealer_self + Dealer_Hedging
    dealer_self = 0
    dealer_hedge = 0

    for r in rows:
        name = r.get("name", "")
        net = (r.get("buy", 0) or 0) - (r.get("sell", 0) or 0)
        if name == "Foreign_Investor":
            foreign = net
        elif name == "Investment_Trust":
            inv = net
        elif name == "Dealer_self":
            dealer_self = net
        elif name == "Dealer_Hedging":
            dealer_hedge = net
        elif name == "Foreign_Dealer_Self":
            foreign += net  # 歸入外資

    dealer = dealer_self + dealer_hedge
    total = foreign + inv + dealer

    return {
        "foreign": foreign,
        "inv":     inv,
        "dealer":  dealer,
        "total":   total,
    }


def main():
    today = date.today()
    token = get_token()

    if not token:
        print("  ❌ FINMIND_TOKEN 未設定，請確認 ~/.hermes/.env")
        return

    # 找最新有實值的交易日
    found_date = None
    for days_back in range(8):
        check = today - timedelta(days=days_back)
        date_str = check.strftime("%Y-%m-%d")

        # 用 2330 測試該日是否有資料
        test_rows = finmind_get(
            "TaiwanStockInstitutionalInvestorsBuySell",
            "2330", date_str, date_str, token
        )
        has_data = any(r.get("buy", 0) > 0 or r.get("sell", 0) > 0 for r in test_rows)
        if has_data:
            found_date = date_str
            print(f"  ✅ 找到 {date_str}（2330 有實值），作為基準日")
            break
        print(f"  {date_str}: 無實值，往前找...")
    else:
        print("  ⚠️ 近8天均無 FinMind 法人實值資料，結束")
        return

    date_str = found_date
    date_key = date_str.replace("-", "")  # YYYYMMDD

    # Idempotent：當日已存在則跳過
    out_path = FINMIND_INST_DIR / f"{date_key}.json"
    if out_path.exists():
        print(f"  ✅ {out_path.name} 已存在，直接結束（idempotent）")
        return

    codes = load_stock_codes()
    print(f"  共 {len(codes)} 檔待查詢（FinMind {date_str}）")

    stock_data = {}
    success = 0
    fail = 0

    for i, code in enumerate(codes, 1):
        rows = finmind_get(
            "TaiwanStockInstitutionalInvestorsBuySell",
            code, date_str, date_str, token
        )
        if rows and any(r.get("buy", 0) > 0 or r.get("sell", 0) > 0 for r in rows):
            agg = aggregate_row(rows)
            stock_data[code] = agg
            success += 1
        else:
            fail += 1

        if i % 20 == 0:
            print(f"  進度 {i}/{len(codes)}，成功 {success} 檔", flush=True)
        time.sleep(0.3)

    output = {
        "date": date_str,
        "summary": {
            "total": len(codes),
            "with_data": success,
            "failed": fail,
        },
        "stocks": stock_data,
    }

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n  ✅ 寫入：{out_path.name}（{date_str}）")
    print(f"  成功：{success} 檔｜無資料：{fail} 檔")


if __name__ == "__main__":
    print(f"\n📊 FinMind 三大法人下載｜{date.today()}")
    main()
