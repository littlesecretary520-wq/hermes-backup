"""
台股大戶與散戶資金流向分析 v4：結合 TDCC 持股分級 + TWSE 個股價格 + 法人 + 複合指標，
輸出買進訊號、賣出警訊、主力偏愛名單、董監事持股，以及新一代複合指標。

使用場景：
- 排程 08:00 weekday_whale_morning（job_id: f329965c9e28）
- 排程 17:00 weekday_whale_evening（job_id: 0bc406b47e81）
- 用戶說「大戶買了什麼」「主力散戶比」「籌碼集中」「董監事持股」時
- Phase 1 指標工程：建立複合指標池供 Phase 2 回測使用

邏輯：
- TDCC 每週更新一次（資料日期落後），所以用「持股結構」而非「日變化」
- 分級1/分級17 比值高 → 主力相對散戶持股多（機構青睞）
- 找出分級1/分級17比值高 且 當日價格有明显涨跌的股票
- TWSE 資料日為「昨日」（分析當日早上 08:00，資料尚未收盤）
- inst_full_history：每日法人買賣超（foreign/inv/dealer_net）→ 計算連續淨買超日數、方向一致性
- history/*.json：個股日線 → 計算 20 日報酬 vs 產業平均
- TDCC 等級15：董監事持股週變化

限制 / 注意事項：
- **TDCC 格式是長表**（不是寬表）→ 必須用 defaultdict(int) 累積同代號不同分級
- **TDCC 股票代碼結尾有空白** → 一律 .strip()
- **TDCC 週比較**不能用 sorted()[-2]（隔天檔案內容相同）→ 必須用 isocalendar()[1] 比對週次
- **TWSE CSV 編碼**：utf-8-sig（不是 cp950）
- **TWSE Change 欄位是金額不是 %** → 改算 (change_amt / (close - change_amt) * 100)
- **TWSE 個股 CSV col[8]=收盤、col[7]=最低** → 不要把 col[2] 或 col[7] 當收盤
- **本腳本現在會自動發送 Telegram** → 寫入 `WHALE_TELEGRAM_TXT` 後直接呼叫 `send_markdown_report`，不再依賴 cron job 的 deliver
- **複合指標輸出**：同時寫入 WhaleReport/indicators_YYYYMMDD.csv 供 Phase 2 使用

相關檔案：
- 輸入：~/Documents/StockInfos/TWSE_MI_INDEX.YYYYMMDD.csv
- 輸入：~/Documents/StockInfos/TDCC_OD_1-5.YYYYMMDD.csv
- 輸入：~/Documents/StockInfos/backtest/inst_full_history.json
- 輸入：~/Documents/StockInfos/backtest/history/{code}.json
- 輸入：~/Documents/StockInfos/StockIndustry.json
- 輸出：~/Documents/StockInfos/WhaleReport/WhaleReport_YYYYMMDD.txt
- 輸出：~/Documents/StockInfos/WhaleReport/indicators_YYYYMMDD.csv（複合指標池）
- 排程：f329965c9e28（08:00）+ 0bc406b47e81（17:00），都做假日守衛
- 環境變數：無

對應的 skill：twse-smart-whale、taiwan-stock-analysis-context

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    TWSE_MI_INDEX.*.csv      → STOCK_DIR（個股日線）
    TDCC_OD_1-5.*.csv        → STOCK_DIR（持股分級）
    backtest/inst_full_history.json → BACKTEST_DIR（法人歷史）
    backtest/history/{code}.json   → HISTORY_DIR（個股日線）
    StockIndustry.json         → STOCK_DIR（產業分類）
  輸出：
    WhaleReport/WhaleReport_YYYYMMDD.txt     → WHALE_DIR（人類可讀報告）
    WhaleReport/indicators_YYYYMMDD.csv       → WHALE_DIR（複合指標池，Phase 2 使用）
    WhaleReport/whale_telegram.txt            → WHALE_TELEGRAM_TXT（由 send_markdown_report 消費，發送 Telegram）
"""
import csv
import os
import json
import glob
import math
import urllib.request
import urllib.error
import time
from collections import defaultdict
from datetime import datetime, timedelta
from dotenv import load_dotenv
from pathlib import Path

from config import FINMIND_TOKEN, STOCK_DIR, WHALE_DIR, WHALE_TELEGRAM_TXT, BACKTEST_DIR, STOCK_LIST_CSV, HISTORY_DIR, SI_JSON, INST_HISTORY, REPORTS_DIR
from tg_utils.telegram_sender import send_markdown_report

def load_stocklist(path):
    """讀取 StockList.csv，回傳 set of 股票代碼"""
    codes = set()
    with open(path, encoding='utf-8-sig') as f:
        reader = csv.reader(f)
        next(reader)  # 跳過標題
        for r in reader:
            if r and r[0].strip():
                codes.add(r[0].strip())
    return codes

