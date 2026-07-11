#!/usr/bin/env python3
"""
台股注意股警示掃描（TWSE 注意股條件搶先計算版）

目標：在 TWSE 官方下午公布前，當天收盤後立即算出可能上注意股名單的股票。

可搶先的條件（我們能算的）：
  ① 收盤價價差過大：6日內任意2日收盤價差 ≥ 一定金額（依股價區間）
  ② 週轉率過高：當日週轉率 ≥ 15%
  ③ 累積漲幅過大：6日累積漲幅 ≥ 30%（過去政策上路後常用門檻）
  ④ 本益比過高：本益比 ≥ 25倍（需有 EPS 資料）
  ⑤ 股價淨值比過高：P/B ≥ 4倍（需有每股淨值資料）

無法搶先的條件（需要借券資料，暫不實作）：
  - 借券賣出占成交量比率
  - 借券賣出較60日均值放大倍數

使用時機：
  - 收盤後立即執行（17:30 cron job 的前置步驟）
  - 輸出 watchlist_alert.csv → 組進當日收盤報告

輸出格式（CSV）：
  code,name,alert_reasons,close,pct_chg_6d,turnover_rate,pe,pbr,reason_detail

作者：分析師系統 v2
日期：2026-07-08
"""

import csv
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

# ── 路徑設定 ────────────────────────────────────────────────
SCRIPTS_DIR = Path(__file__).parent
HIST_DIR    = Path(r"C:\Users\Claw\Documents\StockInfos\backtest\history")
TWSE_DIR    = Path(r"C:\Users\Claw\Documents\StockInfos")
SYNC_DIR    = Path(r"C:\Users\Claw\Documents\HermesSync")
OUT_CSV     = SYNC_DIR / "watchlist_alert.csv"

# ── 警示門檻 ────────────────────────────────────────────────
TURNOVER_THRESHOLD   = 15.0   # 週轉率 ≥ 15%
GAIN_6D_THRESHOLD   = 30.0   # 6日累積漲幅 ≥ 30%
PRICE_RANGE_PCT     = 20.0   # 6日內最高-最低 / 最低 ≥ 20%（相對區間）
PE_THRESHOLD        = 25.0   # 本益比 ≥ 25
PB_THRESHOLD        = 4.0    # 股價淨值比 ≥ 4

# TWSE 官方注意股判定（六日價差門檻，按股價區間）
# 欣興(3037) 228元差、南電(8046) 155元差、國巨 235元差、致茂 195元差
# 6日內「起日」到「訖日」收盤價差達一定金額，且當日為最近六日最低
# 我們用「6日內任意2日價差」來近似
PRICE_GAP_RANGES = [
    (0,    50,    12),   # 0~50元：12元差
    (50,   100,   20),   # 50~100：20元差
    (100,  200,   35),   # 100~200：35元差
    (200,  500,   50),   # 200~500：50元差
    (500,  1000,  80),   # 500~1000：80元差
    (1000, 9999,  120),  # 1000+：120元差
]

def get_price_gap_threshold(price):
    for low, high, gap in PRICE_GAP_RANGES:
        if low <= price < high:
            return gap
    return 120

# ── 讀取 TWSE 日線 CSV ─────────────────────────────────────
# ── 讀取 TWSE 日線 CSV ─────────────────────────────────────
def get_latest_twse_csv(twse_dir):
    """抓最新日期的 TWSE_MI_INDEX CSV"""
    csv_files = sorted(twse_dir.glob("TWSE_MI_INDEX.*.csv"), reverse=True)
    for f in csv_files:
        date_str = f.stem.replace("TWSE_MI_INDEX.", "")
        try:
            dt = datetime.strptime(date_str, "%Y%m%d")
            if dt.weekday() < 5:
                return f, date_str
        except ValueError:
            continue
    return None, None

