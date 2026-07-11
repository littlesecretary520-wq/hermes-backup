#!/usr/bin/env python3
"""
archive_manager.py — 本地靜態資料存檔維護

使用場景：
  - 每日排程執行，逐步建立並擴充本地歷史資料存檔
  - 「歷史不變」的資料一次下載長期使用（TaiwanStockInfo、Margin、TDCC 等）
  - 每次執行只做增量（下載尚未存在的日期/股票）

資料目錄結構：
  StockInfos/
    archive/                    ← 本地靜態存檔根目錄
      TaiwanStockInfo.json     ← 個股基本資料（全體）
      margin/                  ← 信用交易歷史（按年分目錄）
        margin_2024.json
        margin_2025.json
      short_sale/              ← 借券賣出歷史
        short_sale_2024.json
        short_sale_2025.json
      tdcc/                    ← TDCC 持股分級（全體歷史）
        tdcc_2024_Q*.csv
        tdcc_2025_Q*.csv
      twse_daily/             ← TWSE 日線存檔（替代 Yahoo Finance）
      tpex_daily/             ← TPEx 日線存檔

資料來源：
  - TaiwanStockInfo / Margin / ShortSale：FinMind API
  - TDCC：TWSE TDCC 官網（直接下載 CSV）
  - TWSE/TPEx 日線：Yahoo Finance 或 TWSE MI INDEX

限制/注意事項：
  - FinMind 有頻率限制，每次請求間隔 >= 0.2 秒
  - TDCC CSV 很大（約 2~3 MB），下載時注意網路穩定
  - TaiwanStockInfo 只需下載一次，之後只更新新上市股票
  - 所有檔案寫入前檢查是否已存在，避免重複下載浪費頻寬
"""

from __future__ import annotations
import sys, os, json, time, urllib.request, urllib.parse
from pathlib import Path
from datetime import date, datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent))
from config import FINMIND_TOKEN, STOCK_DIR

ARCHIVE_DIR = STOCK_DIR / "archive"
os.makedirs(ARCHIVE_DIR, exist_ok=True)

INFO_FILE   = ARCHIVE_DIR / "TaiwanStockInfo.json"
os.makedirs(ARCHIVE_DIR / "margin",       exist_ok=True)
os.makedirs(ARCHIVE_DIR / "short_sale",   exist_ok=True)
os.makedirs(ARCHIVE_DIR / "tdcc",         exist_ok=True)
os.makedirs(ARCHIVE_DIR / "twse_daily",   exist_ok=True)
os.makedirs(ARCHIVE_DIR / "tpex_daily",   exist_ok=True)

# ── FinMind API 通用請求 ────────────────────────────────

def finmind_get(dataset: str, data_id: str = "",
                start_date: str = "", end_date: str = "",
                token: str = "") -> list[dict]:
    """向 FinMind API 請求資料"""
    if not token:
        token = FINMIND_TOKEN
    if not token:
        print("⚠️  FINMIND_TOKEN 未設定，跳過 FinMind 資料")
        return []

    params = {"dataset": dataset, "token": token, "data_id": data_id,
              "start_date": start_date, "end_date": end_date}
    url = "https://api.finmindtrade.com/api/v4/data?" + urllib.parse.urlencode(params)

    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("status") == 200:
                    return data.get("data", [])
                print(f"  FinMind {dataset} status={data.get('status')}: {data.get('msg','')}")
                return []
        except Exception as e:
            print(f"  URL error (attempt {attempt+1}): {e}")
            time.sleep(2 ** attempt)
    return []

# ── TaiwanStockInfo（全體基本資料，一次下載）───────────────

