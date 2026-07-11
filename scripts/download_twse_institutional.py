#!/usr/bin/env python3
"""
download_twse_institutional.py — TWSE 三大法人歷史資料下載

資料來源：TWSE 開放平台（免費，無需 API key）
URL: https://www.twse.com.tw/rwd/zh/fund/T86?download=csv&date={YYYYMMDD}&selectType=ALLBUT0999

覆蓋：全部上市股票（約 1082 檔）
格式：與現有 Institutional/{date}.json 相同

用法：
  # 下載近一年歷史
  python download_twse_institutional.py --days 365

  # 下載指定日期區間
  python download_twse_institutional.py --start 2025-01-02 --end 2026-07-06
"""
import json
import ssl
import time
import argparse
import urllib.request
from datetime import date, timedelta, datetime
from pathlib import Path

# ── 路徑設定 ────────────────────────────────────────────────────────────────
OUT_DIR = None  # 動態設定（由 main 呼叫時決定）

API_URL = (
    "https://www.twse.com.tw/rwd/zh/fund/T86"
    "?download=csv&date={date}&selectType=ALLBUT0999"
)
HEADERS = {"User-Agent": "Mozilla/5.0"}
CTX = ssl._create_unverified_context()


def is_trading_day(d: date) -> bool:
    """檢查是否為台股交易日（簡化：跳過六日）"""
    return d.weekday() < 5  # 0=Mon ~ 4=Fri


def gen_date_range(start: date, end: date):
    """產生區間內所有交易日（由新到舊）"""
    d = end
    while d >= start:
        if is_trading_day(d):
            yield d
        d -= timedelta(days=1)


def download_day(d: date) -> dict | None:
    """
    下載單日 TWSE 三大法人資料。
    回傳格式與 Institutional/{date}.json 相同：
      {"date": "YYYY-MM-DD", "summary": {...}, "stocks": {stock_code: {foreign, inv, dealer, total}}}
    若失敗回傳 None。
    """
    date_str = d.strftime("%Y%m%d")  # TWSE 用 YYYYMMDD
    url = API_URL.format(date=date_str)
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            raw = r.read()
    except Exception as e:
        print(f"    HTTP error: {e}")
        return None

    # 回傳是 JSON 格式（不是 CSV）
    try:
        raw_text = raw.decode("utf-8", errors="replace")
        data = json.loads(raw_text)
    except Exception:
        print(f"    JSON parse error")
        return None

    if data.get("stat") != "OK":
        print(f"    stat={data.get('stat')}")
        return None

    fields = data.get("fields", [])
    try:
        idx_code   = fields.index("證券代號")
        idx_name   = fields.index("證券名稱")
        idx_foreign= fields.index("外陸資買賣超股數(不含外資自營商)")
        idx_inv    = fields.index("投信買賣超股數")
        idx_dealer = fields.index("自營商買賣超股數")
        idx_total  = fields.index("三大法人買賣超股數")
    except ValueError as e:
        print(f"    欄位對應錯誤: {e}")
        return None

    stocks = {}
    for row in data.get("data", []):
        if len(row) <= idx_total:
            continue
        code = row[idx_code].strip()
        if not (code.isdigit() and len(code) == 4):
            continue
        try:
            stocks[code] = {
                "foreign": int(str(row[idx_foreign]).replace(",", "").strip()),
                "inv":     int(str(row[idx_inv]).replace(",", "").strip()),
                "dealer":  int(str(row[idx_dealer]).replace(",", "").strip()),
                "total":   int(str(row[idx_total]).replace(",", "").strip()),
            }
        except (ValueError, TypeError):
            continue

    return {
        "date": d.strftime("%Y-%m-%d"),
        "summary": {
            "total": len(data.get("data", [])),
            "with_data": len(stocks),
            "failed": 0,
            "source": "TWSE_T86",
        },
        "stocks": stocks,
    }


def main():
    parser = argparse.ArgumentParser(description="下載 TWSE 三大法人歷史資料")
    parser.add_argument("--days", type=int, default=0,
                        help="從今天往前算多少個交易日（預設 0=下載全部）")
    parser.add_argument("--start", type=str, default="",
                        help="開始日期 YYYY-MM-DD")
    parser.add_argument("--end",   type=str, default="",
                        help="結束日期 YYYY-MM-DD（預設今天）")
    args = parser.parse_args()

    today = date.today()

    if args.start:
        start_date = datetime.strptime(args.start, "%Y-%m-%d").date()
    else:
        if args.days > 0:
            # 從今天往前數 args.days 個交易日
            count = 0
            d = today
            while count < args.days:
                if is_trading_day(d):
                    count += 1
                d -= timedelta(days=1)
            start_date = d
        else:
            start_date = today - timedelta(days=365)  # 預設一年

    end_date = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else today

    out_dir = Path(r"C:\Users\Claw\Documents\StockInfos\Institutional")
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"下載區間：{start_date} ~ {end_date}")
    print(f"輸出目錄：{out_dir}")
    print()

    trading_days = list(gen_date_range(start_date, end_date))
    total = len(trading_days)
    print(f"共 {total} 個交易日待下載")

    success = 0
    skip = 0
    fail = 0

    for i, d in enumerate(trading_days, 1):
        date_key = d.strftime("%Y%m%d")
        out_path = out_dir / f"{date_key}.json"

        if out_path.exists():
            skip += 1
            print(f"  [{i}/{total}] {d} — 已存在，跳過", flush=True)
            continue

        print(f"  [{i}/{total}] {d} 下載中...", end="\r", flush=True)
        result = download_day(d)

        if result is None:
            fail += 1
            print(f"  [{i}/{total}] {d} — ❌ 失敗")
            continue

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        success += 1
        print(f"  [{i}/{total}] {d} — ✅ {len(result['stocks'])} 檔")

        time.sleep(0.5)  # 友善爬蟲

    print()
    print(f"完成！成功 {success} ｜ 跳過 {skip} ｜ 失敗 {fail}")


if __name__ == "__main__":
    main()