def load_twse_all(trade_date):
    """
    讀取今日 TWSE CSV，回傳 {代號: {close, open, high, low, vol, pct, prev_close, date}}
    也順便讀取近5個歷史交易日，建立 6 日高/低陣列
    """
    twse_dir = Path(r"C:\Users\Claw\Documents\StockInfos")
    csv_files = sorted(twse_dir.glob("TWSE_MI_INDEX.*.csv"), reverse=True)

    # 找出今日與近5個歷史交易日
    trading_days = []
    for f in csv_files:
        date_str = f.stem.replace("TWSE_MI_INDEX.", "")
        try:
            dt = datetime.strptime(date_str, "%Y%m%d")
            if dt.weekday() < 5:
                trading_days.append((date_str, f))
        except ValueError:
            continue
        if len(trading_days) >= 6:
            break

    # 從 filename 取 date（不用 datetime parsing）
    latest_date = trade_date
    result = {}  # code -> {close, open, high, low, vol, pct, prev_close, date}

    for date_str, f in trading_days:
        with open(f, encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            for row in reader:
                if len(row) < 12:
                    continue
                code = row[0].strip()
                if not code.isdigit() or len(code) != 4:
                    continue
                try:
                    close    = float(row[8].replace(",", ""))
                    prev_cls = float(row[11].replace(",", ""))
                    chg_val  = float(row[10].replace(",", ""))
                    pct      = -chg_val / prev_cls * 100 if prev_cls else 0
                    open_    = float(row[5].replace(",", ""))
                    high     = float(row[6].replace(",", ""))
                    low      = float(row[7].replace(",", ""))
                    vol      = float(row[2].replace(",", ""))
                except (ValueError, IndexError):
                    continue
                if close <= 0:
                    continue
                entry = {
                    "date":        date_str,
                    "close":       close,
                    "prev_close":  prev_cls,
                    "open":        open_,
                    "high":        high,
                    "low":         low,
                    "vol":         vol,
                    "pct":         pct,
                }
                if code not in result:
                    result[code] = []
                result[code].append(entry)

    return result  # code -> list of {date, close, ...} 由新到舊

def compute_6d_metrics(twse_all, code):
    """從 TWSE 歷史資料計算 6 日指標"""
    entries = twse_all.get(code, [])
    # 已經由新到舊排列
    recent = entries[:6]  # 最近 6 個交易日（包含今日）
    if len(recent) < 2:
        return None
    closes  = [e["close"] for e in recent]
    highs   = [e["high"]  for e in recent]
    lows    = [e["low"]   for e in recent]

    cur_close = closes[0]
    max_gap   = max(abs(closes[i]-closes[j]) for i in range(len(closes)) for j in range(i+1,len(closes)))
    gain_6d   = (closes[0]-closes[-1])/closes[-1]*100 if closes[-1] else 0
    high_6d   = max(highs)
    low_6d    = min(lows)
    is_6d_low = cur_close == min(closes)

    return {
        "close":    cur_close,
        "max_gap":  max_gap,
        "gain_6d":  gain_6d,
        "high_6d":  high_6d,
        "low_6d":   low_6d,
        "is_6d_low": is_6d_low,
        "pct_chg":  recent[0].get("pct", 0),
        "vol":      recent[0].get("vol", 0),
    }

# ── 讀取歷史 K 線（算 6 日高低區間、累積漲幅）───────────────
def load_history(code):
    """讀 history JSON，回傳收盤價列表（由新到舊）"""
    json_path = HIST_DIR / f"{code}.json"
    if not json_path.exists():
        return []
    try:
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
        # 支援兩種格式：list 直接是 records，或 dict 含 "records" key
        records = data if isinstance(data, list) else data.get("records", [])
        closes = [float(r["close"]) for r in records]
        return closes
    except Exception:
        return []

def calc_price_range_6d(closes):
    """6日內任意2日最大價差（绝对值），同時計算6日累積漲幅"""
    if len(closes) < 2:
        return 0, 0
    # 取最近6日（包含今日在內）
    recent = closes[:min(6, len(closes))]
    if len(recent) < 2:
        return 0, 0

    # 最大價差
    max_gap = 0
    for i in range(len(recent)):
        for j in range(i+1, len(recent)):
            gap = abs(recent[i] - recent[j])
            if gap > max_gap:
                max_gap = gap

    # 6日累積漲幅（第一日到最後一日）
    gain_6d = (recent[0] - recent[-1]) / recent[-1] * 100 if recent[-1] > 0 else 0

    return max_gap, gain_6d

def calc_turnover_rate_estimate(vol, close, shares_outstanding=50_000_000):
    """估算週轉率 = 成交量 / 發行股數 × 100%"""
    # 一般發行股數預設 5000萬股，針對熱門股可從 StockList 取得真實數值
    if shares_outstanding <= 0:
        shares_outstanding = 50_000_000
    return (vol / shares_outstanding) * 100

# ── 讀取 StockList 財報資料（P/E、P/B）──────────────────────
def load_stocklist_financial():
    """讀 StockList.csv，取出 code → (eps, book_value, industry_pe, industry_pb)"""
    stocklist = Path(r"C:\Users\Claw\Documents\StockInfos\StockList.csv")
    if not stocklist.exists():
        return {}
    financial = {}
    with open(stocklist, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = row.get("股票代號", "").strip()
            if not code.isdigit():
                continue
            try:
                eps        = float(row.get("EPS", 0) or 0)
                book_value = float(row.get("每股淨值", 0) or 0)
            except ValueError:
                eps = book_value = 0
            financial[code] = {"eps": eps, "bv": book_value}
    return financial

# ── 讀取歷史收盤算 EPS（用最近四季）────────────────────────
def calc_pe_from_history(code, current_close, hist_closes):
    """從歷史日線估算近四季 EPS（簡化版：取近 60 日均價 / 平均殖利率反推）"""
    if len(hist_closes) < 60 or current_close <= 0:
        return None
    # 取近 60 日均價當作合理股價，用平均本益比 20 反推 eps
    avg_60d = sum(hist_closes[:60]) / min(60, len(hist_closes))
    # 更準確：直接用 StockList 的 EPS（若有的話）
    fin = stocklist_financial.get(code, {})
    eps = fin.get("eps", 0)
    if eps > 0 and current_close > 0:
        pe = current_close / eps
        return pe
    return None

def calc_pb_from_history(code, current_close):
    """從 StockList 的每股淨值算 P/B"""
    fin = stocklist_financial.get(code, {})
    bv = fin.get("bv", 0)
    if bv > 0 and current_close > 0:
        return current_close / bv
    return None

# ── 主掃描邏輯 ─────────────────────────────────────────────
def scan():
    print("=== 台股注意股警示掃描 ===")

    # 1. 找出今日 TWSE CSV
    twse_csv, trade_date = get_latest_twse_csv(TWSE_DIR)
    if not twse_csv:
        print("❌ 找不到今日 TWSE CSV")
        return []
    print(f"  今日資料：{trade_date}")

    # 2. 一次載入今日+近5個歷史交易日
    twse_all = load_twse_all(trade_date)
    print(f"  TWSE 上市股：{len(twse_all)} 檔")

    # 3. 載入財報資料
    global stocklist_financial
    stocklist_financial = load_stocklist_financial()
    print(f"  財報資料：{len(stocklist_financial)} 檔")

    # 4. 掃描
    alerts = []
    checked = 0

    for code, entries in twse_all.items():
        checked += 1
        m = compute_6d_metrics(twse_all, code)
        if m is None:
            continue

        close = m["close"]
        vol   = m["vol"]
        if close <= 0:
            continue

        reasons = []
        detail  = {}

        # ① 6日內任意2日價差過大
        threshold_gap = get_price_gap_threshold(close)
        if m["max_gap"] >= threshold_gap:
            reasons.append(f"⑥日價差過大({m['max_gap']:.0f}元)")
            detail["max_gap"] = round(m["max_gap"], 2)

        # ⑥ 累積漲幅過大
        if m["gain_6d"] >= GAIN_6D_THRESHOLD:
            reasons.append(f"⑥日漲幅過大({m['gain_6d']:.1f}%)")
            detail["gain_6d"] = round(m["gain_6d"], 2)

        # ③ 當日為近六日最低（TWSE 注意股核心條件之一）
        if m["is_6d_low"] and m["gain_6d"] < -5:
            reasons.append("⑥日最低(跌)")
            detail["is_6d_low"] = True

        # ② 週轉率估算（成交量/股本，假設1億股）
        if vol > 5_000_000:
            est_tr = (vol / 100_000_000) * 100
            if est_tr >= TURNOVER_THRESHOLD:
                reasons.append(f"週轉率偏高({est_tr:.0f}%)")
                detail["est_turnover"] = round(est_tr, 2)

        # ④ 本益比（用 StockList EPS）
        fin = stocklist_financial.get(code, {})
        eps = fin.get("eps", 0)
        if eps > 0 and close > 0:
            pe = close / eps
            if pe >= PE_THRESHOLD:
                reasons.append(f"本益比過高({pe:.1f}倍)")
                detail["pe"] = round(pe, 1)

        # ⑤ 股價淨值比
        bv = fin.get("bv", 0)
        if bv > 0 and close > 0:
            pb = close / bv
            if pb >= PB_THRESHOLD:
                reasons.append(f"股價淨值比過高({pb:.2f})")
                detail["pb"] = round(pb, 2)

        if reasons:
            alerts.append({
                "code":      code,
                "name":      get_stock_name(code),
                "close":     close,
                "pct_chg":   m["pct_chg"],
                "reasons":   " / ".join(reasons),
                "high_6d":   round(m["high_6d"], 2),
                "low_6d":    round(m["low_6d"], 2),
                "max_gap":   round(m["max_gap"], 2),
                "gain_6d":   round(m["gain_6d"], 2),
                "pe":        detail.get("pe"),
                "pb":        detail.get("pb"),
                "detail":    detail,
            })

    print(f"  掃描完成：{checked} 檔 | 警示：{len(alerts)} 檔")
    return sorted(alerts, key=lambda x: (-len(x["reasons"]), -x["close"]))

# ── 股票代號 → 名稱對照（從 TWSE CSV 建立，避免依賴 StockList）──
_name_cache = None
def _build_name_cache():
    """從最新 TWSE CSV 建立股票代號→名稱對照"""
    twse_files = sorted(Path(TWSE_DIR).glob("TWSE_MI_INDEX.202*.csv"), reverse=True)
    cache = {}
    for f in twse_files:
        with open(f, encoding="utf-8-sig") as fh:
            for l in fh:
                parts = l.strip().split('","')
                if len(parts) >= 2:
                    sid = parts[0].strip('"')
                    # 4-6碼數字 = 上市股票代號
                    if len(sid) in (4, 6) and sid.isdigit():
                        cache[sid] = parts[1]
        if len(cache) > 1000:  # 找到夠多就停
            break
    return cache

def get_stock_name(code):
    global _name_cache
    if _name_cache is None:
        _name_cache = _build_name_cache()
    return _name_cache.get(code, code)

# ── 寫出 CSV ───────────────────────────────────────────────
def save_csv(alerts, date_str):
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = ["code","name","close","pct_chg","reasons",
                  "high_6d","low_6d","max_gap","gain_6d",
                  "pe","pb"]

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for a in alerts:
            writer.writerow(a)

    print(f"  ✅ 寫出：{OUT_CSV}")
    # 同時寫一份有日期的備份
    backup = SYNC_DIR / f"watchlist_alert_{date_str}.csv"
    with open(backup, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for a in alerts:
            writer.writerow(a)
    print(f"  ✅ 備份：{backup}")

# ── 終端機摘要輸出 ─────────────────────────────────────────
def print_summary(alerts):
    if not alerts:
        print("  ✅ 無警示")
        return
    print(f"\n{'─'*60}")
    print(f"  {'代號':<8} {'名稱':<10} {'收盤':>8} {'警示原因':<30}")
    print(f"{'─'*60}")
    for a in alerts[:30]:
        reasons = a["reasons"]
        if len(reasons) > 28:
            reasons = reasons[:25] + "..."
        print(f"  {a['code']:<8} {a['name']:<10} {a['close']:>8.2f} {reasons:<30}")
    if len(alerts) > 30:
        print(f"  …還有 {len(alerts)-30} 檔")

# ── 入口 ────────────────────────────────────────────────────
if __name__ == "__main__":
    today = datetime.now().strftime("%Y%m%d")
    alerts = scan()
    save_csv(alerts, today)
    print_summary(alerts)
    print(f"\n共 {len(alerts)} 檔警示")
