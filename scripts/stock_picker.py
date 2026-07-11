"""
台股選股評分器：回測評分 dual-strategy（廢除 G1~G6）。

使用場景：
  - 每週一至五 08:30 盤前管線自動執行（由 run_0830_premarket_pipeline.py 呼叫）
  - 用戶說「幫我選股」「找短線進場」「長線佈局」時

篩選邏輯（dual-strategy）：
  短線：MA(5,20) 回測 → 黃金交叉過濾 → 評分排序 → Top 2
  長線：MA(20,60) 回測 → 黃金交叉過濾 → 評分排序 → Top 5
  評分 = 總報酬率% × 勝率% / 100
  （長線池會排除已入選短線的檔）

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    backtest_results.csv              → BACKTEST_DIR（MA_CROSS 回測結果）
    history/*.json                    → HISTORY_DIR（個股日線收盤價，用於計算 MA）
    TWSE_MI_INDEX.*.csv              → STOCK_DIR（個股收盤行情）
    TPEX_3INSTI.*.json               → STOCK_DIR（上櫃法人）
    TDCC_OD_1-5.*.csv                → STOCK_DIR（持股分級）
    TaiwanStockInfo.json              → FINMIND_INFO_DIR（上櫃個股名稱快取）
  輸出：
    stock_picker_result.json          → STOCK_PICKER_JSON（供 run_0830_premarket_pipeline.py 讀取）

限制/注意事項：
  - 回測資料以 backtest_results.csv 為準（最完整，410 rows）
  - MA 計算：取 history/*.json 最新 N 日收盤價（close），需足夠資料否則跳過
  - ETF 排除：009/008/007/00 開頭 + 名稱含 ETF/ETN/DR/權證
  - 黃金交叉過濾後候選不足時，對應輸出數量會少於 2 / 5 檔
"""

from __future__ import annotations

import csv
import json
import sys
import bisect
import ssl
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import STOCK_PICKER_JSON, STOCK_DIR, INDUSTRY_FLOW_DIR, BACKTEST_DIR, INDICATORS_CSV, RECOMMENDED_TELEGRAM_TXT, MARGIN_DIR, FINMIND_INFO_DIR, FINMIND_TOKEN

INST_DIR = STOCK_DIR / "三大法人買賣超日報"  # TWSE + TPEx 法人 CSV
HIST_DIR = BACKTEST_DIR / "history"
TDCC_PREV_DIR = STOCK_DIR / "TDCC_Prev"      # 上週 TDCC 備份（由 download_twse_tdcc.py 保留）

# ── MA 黃金交叉（通用：可指定 fast/slow）─────────────────────────────

def calc_ma_cross_signal(code: str, fast: int = 5, slow: int = 20) -> bool:
    """
    根據 history/*.json 最新收盤價，計算是否满足 mv_fast > mv_slow。
    回傳 True = 黃金交叉（短線多頭）。
    """
    hist_file = HIST_DIR / f"{code}.json"
    if not hist_file.exists():
        return False
    try:
        import json as _json
        data = _json.loads(hist_file.read_text(encoding="utf-8"))
        if not data or len(data) < slow + 5:
            return False
        closes = [d["close"] for d in data[-(slow + 5):]]
        mv_fast = sum(closes[-fast:]) / fast
        mv_slow = sum(closes[-slow:]) / slow
        return mv_fast > mv_slow
    except Exception:
        return False


# ── 回測評分候選池（全商品：backtest_results.csv 全部股票）─────