def find_latest(prefix, folder, n=1):
    """
    找最新的符合前輟的 CSV 檔，n=1=最新，n=2=上一個不同週的檔案。
    使用日期比對而非 glob 排序，確保 Windows 下也正確。
    """
    import glob
    import re
    pattern = os.path.join(folder, f"{prefix}*.csv")
    files = glob.glob(pattern)
    if not files:
        return None

    # 用檔名中的 8 位數日期排序（YYYYMMDD）
    def extract_date(f):
        m = re.search(r'(\d{8})', os.path.basename(f))
        return m.group(1) if m else "00000000"

    files_sorted = sorted(files, key=extract_date, reverse=True)
    if n == 1:
        return files_sorted[0]

    # n=2：找「與最新檔不同週」的最接近一筆（TDCC 每週五更新）
    latest_date = extract_date(files_sorted[0])
    from datetime import datetime
    try:
        latest_week = datetime.strptime(latest_date, "%Y%m%d").isocalendar()[1]
    except ValueError:
        return files_sorted[0]

    for f in files_sorted[1:]:
        d = extract_date(f)
        try:
            if datetime.strptime(d, "%Y%m%d").isocalendar()[1] != latest_week:
                return f
        except ValueError:
            continue
    return None  # 沒有上一週的資料

def get_date_from_filename(filename):
    """從 TDCC_OD_1-5.20260605.csv 抽出日期"""
    import re
    m = re.search(r'(\d{8})', filename)
    return m.group(1) if m else "00000000"


# ══════════════════════════════════════════════════════════════
# 新增：法人 + 複合指標 輔助函式
# ══════════════════════════════════════════════════════════════