def fetch_taiwan_stock_info(token: str) -> dict[str, dict]:
    """
    取得台灣全體股票基本資料。
    回傳 {股票代碼: {name, industry, market, listed_date, ...}}
    已存在的檔案會讀取比對，只下載新的或變動的。
    """
    existing = {}
    if INFO_FILE.exists():
        try:
            existing = json.loads(INFO_FILE.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    data = finmind_get("TaiwanStockInfo", token=token)
    if not data:
        print("⚠️  TaiwanStockInfo 無法取得，返回現有資料")
        return existing

    info_map = {}
    for row in data:
        code = str(row.get("stock_id", "")).strip()
        if not code:
            continue
        info_map[code] = {
            "name":        row.get("stock_name", ""),
            "industry":    row.get("industry", ""),
            "market":      row.get("type", ""),      # TWSE / TPEx
            "listed_date": row.get("date", ""),
            "country":     row.get("country", ""),
        }

    # 合併現有資料
    for code, info in existing.items():
        if code not in info_map:
            info_map[code] = info

    INFO_FILE.write_text(json.dumps(info_map, ensure_ascii=False), encoding="utf-8")
    print(f"✅ TaiwanStockInfo 已更新：{len(info_map)} 檔")
    return info_map

# ── TaiwanStockMargin（信用交易，按年存檔）───────────────

def fetch_margin_year(year: int, token: str) -> bool:
    """
    下載指定年度的信用交易資料。
    FinMind TaiwanStockMarginPurchaseShortSale 需指定 data_id，
    因此改用 TaiwanStockInfo archive 取得股票清單，按月分批請求。
    """
    margin_dir = ARCHIVE_DIR / "margin"
    out_file   = margin_dir / f"margin_{year}.json"

    if out_file.exists():
        print(f"  已存在，跳過：margin_{year}.json")
        return True

    # 讀取 TaiwanStockInfo 取得股票清單
    info = {}
    if INFO_FILE.exists():
        try:
            info = json.loads(INFO_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    stock_ids = list(info.keys())
    print(f"  準備下載 {len(stock_ids)} 檔的信用交易（{year}年）...")

    by_stock: dict[str, list] = {}
    errors = 0

    # 按月請求（每月一個 request，加上 data_id 參數）
    import calendar
    for month in range(1, 13):
        _, last_day = calendar.monthrange(year, month)
        start = f"{year}-{month:02d}-01"
        end   = f"{year}-{month:02d}-{last_day:02d}"

        for i, code in enumerate(stock_ids):
            params = urllib.parse.urlencode({
                "dataset": "TaiwanStockMarginPurchaseShortSale",
                "token": token,
                "data_id": code,
                "start_date": start,
                "end_date": end,
            })
            url = "https://api.finmindtrade.com/api/v4/data?" + params
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    for row in data.get("data", []):
                        sid = str(row.get("stock_id", "")).strip()
                        if not sid:
                            continue
                        by_stock.setdefault(sid, []).append({
                            "date":        row.get("date", ""),
                            "MarginBuy":   row.get("MarginBuy", 0),
                            "MarginSell":  row.get("MarginSell", 0),
                            "ShortSale":   row.get("ShortSale", 0),
                            "Underwrite":  row.get("Underwrite", 0),
                        })
            except Exception:
                errors += 1
            time.sleep(0.25)  # 速率控制
    if errors:
        print(f"  ⚠️  {errors} 檔請求失敗")
    out_file.write_text(json.dumps(by_stock, ensure_ascii=False), encoding="utf-8")
    print(f"  ✅ margin_{year}.json：{len(by_stock)} 檔股票")
    return True


def fetch_short_sale_year(year: int, token: str) -> bool:
    """
    下載指定年度的借券/議借資料。
    FinMind TaiwanStockSecuritiesLending：
      date, stock_id, transaction_type(=議借/定價/競拍), volume, fee_rate, close,
      original_return_date, original_lending_period
    """
    ss_dir   = ARCHIVE_DIR / "short_sale"
    out_file = ss_dir / f"short_sale_{year}.json"

    if out_file.exists():
        print(f"  已存在，跳過：short_sale_{year}.json")
        return True

    start = f"{year}-01-01"
    end   = f"{year}-12-31"
    data  = finmind_get("TaiwanStockSecuritiesLending",
                        start_date=start, end_date=end, token=token)

    if not data:
        print(f"  ⚠️  {year} 年 SecuritiesLending 無資料")
        return False

    by_stock: dict[str, list] = {}
    for row in data:
        code = str(row.get("stock_id", "")).strip()
        if not code:
            continue
        by_stock.setdefault(code, []).append({
            "date":               row.get("date", ""),
            "transaction_type":   row.get("transaction_type", ""),
            "volume":             row.get("volume", 0),
            "fee_rate":           row.get("fee_rate", 0),
            "close":              row.get("close", 0),
            "original_return_date": row.get("original_return_date", ""),
            "lending_period":     row.get("original_lending_period", 0),
        })

    out_file.write_text(json.dumps(by_stock, ensure_ascii=False), encoding="utf-8")
    print(f"  ✅ short_sale_{year}.json：{len(by_stock)} 檔股票")
    return True

# ── TDCC 持股分級（按季，已是 CSV 格式）─────────────────

def fetch_tdcc_quarter(year: int, quarter: int, stock_id: str = "") -> bool:
    """
    下載 TDCC 持股分級 CSV。
    stock_id 為空則下載全部（份量大）。
    回傳 True = 成功或已存在。
    """
    tdcc_dir = ARCHIVE_DIR / "tdcc"
    filename = f"TDCC_OD_{quarter}.{year}.csv" if not stock_id else f"TDCC_OD_{quarter}.{year}_{stock_id}.csv"
    out_file = tdcc_dir / filename

    if out_file.exists():
        print(f"  已存在，跳過：{filename}")
        return True

    # TWSE TDCC CSV 直接下載
    if stock_id:
        url = (f"https://www.tdcc.com.tw/smWeb/QryStockAjax.do?step=1&Stkno={stock_id}"
               f"&year={year}&qtr={quarter}")
    else:
        url = (f"https://www.tdcc.com.tw/smWeb/QryStockAjax.do?step=1&year={year}&qtr={quarter}")

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            content = resp.read().decode("utf-8")
        out_file.write_text(content, encoding="utf-8")
        size = len(content) / 1024
        print(f"  ✅ {filename}（{size:.0f} KB）")
        return True
    except Exception as e:
        print(f"  ❌ TDCC {year} Q{quarter} 失敗：{e}")
        return False

# ── TWSE/TPEx 日線存檔（用現有的 history/*.json）───────

def import_history_to_archive() -> int:
    """
    將 HISTORY_DIR/backtest/history/*.json 裡的資料，
    按上市/上櫃複製到 archive/twse_daily/ 或 archive/tpex_daily/。
    回傳匯入的檔案數。
    """
    from config import HISTORY_DIR
    hist_dir = HISTORY_DIR
    imported = 0

    for f in hist_dir.glob("*.json"):
        code = f.stem
        market = "twse_daily" if not code.startswith(("9", "7")) else "tpex_daily"
        dest_dir = ARCHIVE_DIR / market
        dest_file = dest_dir / f"{code}.json"
        if dest_file.exists():
            continue
        try:
            dest_file.write_bytes(f.read_bytes())
            imported += 1
        except Exception:
            pass

    if imported:
        print(f"✅ 匯入 {imported} 檔歷史日線到 archive/")
    return imported

# ── 主流程 ─────────────────────────────────────────────

def archive_all(years: list[int] | None = None,
               tasks: list[str] | None = None) -> dict:
    """
    執行存檔任務。
    years: 要補的年度列表，預設 [2024, 2025]
    tasks: 要執行的任務，預設全部 ["info", "margin", "short_sale", "tdcc", "import_history"]
    """
    token = FINMIND_TOKEN or os.environ.get("FINMIND_TOKEN", "")
    now   = datetime.now()
    if years is None:
        years = [2024, 2025]
        if now.year > 2025:
            years.append(now.year)
    if tasks is None:
        tasks = ["info", "margin", "short_sale", "tdcc", "import_history"]

    print(f"\n{'='*60}")
    print(f"📦 本地靜態資料存檔維護")
    print(f"   年度：{years}")
    print(f"   任務：{tasks}")
    print(f"{'='*60}\n")

    results = {}

    # 1. TaiwanStockInfo（只跑一次，不需要每年）
    if "info" in tasks and INFO_FILE.exists() is False:
        print("📥 TaiwanStockInfo（全體基本資料）...")
        results["info"] = fetch_taiwan_stock_info(token)
        time.sleep(0.5)
    elif "info" in tasks and INFO_FILE.exists():
        print(f"📋 TaiwanStockInfo 已存在（{INFO_FILE.stat().st_size//1024} KB），跳過")
        try:
            existing = json.loads(INFO_FILE.read_text(encoding="utf-8"))
            results["info"] = existing
            print(f"   現有 {len(existing)} 檔")
        except Exception:
            results["info"] = {}
    else:
        results["info"] = {}

    # 2. Margin（按年）
    if "margin" in tasks:
        print("📥 TaiwanStockMargin（信用交易）...")
        for year in years:
            fetch_margin_year(year, token)
            time.sleep(0.3)

    # 3. ShortSale（按年）
    if "short_sale" in tasks:
        print("📥 TaiwanStockShortSale（借券賣出）...")
        for year in years:
            fetch_short_sale_year(year, token)
            time.sleep(0.3)

    # 4. TDCC（按季：2024 Q1~Q4, 2025 Q1~Q4）
    if "tdcc" in tasks:
        print("📥 TDCC 持股分級...")
        for year in years:
            for q in range(1, 5):
                if year == now.year and q > (now.month - 1) // 3 + 1:
                    break  # 未來季度跳過
                fetch_tdcc_quarter(year, q)
                time.sleep(1)  # TDCC 伺服器慢

    # 5. 匯入現有歷史日線
    if "import_history" in tasks:
        print("📥 匯入現有歷史日線到 archive/...")
        n = import_history_to_archive()
        results["history_imported"] = n

    # ── 統計存檔現況 ───────────────────────────────
    print(f"\n{'='*60}")
    print("📊 存檔現況：")
    for sub in ["margin", "short_sale", "tdcc"]:
        d = ARCHIVE_DIR / sub
        files = list(d.glob("*"))
        total_mb = sum(f.stat().st_size for f in files if f.is_file()) / 1024 / 1024
        print(f"  {sub}/：{len(files)} 檔（{total_mb:.1f} MB）")

    if INFO_FILE.exists():
        size = INFO_FILE.stat().st_size / 1024
        print(f"  TaiwanStockInfo.json：{size:.0f} KB")

    for market in ["twse_daily", "tpex_daily"]:
        d = ARCHIVE_DIR / market
        files = list(d.glob("*.json"))
        total_mb = sum(f.stat().st_size for f in files if f.is_file()) / 1024 / 1024
        print(f"  {market}/：{len(files)} 檔（{total_mb:.1f} MB）")

    print(f"{'='*60}\n")
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="本地靜態資料存檔維護")
    parser.add_argument("--years", nargs="+", type=int, default=[2024, 2025],
                        help="要下載的年度")
    parser.add_argument("--tasks", nargs="+",
                        default=["info", "margin", "short_sale", "tdcc", "import_history"],
                        help="要執行的任務")
    args = parser.parse_args()
    archive_all(years=args.years, tasks=args.tasks)