def load_backtest_signals(fast: int = 5, slow: int = 20) -> list[dict]:
    """
    從 backtest_results.csv 取出指定 MA 參數的回測記錄。
    回傳 [{股票代碼, 股票名稱, 產業別, total_return, win_rate, avg_holding_days, score}, ...]
    """
    import csv, json as _json
    bt_path = BACKTEST_DIR / "backtest_results.csv"
    if not bt_path.exists():
        return []
    results = []
    with open(bt_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("指標", "").strip() != "MA_CROSS":
                continue
            params_str = row.get("參數", "")
            try:
                params = _json.loads(params_str.replace("'", '"'))
                if not (params.get("fast") == fast and params.get("slow") == slow):
                    continue
            except Exception:
                continue

            code = row.get("股票代碼", "").strip()
            name = row.get("股票名稱", "").strip()
            industry = row.get("產業別", "").strip()

            try:
                total_ret = float(row.get("總報酬%", 0) or 0)
                win_rate = float(row.get("勝率%", 0) or 0)
                avg_holding = float(row.get("平均持有天數", 0) or 0)
            except ValueError:
                continue

            score = total_ret * win_rate / 100  # 報酬% × 勝率% → 標準化評分

            results.append({
                "code": code,
                "name": name,
                "industry": industry,
                "total_ret": total_ret,
                "win_rate": win_rate,
                "avg_holding": avg_holding,
                "score": score,
                "ma_fast": fast,
                "ma_slow": slow,
            })
    return results


def load_all_backtest_codes() -> list[dict]:
    """
    回測資料中全部股票（backtest_results.csv 中全部記錄的去重股票）。
    用於：從 backtest_results.csv 取出有回測資料的全部股票當候選池。
    """
    import csv, json as _json
    bt_path = BACKTEST_DIR / "backtest_results.csv"
    if not bt_path.exists():
        return []
    seen = set()
    results = []
    with open(bt_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = row.get("股票代碼", "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            results.append({
                "code":    code,
                "name":    row.get("股票名稱", "").strip(),
                "industry": row.get("產業別", "").strip(),
            })
    return results


# ── ETF 排除（復用）─────────────────────────────────────────────────
ETF_PREFIXES = ("009", "008", "007", "00")
ETF_KW       = ("ETF", "ETN", "DR", "認購", "認售", "權證", "香港", "日本", "新加坡", "上海", "深圳")


# ================================================================
# 工具
# ================================================================

def find_latest(dirpath: Path, prefix: str, suffix: str = ".csv") -> Optional[Path]:
    files = list(Path(dirpath).glob(f"{prefix}*{suffix}"))
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def find_latest_n(dirpath: Path, prefix: str, suffix: str, n: int) -> list[Path]:
    files = sorted(Path(dirpath).glob(f"{prefix}*{suffix}"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return files[:n]


def is_excluded(code: str, name: str) -> bool:
    """ETF / ETN / DR / 權證 排除"""
    n = name.upper()
    return (
        code.startswith(ETF_PREFIXES) or
        any(kw in n for kw in ETF_KW)
    )


# ================================================================
# G1：產業資金流向（IndustryFlow TXT，近3日加總）
# ================================================================

def load_industry_flow(days: int = 3) -> dict:
    """
    回傳 {industry_name: {"net": float, "bullish": bool}}
    近三日 net 總和 > 0 → bullish
    """
    files = sorted(INDUSTRY_FLOW_DIR.glob("industry_flow_*.txt"),
                   key=lambda p: p.stat().st_mtime, reverse=True)[:days]
    ind_net: dict = defaultdict(float)
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
            # 解析 Markdown 表格（| 產業 | 主力 | ...）
            for line in text.split("\n"):
                line = line.strip()
                if not line or line.startswith("#") or line.startswith("| ---"):
                    continue
                if line.startswith("|"):
                    parts = [p.strip() for p in line.strip("|").split("|")]
                    # 格式：| 產業 | 主力 | 外資 | 投信 | 自營 | 共識 |
                    #  idx：  0     1      2      3      4      5
                    if len(parts) >= 2 and parts[1] not in ("", "主力"):
                        # 取「主力」欄位作為 net
                        try:
                            ind_net[parts[0]] += float(parts[1].replace(",", ""))
                        except ValueError:
                            pass
        except Exception:
            continue
    return {ind: {"net": net, "bullish": net > 0} for ind, net in ind_net.items()}


# ================================================================
# TWSE 收盤價（從 MI INDEX CSV，line ~59452 起，代號 6 位需 lstrip）
# ================================================================

def load_twse_prices() -> dict:
    """
    TWSE MI INDEX CSV 真正的 stock data 從 line ~59452 開始。
    代號格式是 6 位有前導零（如 001101），需 .lstrip("0") 還原標準代號。
    """
    p = find_latest(STOCK_DIR, "TWSE_MI_INDEX", ".csv")
    if not p:
        return {}
    date_str = p.stem[-8:]

    with open(p, encoding="utf-8-sig") as f:
        content = f.read()
    lines = content.split("\n")

    result = {}
    for line in lines[59453:]:          # 從 stock data 區段（line 59453 = 1101 台泥）開始
        l = line.strip()
        if not l:
            continue
        # 跳脫 exempt rows（備註、當證券...）
        if any(x in l for x in ("備註", "當證券", "除境外", "除權", "除息")):
            continue
        parts = l.split('","')
        if len(parts) < 9:
            continue
        # TWSE MI INDEX 代號格式："1101"（4位），非 6 位也無前導零
        # 先去掉首尾引號
        code_raw = parts[0].strip('"')
        # 若是 6 位有前導零（如 "001101"）→ 墊零成 4 位；否則直接用
        if len(code_raw) == 6 and code_raw.isdigit():
            code = code_raw.lstrip("0") or code_raw   # "001101" → "1101"
        elif len(code_raw) == 4 and code_raw.isdigit():
            code = code_raw
        else:
            continue
        # 跳過 ETF（009/008/007 開頭）
        if code.startswith(("009", "008", "007")):
            continue

        try:
            close = float(parts[8].strip('"').replace(",", ""))
        except ValueError:
            try:
                close = float(parts[7].strip('"').replace(",", ""))
            except ValueError:
                continue
        try:
            chg_raw = parts[10].strip('"').replace(",", "").strip()
            chg_val = float(chg_raw) if chg_raw not in ("+", "-", " ", "") else 0.0
            chg_pct = (chg_val / max(close - chg_val, 0.01)) * 100 if close > 0 and chg_val != 0 else 0.0
        except (ValueError, IndexError, ZeroDivisionError):
            chg_pct = 0.0

        result[code] = {"close": close, "change_pct": chg_pct,
                        "date": date_str, "name": parts[1].strip('"') if len(parts) > 1 else ""}
    return result


# ================================================================
# TPEx 即時報價（openapi，SSL bypass）
# ================================================================

TPEX_URL = "https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw"


def fetch_tpex() -> list[dict]:
    ctx = ssl._create_unverified_context()
    try:
        import urllib.request
        with urllib.request.urlopen(TPEX_URL, context=ctx, timeout=10) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        tables = raw.get("tables", [])
        # 新 API：陣列在 "data"，舊格式在 "d"（相容）
        for tbl in tables:
            if "data" in tbl:
                rows = tbl["data"]
                fields = tbl.get("fields", [])
                return [dict(zip(fields, row)) for row in rows]
            if "d" in tbl:
                return tbl["d"]
        return []
    except Exception:
        return []


# ================================================================
# 三大法人（TWSE：用 TWSE_3INSTI.*.csv 湊 5 日；
#           TPEx：用 TPEX_3INSTI.*.json）
# ================================================================

def load_institutional() -> dict:
    """
    回傳 {code: {5d_total, 5d_foreign, 5d_trust, date}}
    TWSE → TWSE_3INSTI.*.csv（近5日）
    TPEx → TPEX_3INSTI.*.json（近5日）
    """
    result = {}

    # TWSE：TWSE_3INSTI.*.csv，每日一檔
    twse_files = find_latest_n(INST_DIR, "TWSE_3INSTI", ".csv", 5)
    for f in twse_files:
        date = f.stem[-8:]
        try:
            with open(f, encoding="utf-8-sig") as fh:
                lines = fh.read().splitlines()
            # CSV 结构：第1行=标题，第2行=栏目名，第3行起=数据
            # 栏目名（欄位index）：證券代號(0), 外陸資買賣超股數(3), 投信買賣超股數(8), 自營商買賣超股數(10)
            for line in lines[2:]:  # 跳标题行和栏目名行
                if not line.strip():
                    continue
                parts = line.split(",")
                raw = parts[0].strip().lstrip("=").strip('"').strip()
                code = normalize_code(raw)
                if not code or code.startswith("="):
                    continue
                try:
                    f_net = float(parts[3].replace(",", "").strip()) if len(parts) > 3 else 0
                except ValueError:
                    f_net = 0
                try:
                    t_net = float(parts[8].replace(",", "").strip()) if len(parts) > 8 else 0
                except ValueError:
                    t_net = 0
                try:
                    d_net = float(parts[10].replace(",", "").strip()) if len(parts) > 10 else 0
                except ValueError:
                    d_net = 0
                total = f_net + t_net + d_net
                prev = result.get(code, {})
                result[code] = {
                    "5d_total":   prev.get("5d_total", 0) + total,
                    "5d_foreign": prev.get("5d_foreign", 0) + f_net,
                    "5d_trust":   prev.get("5d_trust", 0) + t_net,
                    "date": date,
                }
        except Exception:
            continue

    # TPEx：TPEX_3INSTI.*.json
    tpex_files = find_latest_n(INST_DIR, "TPEX_3INSTI", ".json", 5)
    for f in tpex_files:
        date = f.stem[-8:]
        try:
            with open(f, encoding="utf-8") as fh:
                items = json.load(fh)
            data = items if isinstance(items, list) else items.get("data", [])
            for row in data:
                raw = row.get("SecuritiesCompanyCode", "").strip()
                code = normalize_code(raw)
                if not code:
                    continue
                try:
                    net = float(str(row.get("NetBuySell", 0)).replace(",", ""))
                except ValueError:
                    net = 0
                prev = result.get(code, {})
                result[code] = {
                    "5d_total":   prev.get("5d_total", 0) + net,
                    "5d_foreign": prev.get("5d_foreign", 0),
                    "5d_trust":   prev.get("5d_trust", 0),
                    "date": date,
                }
        except Exception:
            continue

    return result


# ================================================================
# TDCC 持股分級（雙 BOM，utf-8-sig）
# ================================================================

def load_tdcc() -> dict:
    """
    回傳 {code: {main_retail, director_pct, date}}
    Level 1-5：300張以上（主力/散戶）
    Level 15：董監事
    """
    p = find_latest(STOCK_DIR, "TDCC_OD_1-5", ".csv")
    if not p:
        return {}
    result = {}
    date = p.stem[-8:]

    with open(p, encoding="utf-8-sig") as f:    # utf-8-sig 去除雙 BOM
        for row in csv.DictReader(f):
            raw = str(row.get("證券代號", "")).strip()
            code = normalize_code(raw)
            if not code:
                continue
            try:
                lv = int(row.get("持股分級", "").strip())
            except ValueError:
                continue
            try:
                pct = float(row.get("占集保庫存數比例%", "0").replace("%", ""))
            except ValueError:
                pct = 0

            prev = result.get(code, {"date": date})

            if 1 <= lv <= 5:
                result[code] = {**prev, "main_retail": pct, "date": date}
            elif lv == 15:
                result[code] = {
                    **prev,
                    "director_pct": max(prev.get("director_pct", 0), pct),
                    "date": date,
                }

    return result


# ================================================================
# 融资融券（G4 閘門；由 download_margin.py 產生，存於 Margin/*.json）
# ================================================================

def load_margin() -> dict:
    """
    回傳 {code: {margin_balance, short_balance, date}}
    從 ~/Documents/StockInfos/Margin/*.json 讀取最新的融资融券資料。

    限制：
      - 上市普通股全市場覆蓋（由 download_margin.py 從 TWSE MI INDEX 解析）
      - 檔名格式：20260626.json（download_margin.py 輸出）
      - 讀取最新一筆（mtime 排序），由 download_margin.py 在 08:00 晨報自動更新

    相關檔案：
      - 輸出：stock_picker.py → score_stock() → G4 評估
      - 下載：download_margin.py
    """
    if not MARGIN_DIR.exists():
        return {}
    files = sorted(MARGIN_DIR.glob("*.json"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return {}

    result = {}
    with open(files[0], encoding="utf-8") as f:
        raw = json.load(f)
    date_str = raw.get("date", "")
    stocks = raw.get("stocks", {})
    for code, row in stocks.items():
        code = normalize_code(code) or code
        if not code:
            continue
        mp_bal = float(row.get("MarginPurchaseTodayBalance", 0) or 0)
        ss_bal = float(row.get("ShortSaleTodayBalance", 0) or 0)
        result[code] = {
            "margin_balance": mp_bal,
            "short_balance":  ss_bal,
            "date":           date_str,
        }
    return result


# ================================================================
# TDCC 持股週變化（main_retail_change）
# 上週備份由 download_twse_tdcc.py 保留在 TDCC_PREV_DIR
# ================================================================

def _load_tdcc_single(tdcc_dir: Path) -> dict:
    """
    讀取指定目錄下最新的 TDCC_OD_1-5 CSV，回傳 {code: {main_retail, director_pct}}。

    用途：load_tdcc_change() 內部呼叫，同時讀取本週和上週兩份 TDCC 來計算週變化。
    """
    files = sorted(tdcc_dir.glob("TDCC_OD_1-5*.csv"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return {}
    result = {}
    date = files[0].stem[-8:]
    with open(files[0], encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            raw = str(row.get("證券代號", "")).strip()
            code = normalize_code(raw)
            if not code:
                continue
            try:
                lv = int(row.get("持股分級", "").strip())
            except ValueError:
                continue
            try:
                pct = float(row.get("占集保庫存數比例%", "0").replace("%", ""))
            except ValueError:
                pct = 0
            prev = result.get(code, {"date": date})
            if 1 <= lv <= 5:
                result[code] = {**prev, "main_retail": pct, "date": date}
            elif lv == 15:
                result[code] = {
                    **prev,
                    "director_pct": max(prev.get("director_pct", 0), pct),
                    "date": date,
                }
    return result


def load_tdcc_change() -> dict:
    """
    回傳 {code: {main_retail, director_pct, main_retail_change, date}}
    main_retail_change = 當週 main_retail - 上週 main_retail
    若無上週資料，change 為 0。

    資料來源：
      - 本週：STOCK_DIR
      - 上週：TDCC_PREV_DIR（StockInfos/TDCC_Prev/，由 download_twse_tdcc.py 每次下載時自動備份）

    限制：
      - TDCC 每週五更新一次，非週五執行時當週與上週資料可能相同（週變化為0）
      - 上週備份依賴 download_twse_tdcc.py 在 17:00 執行時寫入 TDCC_Prev/

    相關檔案：
      - 上週備份：download_twse_tdcc.py（自動複製到 TDCC_Prev/）
      - 本週讀取：load_tdcc()
      - 輸出：score_stock() → tdcc['main_retail_change'] → G3 評估
    """
    curr = _load_tdcc_single(STOCK_DIR)
    prev = _load_tdcc_single(TDCC_PREV_DIR) if TDCC_PREV_DIR.exists() else {}

    result = {}
    for code, curr_data in curr.items():
        prev_mr = prev.get(code, {}).get("main_retail", 0)
        curr_mr = curr_data.get("main_retail", 0)
        result[code] = {
            **curr_data,
            "main_retail_change": curr_mr - prev_mr,
        }
    return result


# ================================================================
# 產業複合指標快取
# ================================================================

def load_composite_cache() -> dict:
    """回傳 {code: {composite}}，只取最新日期的資料"""
    if not INDICATORS_CSV.exists():
        return {}
    # BOM 在欄位名，讀取時一併處理
    with open(INDICATORS_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {}
    # 取最新日期
    latest_date = max(row.get("date", "") for row in rows)
    result = {}
    for row in rows:
        if row.get("date", "") != latest_date:
            continue
        code = str(row.get("code", "")).strip()
        if not code:
            continue
        try:
            result[code] = {"composite": float(row.get("composite", ""))}
        except ValueError:
            continue
    return result


# ================================================================
# 技術指標（基礎版）
# ================================================================

def score_technical(code: str, fast: int = 10, slow: int = 20) -> tuple[float, str]:
    h_path = HIST_DIR / f"{code}.json"
    if not h_path.exists():
        return 50.0, "無歷史"

    with open(h_path, encoding="utf-8") as f:
        hist = json.load(f)

    closes = []
    for h in hist[-60:]:
        try:
            closes.append(float(str(h.get("close", 0)).replace(",", "")))
        except ValueError:
            continue

    if len(closes) < slow:
        return 50.0, "資料不足"

    ma_fast = sum(closes[-fast:]) / fast
    ma_slow = sum(closes[-slow:]) / slow

    if ma_fast > ma_slow and closes[-5] <= sum(closes[-10:-5]) / 5:
        return 85.0, "黃金交叉"
    elif ma_fast < ma_slow:
        return 25.0, "死亡交叉"
    else:
        return 60.0, "糾結"


def normalize_code(raw: str) -> Optional[str]:
    """
    統一任何代號格式 → 標準 4 位數字代號：
    - "1101"          → "1101"   (標準TWSE)
    - "001101"        → "1101"   (6位有前導零)
    - "1101"          → "1101"   (標準TPEx，已4位)
    - ="1101"         → "1101"   (Excel CSV格式)
    - 000218          → "0218"   (TDCC 6位)
    """
    if not raw:
        return None
    # 去除 = 符號（Excel CSV）
    code = raw.lstrip("=").strip('"').strip()
    # 去除所有前導零
    code = code.lstrip("0") or code
    # 只接受 4-6 位純數字
    if len(code) < 4 or len(code) > 6 or not code.isdigit():
        return None
    # 墊回4位（讓 TWSE 4位和 TPEx 6位可以比對）
    return code.zfill(4)

def load_universe() -> list[dict]:
    """
    TWSE：直接從 TWSE MI INDEX CSV 取（真正的全體市場，line ~59452 起）
    TPEx：fetch 即時報價 API（當地沒有 CSV）
    """
    # TWSE
    twse_prices = load_twse_prices()

    # TPEx（fetch + cache）
    tpex_raw = fetch_tpex()
    tpex_prices = {}
    tpex_industries = {}
    for row in tpex_raw:
        raw = str(row.get("代號", "")).strip()
        code = normalize_code(raw)
        if not code:
            continue
        try:
            close = float(str(row.get("收盤", 0)).replace(",", ""))
        except ValueError:
            close = 0
        try:
            chg = float(str(row.get("漲跌", 0)).replace(",", ""))
        except ValueError:
            chg = 0
        tpex_prices[code] = {
            "close": close,
            "change_pct": chg,
            "date": datetime.now().strftime("%Y%m%d"),
            "name": row.get("名稱", ""),
        }
        tpex_industries[code] = "上櫃"

    # 合併（TWSE 優先，TPEx 補充）
    all_codes = set(twse_prices.keys()) | set(tpex_prices.keys())
    result = []

    for code in all_codes:
        code = normalize_code(code) or code
        if not code:
            continue
        # ETF / ETN / DR 過濾
        if code.startswith(ETF_PREFIXES):
            continue

        twse = twse_prices.get(code, {})
        tpex = tpex_prices.get(code, {})

        close = twse.get("close") or tpex.get("close", 0)
        chg   = twse.get("change_pct") or tpex.get("change_pct", 0)
        date  = twse.get("date") or tpex.get("date", "")
        name  = twse.get("name") or tpex.get("name", "")
        market = "TPEx" if tpex else "TWSE"

        if close <= 0:
            continue

        result.append({
            "code": code,
            "name": name,
            "industry": tpex_industries.get(code, "上市"),
            "market": market,
            "close": float(close),
            "change_pct": float(chg),
            "date": date,
        })

    return result


# ================================================================
# 評分
# ================================================================

def score_stock(
    item: dict,
    tdcc: dict,
    inst: dict,
    ind_flow: dict,
    comp_cache: dict,
    all_totals: list,
    margin: dict,
    fm_names: dict,
) -> dict:
    code    = item["code"]
    tdcc_d  = tdcc.get(code, {})
    inst_d  = inst.get(code, {})
    margin_d = margin.get(code, {})
    ind_name = item.get("industry", "")
    ind_d   = ind_flow.get(ind_name, {})

    # ── 各維度分數（0-100）─────────────────────────────
    t = inst_d.get("5d_total", 0) if inst_d else 0
    score_inst = 50.0 if t == 0 or not all_totals else max(0, min(100,
        bisect.bisect_left(sorted(all_totals), t) / max(1, len(all_totals) - 1) * 100))

    mr    = tdcc_d.get("main_retail", 0)
    score_mr = max(0, min(100, 30 + (mr - 0.1) * 30))

    score_ind = 80.0 if ind_d.get("bullish") else 50.0

    score_tech, tech_note = score_technical(code)

    dp    = tdcc_d.get("director_pct", 0)
    score_dir = max(0, min(100, 30 + (dp - 1) * 2.5))

    comp  = comp_cache.get(code, {}).get("composite", None)
    if comp is None:
        # G5 無 IC 資料時，用其餘維度即時湊出 composite 分數（僅用於評分，不通過 G5）
        score_comp = max(0.0, min(100.0,
            (score_inst * 0.20 + score_mr * 0.25 + score_dir * 0.20 +
             score_tech * 0.20 + score_ind * 0.15)
        ))
        has_real_ic = False
    else:
        score_comp = max(0.0, min(100.0, float(comp)))
        has_real_ic = True

    # ── IC 加權短線分 ───────────────────────────────
    short_score = (
        score_inst * 0.12 + score_mr  * 0.23 + score_ind  * 0.08 +
        score_tech * 0.27 + score_dir * 0.05 +
        score_comp * 0.15
    )
    long_score = (
        score_inst * 0.08 + score_mr  * 0.40 + score_ind  * 0.10 +
        score_tech * 0.05 + score_dir * 0.15 +
        score_comp * 0.17
    )

    # ── 六道關卡（0/1）───────────────────────────────
    gates = {}
    reasons = {}

    # G1
    if ind_d.get("bullish") and ind_d.get("net", 0) > 0:
        gates["G1_industry"] = True
        reasons["G1"] = f"產業3日淨流入({ind_d['net']:+.0f})"

    # G2
    if inst_d:
        i5  = inst_d.get("5d_total", 0)
        if i5 > 0:
            gates["G2_inst"] = True
            reasons["G2"] = f"法人5日淨買超({i5:+.0f}張)"

    # G3
    dp_val = tdcc_d.get("director_pct", 0)
    mr_chg = tdcc_d.get("main_retail_change", 0)
    if dp_val >= 10 or mr_chg >= 0:
        gates["G3_insider"] = True
        reasons["G3"] = f"董監事{dp_val:.1f}% / 主散變化{mr_chg:+.2f}"

    # G4：融资融券（ratio >= 1.0 才通過；ratio < 1.0 融券偏多則阻擋）
    mp_bal = margin_d.get("margin_balance", 0)
    ss_bal = margin_d.get("short_balance", 0)
    if mp_bal > 0 or ss_bal > 0:
        ratio = mp_bal / max(ss_bal, 1)
        if ratio >= 1.0:
            gates["G4_margin"] = True
            reasons["G4"] = f"資券比{ratio:.1f}（{'健康' if ratio <= 3 else '散戶偏多'}）"
        else:
            gates["G4_margin"] = False
            reasons["G4"] = f"融券偏多({ratio:.1f})，阻擋"
    elif inst_d and inst_d.get("5d_total", 0) > 0:
        gates["G4_margin"] = True
        reasons["G4"] = "法人主導（融资融券無資料）"
    else:
        gates["G4_margin"] = False
        reasons["G4"] = "無融资融券資料，阻擋"

    # G5：IC 複合指標（始終通過；分數只用於評分排名）
    gates["G5_composite"] = True
    reasons["G5"] = f"IC指標{score_comp:.0f}" if has_real_ic else f"技術面分{score_comp:.0f}"

    # G6
    if mr > 1.0:
        gates["G6_other"] = True
        reasons["G6"] = f"主力/散戶比{mr:.2f}"
    elif score_tech >= 80:
        gates["G6_other"] = True
        reasons["G6"] = f"技術分數極高({score_tech:.0f})"
    elif score_inst >= 80:
        gates["G6_other"] = True
        reasons["G6"] = f"法人分數極高({score_inst:.0f})"

    gpc = len([k for k in gates if k != "G5_composite"])

    return {
        "code": code,
        "name": item["name"],
        "industry": ind_name,
        "market": item.get("market", "?"),
        "close": item.get("close", 0),
        "change_pct": round(item.get("change_pct", 0), 2),
        "date": item.get("date", ""),
        "scores": {
            "institutional": round(score_inst, 1),
            "main_retail":  round(score_mr, 1),
            "industry":      round(score_ind, 1),
            "technical":    round(score_tech, 1),
            "director":      round(score_dir, 1),
            "composite":     round(score_comp, 1),
        },
        "short_score":  round(short_score, 1),
        "long_score":   round(long_score, 1),
        "tech_note":    tech_note,
        "gate_pass_count": gpc,
        "gate_reasons": reasons,
        "tdcc": {
            "main_retail": round(mr, 3),
            "main_retail_change": round(tdcc_d.get("main_retail_change", 0), 4),
            "director_pct": round(dp_val, 2),
        } if tdcc_d else None,
        "inst": {
            "5d_total":   inst_d.get("5d_total", 0) if inst_d else 0,
            "5d_foreign": inst_d.get("5d_foreign", 0) if inst_d else 0,
            "5d_trust":   inst_d.get("5d_trust", 0) if inst_d else 0,
        } if inst_d else None,
    }


# ================================================================
# 主流程
# FinMind TaiwanStockInfo：取上櫃個股基本資訊（代號→名稱，一次全拿）
# ================================================================

FINMIND_INFO_CACHE = FINMIND_INFO_DIR / "TaiwanStockInfo.json"
_FINMIND_NAME_MAP: dict = {}   # 程序級記憶（每次執行不重覆呼叫）


def _load_finmind_info_cache() -> dict:
    """讀取本地快取 {stock_id: stock_name}"""
    if FINMIND_INFO_CACHE.exists():
        try:
            return json.loads(FINMIND_INFO_CACHE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def fetch_finmind_stockinfo() -> dict:
    """
    從 FinMind TaiwanStockInfo 取得全市場上櫃個股代號→名稱對應，
    快取至 FINMIND_INFO_CACHE。
    回傳 {stock_id: stock_name}
    """
    global _FINMIND_NAME_MAP
    if _FINMIND_NAME_MAP:
        return _FINMIND_NAME_MAP

    # 先讀快取
    cache = _load_finmind_info_cache()
    if cache:
        _FINMIND_NAME_MAP = cache
        return cache

    # 快取失效，直接從 FinMind 取（無 data_id 取全體）
    import time, urllib.request, ssl as _ssl
    API = "https://api.finmindtrade.com/api/v4/data"
    params = [
        ("token", FINMIND_TOKEN),
        ("dataset", "TaiwanStockInfo"),
        ("start_date", "2020-01-01"),
    ]
    qs = "&".join(f"{k}={v}" for k, v in params)
    url = f"{API}?{qs}"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        req = urllib.request.Request(url, headers=headers)
        ctx = _ssl._create_unverified_context()
        with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        if raw.get("status") == 200:
            rows = raw.get("data", [])
            # 只取上櫃（type == "tpex"）並建立名稱對應
            for r in rows:
                sid = str(r.get("stock_id", "")).strip()
                name = r.get("stock_name", "").strip()
                if sid and name:
                    cache[sid] = name
            # 只保留上櫃
            tpex_map = {k: v for k, v in cache.items()
                        if any(k.startswith(p) for p in ("6", "7", "8", "9"))}
            _FINMIND_NAME_MAP = tpex_map
            # 寫快取
            FINMIND_INFO_DIR.mkdir(parents=True, exist_ok=True)
            FINMIND_INFO_CACHE.write_text(json.dumps(tpex_map, ensure_ascii=False), encoding="utf-8")
            print(f"   FinMind TaiwanStockInfo：快取 {len(tpex_map)} 檔上櫃名稱")
            return tpex_map
    except Exception as e:
        print(f"   ⚠️ FinMind TaiwanStockInfo 失敗: {e}")
    _FINMIND_NAME_MAP = {}
    return {}


# FinMind TaiwanStockInfo：取上櫃個股名稱（批量，快取本地）
# ================================================================
_FINMIND_NAME_MAP: dict = {}   # 程序級記憶


def _load_finmind_name_map() -> dict:
    """
    讀取全體股票名稱對照表（code → name）。
    優先順序：
      1. STOCK_DIR/archive/TaiwanStockInfo.json（3113 檔，完整）
      2. FINMIND_INFO_DIR/TaiwanStockInfo.json（舊快取）
      3. FinMind API（全體）
    回傳 {股票代碼: 股票名稱}
    """
    global _FINMIND_NAME_MAP
    if _FINMIND_NAME_MAP:
        return _FINMIND_NAME_MAP

    # 1. 新 archive（完整 3113 檔）
    archive_file = STOCK_DIR / "archive" / "TaiwanStockInfo.json"
    if archive_file.exists():
        try:
            all_info = json.loads(archive_file.read_text(encoding="utf-8"))
            _FINMIND_NAME_MAP = {code: info.get("name", "") or ""
                                 for code, info in all_info.items()}
            print(f"   FinMind 名稱（archive）：{len(_FINMIND_NAME_MAP)} 檔")
            return _FINMIND_NAME_MAP
        except Exception:
            pass

    # 2. 舊 cache
    cache_file = FINMIND_INFO_DIR / "TaiwanStockInfo.json"
    if cache_file.exists():
        try:
            _FINMIND_NAME_MAP = json.loads(cache_file.read_text(encoding="utf-8"))
            print(f"   FinMind 名稱快取：{len(_FINMIND_NAME_MAP)} 檔")
            return _FINMIND_NAME_MAP
        except Exception:
            pass

    # 3. Fallback：直接從 FinMind API 取
    import time, urllib.request, ssl as _ssl
    API = "https://api.finmindtrade.com/api/v4/data"
    params = [("token", FINMIND_TOKEN), ("dataset", "TaiwanStockInfo"),
              ("start_date", "2020-01-01")]
    qs = "&".join(f"{k}={v}" for k, v in params)
    url = f"{API}?{qs}"
    headers_map = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        req = urllib.request.Request(url, headers=headers_map)
        ctx = _ssl._create_unverified_context()
        with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        if raw.get("status") == 200:
            for r in raw.get("data", []):
                sid = str(r.get("stock_id", "")).strip()
                name = r.get("stock_name", "").strip()
                if sid and name:
                    _FINMIND_NAME_MAP[sid] = name
            # 只留上櫃（type == "tpex"）
            tpex_sids = {str(r.get("stock_id", "")) for r in raw.get("data", [])
                         if r.get("type") == "tpex"}
            tpex = {k: v for k, v in _FINMIND_NAME_MAP.items() if k in tpex_sids}
            _FINMIND_NAME_MAP = tpex
            FINMIND_INFO_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(tpex, ensure_ascii=False), encoding="utf-8")
            print(f"   FinMind TaiwanStockInfo：API 取回 {len(tpex)} 檔上櫜")
    except Exception as e:
        print(f"   ⚠️ FinMind TaiwanStockInfo 失敗: {e}")
    return _FINMIND_NAME_MAP


# ── 主流程 ─────────────────────────────────────────────────────────────────

def pick_stocks() -> dict:
    """
    全商品 dual-strategy 選股：
      - 候選池：backtest_results.csv 中全部股票（全商品）
      - 短線策略：MA(5,20) 黃金交叉 → 取該檔在 MA(5,20) 中的最佳回測評分
      - 長線策略：MA(20,60) 黃金交叉 → 取該檔在 MA(20,60) 中的最佳回測評分
      - 兩池各自排序輸出：Top 2 短線 + Top 5 長線
      - 評分 = 總報酬率% × 勝率% / 100
    """
    print("📥 載入資料中...")

    fm_names = _load_finmind_name_map()
    universe = load_universe()
    print(f"   全市場股票：{len(universe)} 檔")

    tdcc = load_tdcc_change()
    print(f"   TDCC：{len(tdcc)} 檔")

    inst = load_institutional()
    print(f"   法人：{len(inst)} 檔")

    comp_cache = load_composite_cache()
    print(f"   複合指標：{len(comp_cache)} 檔")

    # ── 讀取全商品候選池 ─────────────────────────────
    all_codes = load_all_backtest_codes()
    print(f"   全商品回測候選：{len(all_codes)} 檔")

    SHORT_FAST, SHORT_SLOW = 5, 20
    LONG_FAST, LONG_SLOW  = 20, 60

    # 讀取全部 MA(5,20) 和 MA(20,60) 回測結果
    bt_short_all = load_backtest_signals(fast=SHORT_FAST, slow=SHORT_SLOW)
    bt_long_all  = load_backtest_signals(fast=LONG_FAST,  slow=LONG_SLOW)

    # 建立 code → 最佳回測結果 的映射（取評分最高者）
    def best_bt_by_code(bt_list):
        best = {}
        for r in bt_list:
            code = r["code"]
            if code not in best or r["score"] > best[code]["score"]:
                best[code] = r
        return best

    short_bt_map = best_bt_by_code(bt_short_all)
    long_bt_map  = best_bt_by_code(bt_long_all)

    # ── 短線候選池（MA(5,20) 黃金交叉 + 有回測資料）──
    short_candidates = []
    for stock in all_codes:
        code = stock["code"]
        bt = short_bt_map.get(code)
        if bt is None:
            continue
        if is_excluded(code, bt.get("name") or ""):
            continue
        if not calc_ma_cross_signal(code, SHORT_FAST, SHORT_SLOW):
            continue
        short_candidates.append(bt)

    short_ranked = sorted(short_candidates, key=lambda c: c["score"], reverse=True)
    short_picks_raw = short_ranked[:2]

    # ── 長線候選池（MA(20,60) 黃金交叉 + 有回測資料）──
    short_codes = {s["code"] for s in short_picks_raw}
    long_candidates = []
    for stock in all_codes:
        code = stock["code"]
        if code in short_codes:
            continue
        bt = long_bt_map.get(code)
        if bt is None:
            continue
        if is_excluded(code, bt.get("name") or ""):
            continue
        if not calc_ma_cross_signal(code, LONG_FAST, LONG_SLOW):
            continue
        long_candidates.append(bt)

    long_ranked = sorted(long_candidates, key=lambda c: c["score"], reverse=True)
    long_picks_raw = long_ranked[:5]

    # ── 補足欄位 ─────────────────────────────────
    def enrich(cand: dict, ma_fast: int, ma_slow: int) -> dict:
        code = cand["code"]
        name = cand.get("name") or ""
        if not name:
            for u in universe:
                if u.get("code") == code:
                    name = u.get("name") or fm_names.get(code, "")
                    break
            if not name:
                name = fm_names.get(code, "")

        tdcc_d = tdcc.get(code, {})
        inst_d = inst.get(code, None)

        return {
            "code":          code,
            "name":          name,
            "market":        next((u.get("market", "TWSE") for u in universe if u.get("code") == code), "TWSE"),
            "industry":      cand.get("industry", ""),
            "close":         next((u.get("close", 0.0) for u in universe if u.get("code") == code), 0.0),
            "change_pct":    next((u.get("change_pct", 0.0) for u in universe if u.get("code") == code), 0.0),
            "tdcc":         tdcc_d or None,
            "inst": {
                "5d_total":   inst_d.get("5d_total", 0) if inst_d else 0,
                "5d_foreign": inst_d.get("5d_foreign", 0) if inst_d else 0,
                "5d_trust":   inst_d.get("5d_trust", 0) if inst_d else 0,
            } if inst_d else None,
            "tech_note":     f"黃金交叉（MA({ma_fast}>{ma_slow})）",
            "short_score":   cand["score"],
            "long_score":    cand["score"],
            "gate_pass_count": 1,
            "gate_reasons":  {f"MA({ma_fast}_gt_{ma_slow})": True},
            "backtest": {
                "total_ret":   cand["total_ret"],
                "win_rate":     cand["win_rate"],
                "avg_holding":  cand["avg_holding"],
                "score":        cand["score"],
                "ma_fast":      ma_fast,
                "ma_slow":      ma_slow,
            },
        }

    short_picks = [enrich(c, SHORT_FAST, SHORT_SLOW) for c in short_picks_raw]
    long_picks  = [enrich(c, LONG_FAST,  LONG_SLOW)  for c in long_picks_raw]
    all_picks   = short_picks + long_picks

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "data_dates": {
            "backtest": str(BACKTEST_DIR / "backtest_results.csv"),
        },
        "universe_stats": {
            "total":              len(universe),
            "all_backtest_codes": len(all_codes),
            "short_bt_candidates": len(bt_short_all),
            "short_gold_cross":   len(short_candidates),
            "long_bt_candidates": len(bt_long_all),
            "long_gold_cross":    len(long_candidates),
            "short_picks":       len(short_picks),
            "long_picks":        len(long_picks),
        },
        "gate_summary": {
            "method":           "全商品 dual-strategy（廢除 G1~G6）",
            "short_ma":        f"MA({SHORT_FAST},{SHORT_SLOW})",
            "long_ma":         f"MA({LONG_FAST},{LONG_SLOW})",
            "total_scored":    len(all_picks),
            "short_top2":      len(short_picks),
            "long_top5":       len(long_picks),
        },
        "short_picks": short_picks,
        "long_picks":  long_picks,
        "all_scored":  all_picks,
    }


def _filter_and_rank(
    candidates: list[dict],
    ma_fast: int,
    ma_slow: int,
    fm_names: dict,
    universe: list[dict],
    tdcc: dict,
    inst: dict,
) -> list[dict]:
    """
    對候選池執行：ETF 排除 → 黃金交叉過濾 → 按評分排序 → enrich 補足欄位。
    """
    # ETF 排除
    filtered = [
        c for c in candidates
        if not is_excluded(c["code"], c.get("name") or "")
    ]

    # 黃金交叉過濾
    filtered = [c for c in filtered if calc_ma_cross_signal(c["code"], ma_fast, ma_slow)]

    # 按評分排序
    ranked = sorted(filtered, key=lambda c: c["score"], reverse=True)

    # enrich 補足欄位
    def enrich(cand: dict) -> dict:
        code = cand["code"]
        name = cand.get("name") or ""

        if not name:
            for u in universe:
                if u.get("code") == code:
                    name = u.get("name") or fm_names.get(code, "")
                    break
            if not name:
                name = fm_names.get(code, "")

        tdcc_d = tdcc.get(code, {})
        inst_d = inst.get(code, None)

        return {
            "code":          code,
            "name":          name,
            "market":        next((u.get("market", "TWSE") for u in universe if u.get("code") == code), "TWSE"),
            "industry":      cand.get("industry", ""),
            "close":         next((u.get("close", 0.0) for u in universe if u.get("code") == code), 0.0),
            "change_pct":    next((u.get("change_pct", 0.0) for u in universe if u.get("code") == code), 0.0),
            "tdcc":         tdcc_d or None,
            "inst": {
                "5d_total":   inst_d.get("5d_total", 0) if inst_d else 0,
                "5d_foreign": inst_d.get("5d_foreign", 0) if inst_d else 0,
                "5d_trust":   inst_d.get("5d_trust", 0) if inst_d else 0,
            } if inst_d else None,
            "tech_note":     f"黃金交叉（MA({ma_fast}>{{ma_slow}}））",
            "short_score":   cand["score"],
            "long_score":    cand["score"],
            "gate_pass_count": 1,
            "gate_reasons":  {f"MA({ma_fast}_gt_{ma_slow})": True},
            "backtest": {
                "total_ret":   cand["total_ret"],
                "win_rate":     cand["win_rate"],
                "avg_holding":  cand["avg_holding"],
                "score":        cand["score"],
                "ma_fast":      cand.get("ma_fast", ma_fast),
                "ma_slow":      cand.get("ma_slow", ma_slow),
            },
        }

    return [enrich(c) for c in ranked]


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="台股選股評分器")
    parser.add_argument("--telegram", action="store_true", help="寫入 RECOMMENDED_TELEGRAM_TXT 供 send_recommended_report.py 發送")
    args, _ = parser.parse_known_args()

    result = pick_stocks()

    if "error" in result:
        print(f"❌ {result['error']}")
        return 1

    # ── 先刪舊檔，防止殘留失敗資料 ──
    if STOCK_PICKER_JSON.exists():
        STOCK_PICKER_JSON.unlink()
        print(f"[清理] 刪除舊檔：{STOCK_PICKER_JSON}")

    STOCK_PICKER_JSON.parent.mkdir(parents=True, exist_ok=True)
    STOCK_PICKER_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    stats = result["universe_stats"]
    gs    = result["gate_summary"]

    print()
    print("=" * 60)
    print("📊 台股選股結果（全商品 dual-strategy）")
    print(f"輸出檔案：{STOCK_PICKER_JSON}")
    print(f"全市場股票：{stats['total']} 檔")
    print(f"  全商品回測候選：{stats['all_backtest_codes']} 檔")
    print(f"  短線 {gs['short_ma']} 回測候選：{stats['short_bt_candidates']} 檔，黃金交叉後：{stats['short_gold_cross']} 檔")
    print(f"  長線 {gs['long_ma']} 回測候選：{stats['long_bt_candidates']} 檔，黃金交叉後：{stats['long_gold_cross']} 檔")
    print()
    print(f"{gs['method']}：{gs['total_scored']} 檔進入評分")
    print(f"  短線 Top 2 → {gs['short_top2']} 檔")
    print(f"  長線 Top 5 → {gs['long_top5']} 檔")
    print()
    print("🔥 短線 Top 2：")
    short_picks = result["short_picks"]
    for i, s in enumerate(short_picks, 1):
        bt = s.get("backtest", {})
        print(f"  {i}. {s['code']} {s['name'] or '(無名)'}（{s['industry']}）")
        print(f"     價格：{s['close']:.2f}  漲跌：{s['change_pct']:+.2f}%")
        print(f"     技術：{s['tech_note']}")
        print(f"     回測：總報酬 {bt.get('total_ret', 0):+.1f}%  勝率 {bt.get('win_rate', 0):.1f}%  "
              f"平均持有 {bt.get('avg_holding', 0):.1f}日  評分 {s['short_score']:.1f}")
        if s.get("tdcc"):
            print(f"     TDCC：主力/散戶 {s['tdcc']['main_retail']:.3f}%  "
                  f"週變化 {s['tdcc']['main_retail_change']:+.4f}%  "
                  f"董監事 {s['tdcc']['director_pct']:.2f}%")
        if s.get("inst"):
            print(f"     法人：5日淨買超 {s['inst']['5d_total']:+.0f}張  "
                  f"外资 {s['inst']['5d_foreign']:+.0f}  投信 {s['inst']['5d_trust']:+.0f}")
        print()

    print("🟢 長線 Top 5：")
    long_picks = result["long_picks"]
    for i, s in enumerate(long_picks, 1):
        bt = s.get("backtest", {})
        print(f"  {i}. {s['code']} {s['name'] or '(無名)'}（{s['industry']}）")
        print(f"     價格：{s['close']:.2f}  漲跌：{s['change_pct']:+.2f}%")
        print(f"     技術：{s['tech_note']}")
        print(f"     回測：總報酬 {bt.get('total_ret', 0):+.1f}%  勝率 {bt.get('win_rate', 0):.1f}%  "
              f"平均持有 {bt.get('avg_holding', 0):.1f}日  評分 {s['long_score']:.1f}")
        if s.get("tdcc"):
            print(f"     TDCC：主力/散戶 {s['tdcc']['main_retail']:.3f}%  "
                  f"週變化 {s['tdcc']['main_retail_change']:+.4f}%  "
                  f"董監事 {s['tdcc']['director_pct']:.2f}%")
        if s.get("inst"):
            print(f"     法人：5日淨買超 {s['inst']['5d_total']:+.0f}張  "
                  f"外资 {s['inst']['5d_foreign']:+.0f}  投信 {s['inst']['5d_trust']:+.0f}")
        print()

    # ── --telegram 模式：寫入供 send_recommended_report.py 發送 ──
    if args.telegram:
        lines = []
        short_picks = result["short_picks"]
        long_picks = result["long_picks"]
        today = datetime.now().strftime("%Y%m%d")
        lines.append(f"📊 台股選股推薦｜{today}")
        lines.append("")
        lines.append("🔥 短線 Top 2：")
        for i, s in enumerate(short_picks, 1):
            bt = s.get("backtest", {})
            lines.append(f"{i}. {s['code']} {s['name'] or '(無名)'}")
            lines.append(f"   價格：{s['close']:.2f}  漲跌：{s['change_pct']:+.2f}%")
            lines.append(f"   技術：{s['tech_note']} | 回測評分 {s['short_score']:.1f}")
            lines.append(f"   回測：總報酬 {bt.get('total_ret', 0):+.1f}%  勝率 {bt.get('win_rate', 0):.1f}%  持有 {bt.get('avg_holding', 0):.1f}日")
            lines.append("")
        lines.append("🟢 長線 Top 5：")
        for i, s in enumerate(long_picks, 1):
            bt = s.get("backtest", {})
            lines.append(f"{i}. {s['code']} {s['name'] or '(無名)'}")
            lines.append(f"   價格：{s['close']:.2f}  漲跌：{s['change_pct']:+.2f}%")
            lines.append(f"   技術：{s['tech_note']} | 回測評分 {s['long_score']:.1f}")
            lines.append(f"   回測：總報酬 {bt.get('total_ret', 0):+.1f}%  勝率 {bt.get('win_rate', 0):.1f}%  持有 {bt.get('avg_holding', 0):.1f}日")
            lines.append("")
        RECOMMENDED_TELEGRAM_TXT.parent.mkdir(parents=True, exist_ok=True)
        RECOMMENDED_TELEGRAM_TXT.write_text("\n".join(lines), encoding="utf-8")
        print(f"[telegram] 報告已寫入 {RECOMMENDED_TELEGRAM_TXT}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