def load_inst_history():
    """載入 inst_full_history.json，回傳 {股票: {日期: {foreign_net, inv_net, dealer_net, total_net}}}"""
    if not os.path.exists(INST_HISTORY):
        print(f"⚠️  找不到 {INST_HISTORY}，法人指標將留空")
        return {}
    with open(INST_HISTORY, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_stock_industry():
    """載入 StockIndustry.json，回傳 {股票代碼: 產業名稱}"""
    if not os.path.exists(SI_JSON):
        print(f"⚠️  找不到 {SI_JSON}，產業相對報酬將無法計算")
        return {}
    with open(SI_JSON, 'r', encoding='utf-8') as f:
        return json.load(f)


def compute_inst_metrics(inst_data, code, lookback=5):
    """
    計算法人指標（近5日）。

    回傳：
      foreign_5d   : 外資近5日累計淨買超（張，正=淨買）
      inv_5d      : 投信近5日累計淨買超（張）
      dealer_5d   : 自營商近5日累計淨買超（張）
      inst_streak : 法人連續淨買超天數（total_net 同向）
      inst_agree   : 1=外資×投信方向一致，0=分歧
    """
    if code not in inst_data:
        return {'foreign_5d': None, 'inv_5d': None, 'dealer_5d': None,
                'inst_streak': None, 'inst_agree': None}

    dates = sorted(inst_data[code].keys(), reverse=True)
    if len(dates) < lookback:
        # 資料不足，取全部
        lookback = len(dates)

    recent = dates[:lookback]
    foreign_5d = sum(inst_data[code][d].get('foreign_net', 0) for d in recent) / 1000  # 張
    inv_5d     = sum(inst_data[code][d].get('inv_net', 0) for d in recent) / 1000
    dealer_5d  = sum(inst_data[code][d].get('dealer_net', 0) for d in recent) / 1000

    # 法人連續淨買超天數（逐日往前數，與最新日期同向的連續天數）
    latest_dir = 'buy' if inst_data[code][dates[0]].get('total_net', 0) > 0 else 'sell'
    streak = 0
    for d in dates:
        net = inst_data[code][d].get('total_net', 0)
        d_dir = 'buy' if net > 0 else 'sell'
        if d_dir == latest_dir:
            streak += 1
        else:
            break

    # 外資×投信方向一致性（取近5日合計的方向）
    foreign_dir = 'buy' if foreign_5d > 0 else 'sell'
    inv_dir     = 'buy' if inv_5d > 0 else 'sell'
    inst_agree = 1 if foreign_dir == inv_dir else 0

    return {
        'foreign_5d': round(foreign_5d, 1),
        'inv_5d':     round(inv_5d, 1),
        'dealer_5d': round(dealer_5d, 1),
        'inst_streak': streak,
        'inst_agree': inst_agree,
    }


def load_history(code):
    """載入 history/{code}.json，回傳依日期排序的 list[{date, close, open, high, low, volume}]"""
    path = os.path.join(HISTORY_DIR, f"{code}.json")
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    # 確保日期排序
    data.sort(key=lambda x: x['date'])
    return data


def compute_ret_vs_industry(code, industry_map, inst_data, industry_ret_cache, lookback=20):
    """
    計算個股滾動 N 日報酬 vs 產業平均。
    industry_ret_cache：dict {產業: 產業平均報酬}，由 caller 預先計算並傳入。

    回傳：
      ret_20d        : 個股近20日報酬%（None=資料不足）
      ind_ret_20d    : 產業平均近20日報酬%（None=無產業資料）
      ret_vs_ind     : 個股 - 產業（正值=跑贏產業）
    """
    hist = load_history(code)
    if len(hist) < lookback + 1:
        return {'ret_20d': None, 'ind_ret_20d': None, 'ret_vs_ind': None}

    latest_close = hist[-1]['close']
    past_close  = hist[-(lookback + 1)]['close']
    ret_20d = (latest_close - past_close) / past_close * 100 if past_close != 0 else None

    # 從快取取產業平均
    industry = industry_map.get(code)
    ind_ret_20d = industry_ret_cache.get(industry)

    ret_vs_ind = (ret_20d - ind_ret_20d) if (ret_20d is not None and ind_ret_20d is not None) else None

    return {
        'ret_20d':     round(ret_20d, 2) if ret_20d is not None else None,
        'ind_ret_20d': round(ind_ret_20d, 2) if ind_ret_20d is not None else None,
        'ret_vs_ind':  round(ret_vs_ind, 2) if ret_vs_ind is not None else None,
    }


def build_industry_ret_cache(industry_map, lookback=20):
    """
    預先計算各產業的平均報酬（一次性，避免重複讀取 history）。
    回傳 {產業名: 產業平均20日報酬%}
    """
    # 按產業分組
    groups = defaultdict(list)
    for code, ind in industry_map.items():
        groups[ind].append(code)

    cache = {}
    for ind, codes in groups.items():
        rets = []
        for code in codes:
            hist = load_history(code)
            if len(hist) < lookback + 1:
                continue
            lc = hist[-1]['close']
            pc = hist[-(lookback + 1)]['close']
            if pc != 0:
                rets.append((lc - pc) / pc * 100)
        if rets:
            cache[ind] = sum(rets) / len(rets)
    return cache


def compute_director_change(tdcc, tdcc_prev, code):
    """
    計算董監事持股（TDCC 等級15）週變化率。

    回傳：
      director_chg_pct : 等級15本週 vs 前週 變化%（正=董監事增持）
      director_pct     : 等級15佔總發行股數%
    """
    t15_now  = tdcc.get(code, {}).get('15', 0)
    t15_prev = tdcc_prev.get(code, {}).get('15', 0) if tdcc_prev else 0
    total_now = sum(tdcc.get(code, {}).values())

    director_pct = (t15_now / total_now * 100) if total_now > 0 else 0

    if t15_prev > 0:
        director_chg_pct = (t15_now - t15_prev) / t15_prev * 100
    else:
        director_chg_pct = None

    return {
        'director_chg_pct': round(director_chg_pct, 3) if director_chg_pct is not None else None,
        'director_pct':     round(director_pct, 2),
    }


def compute_composite_score(inst, director, ret, ratio):
    """
    將各維度標準化後給分，計算複合指標（0~100）。

    各維度：
      foreign_5d  : 標準化 Z-score，+Z=法人淨買超
      inst_agree  : 一致=1 分，不合=0 分
      director_chg: 週變化% → 正值加分
      ret_vs_ind  : vs 產業，+ = 超額報酬
      ratio (TDCC): 主力/散戶比 → 越高越好
    """
    # Z-score 標準化（以 None=0 處理）
    def z(val, mean, std):
        if val is None or std == 0 or std is None:
            return 0
        return (val - mean) / std

    # 各維度簡易平均（不做 walk-forward window，直接以信號池估算 mean/std）
    # Phase 2 回測時會重新校正，這裡先用信號池均值當 proxy
    # 分別對各維度給分：-2 ~ +2 → 0~100
    score = 50  # 基準分

    # 外資 5日累計（+Z=加分）
    f5d = inst.get('foreign_5d')
    if f5d is not None:
        # 以 0 為分界：正值加分，負值減分（經驗：每 1000 張 ≈ 5分）
        score += max(-25, min(25, f5d / 1000 * 5))

    # 方向一致
    score += 10 if inst.get('inst_agree') == 1 else -5

    # 董監事增持
    dchg = director.get('director_chg_pct')
    if dchg is not None:
        score += max(-15, min(15, dchg * 2))

    # vs 產業
    rvi = ret.get('ret_vs_ind')
    if rvi is not None:
        score += max(-20, min(20, rvi * 4))

    # TDCC 主力比（已有 ratio，直接標準化到 0~15 分）
    if ratio is not None:
        score += max(0, min(15, ratio * 20))

    return max(0, min(100, round(score, 1)))

def load_tdcc(path):
    """讀 TDCC，回傳 {股票代碼: {分級: 股數}}"""
    stock_data = defaultdict(lambda: defaultdict(int))
    f = open(path, encoding='utf-8-sig')
    reader = csv.reader(f)
    next(reader)
    for r in reader:
        if r and r[0].strip():
            code = r[1].strip()  # 移除空白
            tier = r[2]
            shares = int(r[4]) if r[4] else 0
            stock_data[code][tier] += shares
    return stock_data

def load_twse(path):
    """讀 TWSE，回傳 {股票代碼: {收盤, 漲跌%, 成交量, 名稱}}"""
    twse = {}
    f = open(path, encoding='utf-8-sig')
    reader = csv.reader(f)
    for r in reader:
        if not r or len(r) < 10:
            continue
        code = r[0].strip()  # 移除空白
        if not code.isdigit() or len(code) != 4:
            continue
        try:
            name = r[1].strip()
            close = float(r[8].replace(',', '')) if r[8].strip() else 0
            pct_raw = r[10].strip() if len(r) > 10 else '0'
            pct = float(pct_raw) if pct_raw not in ['-', ''] else 0
            vol = int(r[2].replace(',', '')) if r[2].strip().replace(',', '').isdigit() else 0
            twse[code] = {'name': name, 'close': close, 'pct': pct, 'vol': vol}
        except:
            pass
    return twse


# ════════════════════════════════════════════════════════════════════════════
# 融資融券資料（FinMind Margin）
# ════════════════════════════════════════════════════════════════════════════

def load_margin(stock_codes: set) -> dict:
    """
    讀取最新的 Margin JSON，回傳 {股票代碼: {MarginPurchaseTodayBalance, ShortSaleTodayBalance, ...}}。
    只回傳有實值的股票（None 表示當日無此檔或無資料）。"""
    margin_dir = Path.home() / "Documents" / "StockInfos" / "Margin"
    if not margin_dir.exists():
        return {}
    files = sorted(margin_dir.glob("*.json"), reverse=True)
    if not files:
        return {}
    with open(files[0], encoding="utf-8") as f:
        data = json.load(f)
    result = {}
    stocks = data.get("stocks", {})
    for code in stock_codes:
        if code in stocks and isinstance(stocks[code], dict) and not stocks[code].get("empty"):
            mp = stocks[code].get("MarginPurchaseTodayBalance")
            ss = stocks[code].get("ShortSaleTodayBalance")
            if mp is not None or ss is not None:
                result[code] = stocks[code]
    return result


# ════════════════════════════════════════════════════════════════════════════
# P/E 查詢（FinMind 財報）
# ════════════════════════════════════════════════════════════════════════════

def _finmind_pe(code: str, token: str) -> tuple[float | None, float | None]:
    """
    用 FinMind 取最新季度 EPS，搭配 TWSE close 計算 P/E。
    回傳 (pe, eps_latest)。
    失敗 / 無資料 → (None, None)。
    """
    params = f"token={token}&dataset=TaiwanStockFinancialStatements&data_id={code}&start_date=2025-01-01"
    url = f"https://api.finmindtrade.com/api/v4/data?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read())
            if data.get("status") in (402, 403, 404):
                return None, None
            rows = data.get("data", [])
    except Exception:
        return None, None

    if not rows:
        return None, None

    # 取最新一筆 EPS
    eps_rows = [r for r in rows if r.get("type") == "EPS"]
    if not eps_rows:
        return None, None

    latest = eps_rows[-1]   # 已按日期排序，取最後一筆
    eps_val = float(latest["value"])
    if eps_val == 0:
        return None, None
    return None, eps_val   # P/E 稍後用 TWSE close 計算


def fetch_pe_batch(codes: list[str], token: str, max_stocks: int = 50) -> dict[str, dict]:
    """
    批次查詢多檔股票的 P/E。
    只取信號名單前 max_stocks 檔，避免 API 額度炸裂。
    回傳 {代碼: {"pe": float, "eps": float}}。
    """
    results = {}
    for code in codes[:max_stocks]:
        pe, eps = _finmind_pe(code, token)
        if eps is not None:   # eps 有拿到就存（pe 可能還是 None，但可從 TWSE close 算出）
            results[code] = {"pe": pe, "eps": eps}
        time.sleep(0.3)   # rate limit 友善
    return results


# ════════════════════════════════════════════════════════════════════════════
# 借券明細（FinMind TaiwanStockSecuritiesLending）
# ════════════════════════════════════════════════════════════════════════════

def fetch_securities_lending_batch(codes: list[str], token: str,
                                   days: int = 30) -> dict[str, dict]:
    """
    批次查詢借券明細（TaiwanStockSecuritiesLending）。
    只查 top 30 檔熱點股票，每檔延遲 0.5s 全額節流。

    回傳 {代碼: {
        "借券張數": int,      # 近30日累計借券張數（= 機構融券借出）
        "平均費率": float,   # 平均借券費率（年化）
        "借券動機": str,      # "避險"/"投機"/"正常"
    }}
    """
    import ssl, urllib.request, json as _json

    start_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    ctx = ssl._create_unverified_context()
    results = {}

    for code in codes[:30]:
        params = f"token={token}&dataset=TaiwanStockSecuritiesLending&data_id={code}&start_date={start_date}"
        url = f"https://api.finmindtrade.com/api/v4/data?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
                raw = _json.loads(r.read())
            if raw.get("status") != 200:
                time.sleep(0.5)
                continue
            rows = raw.get("data", [])
            if not rows:
                time.sleep(0.5)
                continue

            # 只看「借券」（transaction_type == "借券"），不看不重要的還券
            lend_rows = [r for r in rows if str(r.get("transaction_type", "")) == "借券"]
            if not lend_rows:
                time.sleep(0.5)
                continue

            total_vol = sum(r.get("volume", 0) for r in lend_rows)
            avg_fee = sum(r.get("fee_rate", 0) for r in lend_rows) / len(lend_rows)

            # 借券動機研判（純經驗規則）：
            # 費率 > 3% → 借券需求高（可能是避險或投機性做空）
            # 費率 1~3% → 正常借券需求
            # 費率 < 1% → 供給充足，機構正常對沖
            if avg_fee > 3.0:
                motive = "避險"
            elif avg_fee > 1.0:
                motive = "正常"
            else:
                motive = "投機"

            results[code] = {
                "借券張數": total_vol,
                "平均費率": round(avg_fee, 4),
                "借券動機": motive,
            }
        except Exception:
            pass
        time.sleep(0.5)

    return results

def analyze():
    # 讀取股票池
    stocklist = load_stocklist(STOCK_LIST_CSV)
    print(f"📋 股票池：{len(stocklist)} 支（來自 StockList.csv）")

    # 找最新的 TDCC（最新）與 TDCC（前一週）以及 TWSE
    tdcc_file     = find_latest("TDCC_OD_1-5", STOCK_DIR, n=1)
    tdcc_prev_file = find_latest("TDCC_OD_1-5", STOCK_DIR, n=2)  # 前週對比用
    twse_file     = find_latest("TWSE_MI_INDEX", STOCK_DIR)

    if not tdcc_file or not twse_file:
        print("找不到檔案")
        return

    tdcc_date = get_date_from_filename(tdcc_file)
    twse_date = get_date_from_filename(twse_file)

    # TWSE 為「昨日」（早上分析時今日尚未收盤），標記說明
    lines = []
    lines.append(f"## 📊 台股大戶動向｜{tdcc_date[:4]}/{tdcc_date[4:6]}/{tdcc_date[6:]}")
    lines.append("")
    lines.append(f"- 分析時間：{datetime.now().strftime('%H:%M')}（本報告反映昨日收盤表現）")
    lines.append(f"- TDCC資料日：{tdcc_date[:4]}/{tdcc_date[4:6]}/{tdcc_date[6:]}（每週更新）")
    lines.append(f"- TWSE資料日：{twse_date[:4]}/{twse_date[4:6]}/{twse_date[6:]}")
    lines.append("")

    print(f"📂 載入 TDCC: {os.path.basename(tdcc_file)}")
    tdcc = load_tdcc(tdcc_file)
    print(f"   {len(tdcc)} 支股票")

    # 前週 TDCC（用於變化量計算）
    tdcc_prev = {}
    tdcc_prev_ratio = {}
    if tdcc_prev_file:
        print(f"📂 載入前週 TDCC: {os.path.basename(tdcc_prev_file)}")
        tdcc_prev = load_tdcc(tdcc_prev_file)
        for code, tiers in tdcc_prev.items():
            t1  = tiers.get('1', 0)
            t17 = tiers.get('17', 0)
            tdcc_prev_ratio[code] = (t1 / t17 * 100) if t17 > 0 else 0

    print(f"📂 載入 TWSE: {os.path.basename(twse_file)}")
    twse = load_twse(twse_file)
    print(f"   {len(twse)} 支個股")

    # 額外資料
    print(f"📂 載入 inst_full_history.json ...")
    inst_history = load_inst_history()
    print(f"   {len(inst_history)} 支股票的法人資料")

    print(f"📂 載入 StockIndustry.json ...")
    industry_map = load_stock_industry()
    print(f"   {len(industry_map)} 支股票的產業分類")

    # 預先建立產業報酬快取（一次性，避免對每檔重複讀取 history）
    print(f"🔧 建立產業報酬快取（20日）...")
    industry_ret_cache = build_industry_ret_cache(industry_map, lookback=20)
    print(f"   {len(industry_ret_cache)} 個產業有報酬資料")

    # 讀取融資融券
    print(f"📂 載入 Margin（FinMind）...")
    margin_data = load_margin(set(stocklist))
    print(f"   {len(margin_data)} 支股票有 Margin 資料")

    signals = []
    for code in tdcc:
        # 只分析股票池中的股票
        if code not in stocklist:
            continue

        if code not in twse:
            continue

        t1 = tdcc[code].get('1', 0)
        t17 = tdcc[code].get('17', 0)
        t15 = tdcc[code].get('15', 0)
        total = sum(tdcc[code].values())

        # 主力/散戶比（%）+ 前週變化量
        ratio = (t1 / t17 * 100) if t17 > 0 else 0
        prev_ratio = tdcc_prev_ratio.get(code, None)
        ratio_delta = (ratio - prev_ratio) if prev_ratio is not None else None
        # 分級15（董監）佔比
        tier15_pct = (t15 / total * 100) if total > 0 else 0

        price = twse[code]
        close = price['close']
        pct = price['pct']
        vol = price['vol']
        name = price['name']

        # ── 新增：法人維度 ──────────────────────────────
        inst = compute_inst_metrics(inst_history, code, lookback=5)

        # ── 新增：產業相對報酬 ──────────────────────────
        ret = compute_ret_vs_industry(code, industry_map, inst_history, industry_ret_cache, lookback=20)

        # ── 新增：董監事持股週變化 ─────────────────────
        director = compute_director_change(tdcc, tdcc_prev, code)

        # ── 新增：複合指標 ─────────────────────────────
        composite = compute_composite_score(inst, director, ret, ratio)

        # ── 新增：融資融券 ────────────────────────────
        margin_row = margin_data.get(code, {})
        mp_bal = margin_row.get("MarginPurchaseTodayBalance")   # 融資餘額
        ss_bal = margin_row.get("ShortSaleTodayBalance")        # 融券餘額
        mp_chg = None
        ss_chg = None
        if mp_bal is not None and margin_row.get("MarginPurchaseYesterdayBalance") is not None:
            mp_chg = mp_bal - margin_row["MarginPurchaseYesterdayBalance"]
        if ss_bal is not None and margin_row.get("ShortSaleYesterdayBalance") is not None:
            ss_chg = ss_bal - margin_row["ShortSaleYesterdayBalance"]

        # 資券比（融資/融券）：比值>3 代表散戶偏多（保守），<1 代表散戶偏空
        ratio_margin = round(mp_bal / ss_bal, 1) if (ss_bal and ss_bal > 0 and mp_bal is not None) else None

        # Margin 買進訊號：融資餘額日增 > 500 且 融券日增 < 0（還錢了結）
        margin_signal = None
        if mp_chg is not None and ss_chg is not None:
            if mp_chg > 500 and ss_chg < 0:
                margin_signal = "買"
            elif mp_chg < -300 and ss_chg > 100:
                margin_signal = "賣"
            elif mp_chg > 1000:
                margin_signal = "軋空"

        signals.append({
            'code': code, 'name': name,
            'close': close, 'pct': pct, 'vol': vol,
            't1': t1, 't17': t17, 't15': t15, 'total': total,
            'ratio': ratio, 'ratio_delta': ratio_delta, 'tier15_pct': tier15_pct,
            # 新增欄位
            'foreign_5d': inst['foreign_5d'],
            'inv_5d':     inst['inv_5d'],
            'dealer_5d':  inst['dealer_5d'],
            'inst_streak': inst['inst_streak'],
            'inst_agree':  inst['inst_agree'],
            'director_chg_pct': director['director_chg_pct'],
            'director_pct':     director['director_pct'],
            'ret_20d':     ret['ret_20d'],
            'ind_ret_20d': ret['ind_ret_20d'],
            'ret_vs_ind':  ret['ret_vs_ind'],
            'composite':   composite,
            # Margin 欄位
            'margin_purchase_bal': mp_bal,
            'margin_short_bal':    ss_bal,
            'margin_purchase_chg': mp_chg,
            'margin_short_chg':    ss_chg,
            'margin_ratio':        ratio_margin,
            'margin_signal':       margin_signal,
        })

    # === 訊號分類 ===

    # 1. 買進訊號：主力/散戶比高（>0.5%）+ 價格漲 > 1.5%
    buy = [s for s in signals if s['ratio'] > 0.5 and s['pct'] > 1.5]
    buy.sort(key=lambda x: x['ratio'], reverse=True)

    # 2. 賣出訊號：主力/散戶比低（<0.3%）+ 價格跌 > -1.5%
    sell = [s for s in signals if s['ratio'] < 0.3 and s['pct'] < -1.5]
    sell.sort(key=lambda x: x['ratio'])

    # 3. 主力青睞：分級1/分級17 比值最高的前20支
    top_ratio = sorted(signals, key=lambda x: x['ratio'], reverse=True)[:20]

    # 4. 價格波動大的股票（漲跌 > 3% 或 < -3%）
    volatile = [s for s in signals if abs(s['pct']) > 3 and s['vol'] > 10000]
    volatile.sort(key=lambda x: abs(x['pct']), reverse=True)

    # 5. 融資融券訊號：有 Margin 資料的股票
    margin_signals = [s for s in signals if s.get('margin_signal') is not None]
    margin_signals.sort(key=lambda x: x.get('margin_purchase_chg', 0) or 0, reverse=True)

    # ── P/E 查詢（只查上述五類名單，避免 API 額度炸裂）────────────────
    pe_codes = list({s['code'] for s in buy + sell + top_ratio + volatile + margin_signals})
    print(f"🔍 查詢 P/E：{len(pe_codes)} 檔 ...")
    pe_data = fetch_pe_batch(pe_codes, FINMIND_TOKEN, max_stocks=60)
    print(f"   P/E 取得：{len(pe_data)} 檔")

    # ── 借券明細（FinMind SecuritiesLending，只查 top_ratio 前30檔熱點）────────
    lending_codes = [s['code'] for s in top_ratio[:30]]
    print(f"🔍 查詢借券明細（TaiwanStockSecuritiesLending）：{len(lending_codes)} 檔 ...")
    lending_data = fetch_securities_lending_batch(lending_codes, FINMIND_TOKEN, days=30)
    print(f"   借券取得：{len(lending_data)} 檔")

    def _pe_row(s, prefix=""):
        """回傳單行股票分析字串（代碼 名稱 價格 P/E 內容）。"""
        code = s['code']
        name = s['name']
        close = s['close']
        pct   = s['pct']
        pe_d  = pe_data.get(code, {})
        pe    = pe_d.get("pe")
        eps   = pe_d.get("eps")
        # eps 有了，用 TWSE close 算 P/E
        if eps and close > 0 and pe is None:
            pe = round(close / eps, 1)
        ratio = s['ratio']
        delta = s['ratio_delta']
        f5d   = s.get('foreign_5d')
        inst_agree = s.get('inst_agree')
        dir_pct = s.get('tier15_pct', 0)
        composite = s.get('composite', 0)

        pe_str  = f"P/E {pe:.1f}" if pe else "P/E N/A"
        delta_s = f"{delta:+.3f}%" if delta is not None else "週 N/A"
        f5d_s   = f"{f5d:+,}" if f5d is not None else ""

        # Emoji 方向
        arrow = "▲" if pct > 0 else "▼" if pct < 0 else "─"
        inst_emoji = "✅同向" if inst_agree == 1 else "⚠️分歧" if inst_agree == 0 else ""

        content = (
            f"{prefix}{code} {name} {close}元 {pe_str}\n"
            f"{prefix}  ↳ {arrow}{abs(pct):.2f}% | 主力/散戶={ratio:.3f}%({delta_s}) | "
            f"外資5d={f5d_s} {inst_emoji} | 董監={dir_pct:.1f}%\n"
            f"{prefix}  ↳ 複合指標 {composite:.1f}"
        )
        return content

    # === 輸出報告 ===
    os.makedirs(WHALE_DIR, exist_ok=True)

    # 買進
    lines.append("### 🏆 買進訊號")
    if buy:
        lines.append("")
        lines.append("| 股票 | 名稱 | 收盤 | 本益比 | 主力% | 週主力% | 漲跌% |")
        lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: |")
        for s in buy[:10]:
            pe_d  = pe_data.get(s['code'], {})
            eps   = pe_d.get("eps")
            pe    = pe_d.get("pe") or (round(s['close'] / eps, 1) if eps and s['close'] > 0 else None)
            delta_s = f"{s['ratio_delta']:>+7.3f}%" if s['ratio_delta'] is not None else "    N/A"
            pe_s  = f"{pe:.1f}" if pe else "N/A"
            lines.append(
                f"| {s['code']} | {s['name']} | {s['close']:.2f} | {pe_s} | "
                f"{s['ratio']:>+.3f}% | {delta_s} | {s['pct']:>+.2f}% |"
            )
    else:
        lines.append("- 無符合條件股票（條件：主力/散戶比>0.5% 且 漲跌>1.5%）")
    lines.append("")

    # 賣出
    lines.append("### ⚠️ 賣出警訊")
    if sell:
        lines.append("")
        lines.append("| 股票 | 名稱 | 收盤 | 本益比 | 主力% | 週主力% | 漲跌% |")
        lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: |")
        for s in sell[:10]:
            pe_d  = pe_data.get(s['code'], {})
            eps   = pe_d.get("eps")
            pe    = pe_d.get("pe") or (round(s['close'] / eps, 1) if eps and s['close'] > 0 else None)
            delta_s = f"{s['ratio_delta']:>+7.3f}%" if s['ratio_delta'] is not None else "    N/A"
            pe_s  = f"{pe:.1f}" if pe else "N/A"
            lines.append(
                f"| {s['code']} | {s['name']} | {s['close']:.2f} | {pe_s} | "
                f"{s['ratio']:>+.3f}% | {delta_s} | {s['pct']:>+.2f}% |"
            )
    else:
        lines.append("- 無符合條件股票（條件：主力/散戶比<0.3% 且 漲跌<-1.5%）")
    lines.append("")

    # 主力偏愛（+ P/E）
    lines.append("### 📈 主力偏愛")
    lines.append("")
    lines.append("| 股票 | 名稱 | 收盤 | 本益比 | 主力% | 週主力% | 董監% | 漲跌% |")
    lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for s in top_ratio:
        pe_d  = pe_data.get(s['code'], {})
        eps   = pe_d.get("eps")
        pe    = pe_d.get("pe") or (round(s['close'] / eps, 1) if eps and s['close'] > 0 else None)
        delta_s = f"{s['ratio_delta']:>+7.3f}%" if s['ratio_delta'] is not None else "    N/A"
        pe_s  = f"{pe:.1f}" if pe else "N/A"
        lines.append(
            f"| {s['code']} | {s['name']} | {s['close']:.2f} | {pe_s} | "
            f"{s['ratio']:>+.3f}% | {delta_s} | {s['tier15_pct']:.1f}% | {s['pct']:>+.2f}% |"
        )
    lines.append("")
    # 機構借券觀察（FinMind TaiwanStockSecuritiesLending）
    if lending_data:
        lines.append("### 🔍 機構借券觀察")
        lines.append("")
        lines.append("| 股票 | 名稱 | 收盤 | P/E | 借券(萬張) | 平均費率 | 動機 |")
        lines.append("| ---: | --- | ---: | ---: | ---: | ---: | --- |")
        lend_sorted = sorted(lending_data.items(), key=lambda x: x[1]["借券張數"], reverse=True)
        for code, ld in lend_sorted[:15]:
            name_map = {s['code']: s['name'] for s in signals}
            twse_close_map = {s['code']: s['close'] for s in signals}
            name = name_map.get(code, code)
            close = twse_close_map.get(code, 0)
            pe_d = pe_data.get(code, {})
            eps = pe_d.get("eps")
            pe = pe_d.get("pe") or (round(close / eps, 1) if eps and close > 0 else None)
            pe_s = f"{pe:.1f}" if pe else "N/A"
            vol_w = ld["借券張數"] / 10000
            fee_s = f"{ld['平均費率']:.2f}%"
            motive_s = ld["借券動機"]
            motive_icon = "🛡️避險" if motive_s == "避險" else "📊正常" if motive_s == "正常" else "⚠️投機"
            lines.append(
                f"| {code} | {name} | {close:.2f} | {pe_s} | "
                f"{vol_w:.1f} | {fee_s} | {motive_icon} |"
            )
        lines.append("")
        lines.append("- 借券張數越多 → 機構融券需求越高（可能做空或對冲）")
        lines.append("- 費率 > 3% = 避險需求高；1~3% = 正常需求；< 1% = 投機性做空")
        lines.append("")
    else:
        lines.append("### 🔍 機構借券觀察")
        lines.append("- 無借券資料（可能為非熱門股票）")
        lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("### 備註")
    lines.append("- 分級1/分級17比值越高，代表大戶持股相對散戶越多")
    lines.append("- 分級15=董監事/特定身份，佔比高代表經營層持股集中")
    lines.append("- 「週主力%」為相較於前一週的主力/散戶比變動（↑=主力續抱，↓=散戶接手）")
    lines.append("- P/E（本益比）＝目前股價／每股盈餘，越低越便宜；N/A 代表無財報或 EPS 為零")
    lines.append("")

    # 6. 融資融券訊號
    if margin_signals:
        lines.append("### 💰 融資融券訊號")
        lines.append("")
        lines.append("| 股票 | 名稱 | 收盤 | P/E | 融資餘額 | 日增 | 融券餘額 | 日增 | 訊號 |")
        lines.append("| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
        for s in margin_signals[:10]:
            pe_d  = pe_data.get(s['code'], {})
            eps   = pe_d.get("eps")
            pe    = pe_d.get("pe") or (round(s['close'] / eps, 1) if eps and s['close'] > 0 else None)
            mp_bal = f"{s.get('margin_purchase_bal', 0):,}" if s.get('margin_purchase_bal') is not None else "N/A"
            ss_bal = f"{s.get('margin_short_bal', 0):,}" if s.get('margin_short_bal') is not None else "N/A"
            mp_chg_s = f"{s.get('margin_purchase_chg', 0):+,}" if s.get('margin_purchase_chg') is not None else "N/A"
            ss_chg_s = f"{s.get('margin_short_chg', 0):+,}" if s.get('margin_short_chg') is not None else "N/A"
            sig = s.get('margin_signal', '')
            pe_s  = f"{pe:.1f}" if pe else "N/A"
            lines.append(
                f"| {s['code']} | {s['name']} | {s['close']:.2f} | {pe_s} | "
                f"{mp_bal} | {mp_chg_s} | {ss_bal} | {ss_chg_s} | {sig} |"
            )
        lines.append("")
        lines.append("- 訊號「買」= 融資增>500 且融券減；「賣」= 融資減>300 且融券增>100；「軋空」= 融資增>1000")
    else:
        lines.append("### 💰 融資融券訊號")
        lines.append("- 無符合條件股票")

    lines.append("")
    lines.append("- ⚠️ 僅供參考，不構成投資建議")

    report = "\n".join(lines)
    print(report)

    out_txt = os.path.join(WHALE_DIR, f"WhaleReport_{tdcc_date}.txt")
    with open(out_txt, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"\n✅ 報告已儲存：{out_txt}")

    # 同步到整合者固定檔名
    reports_whale = REPORTS_DIR / "whale.txt"
    with open(reports_whale, 'w', encoding='utf-8') as f:
        f.write(report)

    # ── 輸出報告 + 發送 Telegram（走 sendRichMessage）────────────────────
    # ── 寫入供晨報統一發送───────────────────────────────
    WHALE_TELEGRAM_TXT.parent.mkdir(parents=True, exist_ok=True)
    WHALE_TELEGRAM_TXT.write_text(report, encoding="utf-8")
    print(f"✅ 報告已寫入：{WHALE_TELEGRAM_TXT}")

    # ══════════════════════════════════════════════════════════════
    # Phase 1 產出：寫出複合指標 CSV（供 Phase 2 回測使用）
    # ══════════════════════════════════════════════════════════════
    indicator_fields = [
        'code', 'name', 'industry',
        'close', 'pct', 'vol',
        'ratio', 'ratio_delta',
        'foreign_5d', 'inv_5d', 'dealer_5d',
        'inst_streak', 'inst_agree',
        'director_chg_pct', 'director_pct',
        'ret_20d', 'ind_ret_20d', 'ret_vs_ind',
        'composite',
        'margin_purchase_bal', 'margin_short_bal',
        'margin_purchase_chg', 'margin_short_chg',
        'margin_ratio', 'margin_signal',
    ]
    out_csv = os.path.join(WHALE_DIR, f"indicators_{tdcc_date}.csv")
    with open(out_csv, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=indicator_fields)
        writer.writeheader()
        for s in signals:
            row = {k: s.get(k, '') for k in indicator_fields}
            # 產業別另外查（避免重查）
            row['industry'] = industry_map.get(s['code'], '')
            writer.writerow(row)
    print(f"✅ 指標 CSV 已儲存：{os.path.basename(out_csv)}（{len(signals)} 檔）")

if __name__ == "__main__":
    analyze()