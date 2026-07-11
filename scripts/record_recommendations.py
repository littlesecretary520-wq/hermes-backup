"""
記錄每日推薦個股（自我成長機制第一步）。

使用場景：
  - 每天 08:30 盤前推薦腳本完成後自動執行
  - 讀取當日掃描結果，擷取推荐個股並寫入推薦記錄檔
  - 記錄：股票代號、名稱、參考價、推薦條件、訊號強度、Composite分數

輸出：
  - ~/Documents/StockInfos/recommendations_log.jsonl（一行一筆記錄）
  - 每筆記錄含 unique_id（供30天後追蹤）

相關檔案：
  - 輸入：indicators_history.csv、StockList.csv
  - 輸入：FinMind TaiwanStockPrice（當日參考價）
  - 輸出：recommendations_log.jsonl
  - 30天後：evaluate_recommendations.py 讀取此檔

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    indicators_history.csv → BACKTEST_DIR（INDICATORS_CSV，Composite 分數）
    StockList.csv         → STOCK_DIR（個股基本資料）
  輸出：
    recommendations_log.jsonl → SYNC_DIR（每日推薦記錄，evaluate_recommendations.py 讀取）
"""

import json, csv, sys, urllib.request, urllib.parse, uuid
from pathlib import Path
from datetime import datetime, date

STOCK_DIR   = Path(r"C:\Users\Claw\Documents\StockInfos")
BACKTEST    = STOCK_DIR / "backtest"
SL_PATH     = STOCK_DIR / "StockList.csv"
INDIC_CSV   = BACKTEST / "indicators_history.csv"
LOG_FILE    = STOCK_DIR / "recommendations_log.jsonl"

sys.path.insert(0, str(Path(__file__).parent))
try:
    from config import FINMIND_TOKEN
except Exception:
    FINMIND_TOKEN = ""


# ── FinMind 即時價格 ────────────────────────────────────────────────
def fetch_price(stock_id: str) -> float | None:
    """抓 FinMind 最新收盘价（當日參考價）。"""
    if not FINMIND_TOKEN:
        return None
    today = date.today().isoformat()
    params = urllib.parse.urlencode({
        "dataset": "TaiwanStockPrice",
        "data_id": stock_id,
        "token": FINMIND_TOKEN,
        "start_date": today,
        "end_date": today,
    })
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read())
        if data.get("data"):
            return float(data["data"][-1].get("close", 0))
    except Exception:
        pass
    return None


# ── 讀取 StockList ─────────────────────────────────────────────────
def load_stocklist() -> dict[str, dict]:
    """回傳 {code: {name, signal_type, params}}"""
    result = {}
    with open(SL_PATH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            code = r.get("股票代號", "").strip()
            if not code:
                continue
            result[code] = {
                "name":       r.get("股票名稱", code),
                "signal_type": r.get("首選指標", ""),
                "params":     r.get("指標參數", ""),
            }
    return result


# ── 讀取當日 Composite 分數 ───────────────────────────────────────
def load_today_composite() -> dict[str, dict]:
    """讀 indicators_history.csv，取今日 Composite 分數。"""
    comp = {}
    today = datetime.now().strftime("%Y%m%d")
    try:
        with open(INDIC_CSV, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("date", "").strip() == today:
                    code = r.get("code", "").strip()
                    comp[code] = {
                        "composite":   r.get("composite", ""),
                        "foreign_5d":  r.get("foreign_5d", ""),
                        "inst_streak": r.get("inst_streak", ""),
                        "ratio":       r.get("ratio", ""),
                    }
    except Exception:
        pass
    return comp


# ── 寫入推薦記錄 ───────────────────────────────────────────────────
def append_record(record: dict):
    """將一筆記錄附加到 jsonl 檔案。"""
    with open(LOG_FILE, "a", encoding="utf-8-sig") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main():
    stocklist = load_stocklist()
    composites = load_today_composite()
    today_str  = datetime.now().strftime("%Y-%m-%d")
    today_id   = datetime.now().strftime("%Y%m%d")

    logged = 0
    for code, info in stocklist.items():
        # 只推薦有訊號類型的（排除空值）
        if not info["signal_type"]:
            continue

        price = fetch_price(code)
        if price is None:
            # 無法取得價格，跳過（避免錯誤推薦）
            continue

        comp_data = composites.get(code, {})

        record = {
            "id":            f"rec_{today_id}_{code}",
            "date":          today_str,
            "stock_code":    code,
            "stock_name":    info["name"],
            "reference_price": round(price, 2),
            "signal_type":   info["signal_type"],
            "params":        info["params"],
            "composite":     comp_data.get("composite", ""),
            "foreign_5d":    comp_data.get("foreign_5d", ""),
            "inst_streak":   comp_data.get("inst_streak", ""),
            "ratio":         comp_data.get("ratio", ""),
            "evaluated":     False,
            "eval_date":     None,
            "eval_price":    None,
            "return_pct":    None,
            "review":        None,
        }

        append_record(record)
        logged += 1

    print(f"✅ 記錄 {logged} 檔推薦（{today_str}）")
    print(f"   記錄檔：{LOG_FILE}")


if __name__ == "__main__":
    main()
