#!/usr/bin/env python3
"""
run_backtest_full_universe.py — 全商品技術指標回測

使用場景：
  - 對上市+上櫃全部股票執行技術指標回測
  - 支援 8 種 MA 參數組合（MA(5,20), MA(5,60), MA(10,20), MA(10,60),
    MA(12,26), MA(19,39), MA(20,60), MA(6,13)）

輸入/輸出路徑（使用 config 常數）：
  輸入：
    history/*.json              → HISTORY_DIR（個股日線，若不足則即時下載）
    StockList.csv              → STOCK_LIST_CSV（全市場股票列表）
  輸出：
    backtest_results.csv       → BACKTEST_DIR（回測結果，append 模式）
    backtest_pending.json      → BACKTEST_DIR（代補清單，今日超限時保留）

依賴說明：
  - 技術指標計算：直接內嵌（MA/EMA/RSI/MACD/BB/KD）
  - 歷史日線下載：Yahoo Finance（fetch_yahoo_history）
  - 速率控制：每小時最多 1800 檔，超限寫入 pending.json 隔日再跑

限制/注意事項：
  - Yahoo Finance 每小時限 2000 張票券，超限會 429 Error
  - 需要至少有 65 日歷史才能跑 MA(20,60) 回測
  - ETF（代碼 00xxx / 009xxx）自動排除
  - 結果以 append 模式寫入，支援中斷後續跑
"""

from __future__ import annotations
import sys, os, json, csv, subprocess, time, random
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import STOCK_LIST_CSV, BACKTEST_DIR, HISTORY_DIR, STOCK_DIR

HIST_DIR   = HISTORY_DIR
OUTPUT_CSV = BACKTEST_DIR / "backtest_results.csv"
PENDING_FILE = BACKTEST_DIR / "backtest_pending.json"
os.makedirs(HIST_DIR, exist_ok=True)

# ── MA 參數組合（帥哥感興趣的 8 種）─────────────────────────
MA_COMBINATIONS = [
    {"fast": 5,  "slow": 20},
    {"fast": 5,  "slow": 60},
    {"fast": 10, "slow": 20},
    {"fast": 10, "slow": 60},
    {"fast": 12, "slow": 26},
    {"fast": 19, "slow": 39},
    {"fast": 20, "slow": 60},
    {"fast": 6,  "slow": 13},
]

# Yahoo Finance 速率限制（每小時 2000，建議留 10% buffer）
YHF_RATE_LIMIT   = 1800   # 每小時最多請求數
YHF_RATE_WINDOW  = 3600   # 秒
BATCH_REPORT_EVERY = 100  # 每 100 檔報告進度

# ── 技術指標計算（內嵌，不依賴外部）──────────────────────────

def calc_ma(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    out = []
    for i in range(len(closes)):
        if i < period - 1:
            out.append(None)
        else:
            out.append(sum(closes[i-period+1:i+1]) / period)
    return out

def calc_ema(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    k = 2 / (period + 1)
    ema = [None] * (period - 1)
    ema.append(sum(closes[:period]) / period)
    for i in range(period, len(closes)):
        ema.append(closes[i] * k + ema[-1] * (1 - k))
    return ema

def calc_rsi(prices, period=14):
    if len(prices) < period + 1:
        return [None] * len(prices)
    rsi = [None] * period
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    avg_gain = sum(d for d in deltas[:period] if d > 0) / period
    avg_loss = sum(-d for d in deltas[:period] if d < 0) / period
    for i in range(period, len(deltas) + 1):
        if i == period:
            rs = avg_gain / avg_loss if avg_loss != 0 else 0
            rsi.append(100 - (100 / (1 + rs)))
        else:
            gain = deltas[i-1] if deltas[i-1] > 0 else 0
            loss = -deltas[i-1] if deltas[i-1] < 0 else 0
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
            rs = avg_gain / avg_loss if avg_loss != 0 else 0
            rsi.append(100 - (100 / (1 + rs)))
    return rsi

def calc_kd(highs, lows, closes, k_period=9, d_period=3):
    n = len(closes)
    k_vals = [None] * n
    d_vals = [None] * n
    for i in range(k_period - 1, n):
        wh = max(highs[i-k_period+1:i+1])
        wl = min(lows[i-k_period+1:i+1])
        k_vals[i] = 50 if wh == wl else 100 * (closes[i] - wl) / (wh - wl)
    for i in range(k_period + d_period - 2, n):
        window = k_vals[i-d_period+1:i+1]
        if None in window:
            d_vals[i] = None
        else:
            d_vals[i] = sum(window) / d_period
    return k_vals, d_vals

def calc_macd(prices, fast=12, slow=26, signal=9):
    ema_f = calc_ema(prices, fast)
    ema_s = calc_ema(prices, slow)
    macd = [None if (ema_f[i] is None or ema_s[i] is None) else ema_f[i] - ema_s[i] for i in range(len(prices))]
    sig  = calc_ema([m if m is not None else 0 for m in macd], signal)
    for i in range(len(sig)):
        if sig[i] is not None and macd[i] is not None and i >= signal:
            pass  # 兩者已有值
    hist = [None if (macd[i] is None or sig[i] is None) else macd[i] - sig[i] for i in range(len(prices))]
    return macd, sig, hist

# ── Yahoo Finance 下載 ────────────────────────────────────

def fetch_yahoo_history(symbol: str, days: int = 500):
    """從 Yahoo Finance 拉歷史日線（最多 500 交易日）"""
    end_ts   = int(time.time())
    start_ts = end_ts - days * 86400
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?period1={start_ts}&period2={end_ts}&interval=1d")
    try:
        raw = subprocess.run(
            ["curl", "-s", "-H", "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
             url],
            capture_output=True, text=True, timeout=20
        ).stdout
        data = json.loads(raw)
        result = data.get("chart", {}).get("result")
        if not result or result[0] is None:
            return None
        r = result[0]
        ts    = r["timestamp"]
        quote = r["indicators"]["quote"][0]
        adj   = r["indicators"]["adjclose"][0]["adjclose"] if "adjclose" in r["indicators"] else quote["close"]
        recs  = []
        for i in range(len(ts)):
            c = quote["close"][i]
            if c is not None:
                recs.append({
                    "date":     date.fromtimestamp(ts[i]).isoformat(),
                    "open":     quote["open"][i] or 0,
                    "high":     quote["high"][i] or 0,
                    "low":      quote["low"][i] or 0,
                    "close":    c,
                    "adjclose": adj[i] if adj[i] is not None else c,
                    "volume":   quote["volume"][i] or 0,
                })
        return recs if recs else None
    except Exception:
        return None

# ── 歷史日線讀取（優先讀快取，不足則補下載）───────────────

def get_history(code: str) -> list[dict] | None:
    """取得個股歷史日線，優先讀 HISTORY_DIR，沒資料或不足 65 日則補下載"""
    hist_file = HIST_DIR / f"{code}.json"
    records   = None

    if hist_file.exists():
        try:
            records = json.loads(hist_file.read_text(encoding="utf-8"))
        except Exception:
            records = None

    # 不足 65 日就補下載（MA(20,60) 需要約 65 日緩衝）
    min_required = 65
    if not records or len(records) < min_required:
        fresh = fetch_yahoo_history(code)
        if fresh:
            records = fresh
            try:
                hist_file.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        else:
            return None if not records else records

    records.sort(key=lambda x: x["date"])
    return records

# ── 黃金交叉信號 ────────────────────────────────────────

def ma_cross_signals(closes: list, fast: int, slow: int):
    """
    計算 MA 黃金交叉/死亡交叉序列。
    回傳信號列表：1=黃金交叉買入，-1=死亡交叉賣出，0=無信號
    """
    mv_fast = calc_ma(closes, fast)
    mv_slow = calc_ma(closes, slow)
    n = len(closes)
    signals = [0] * n
    prev_fast_above = False
    for i in range(slow - 1, n):
        if mv_fast[i] is None or mv_slow[i] is None:
            continue
        fast_above = mv_fast[i] > mv_slow[i]
        if fast_above and not prev_fast_above:
            signals[i] = 1   # 黃金交叉 → 買入
        elif not fast_above and prev_fast_above:
            signals[i] = -1  # 死亡交叉 → 賣出
        prev_fast_above = fast_above
    return signals

# ── 回測引擎（MA_CROSS 專用）────────────────────────────

def backtest_ma_cross(records: list, fast: int, slow: int,
                       stop_loss_pct: float = 10.0,
                       take_profit_pct: float = 20.0):
    """
    MA 黃金交叉策略回測。
    買入訊號後持有至死亡交叉或停損/停利。
    """
    if len(records) < slow + 5:
        return None

    closes  = [r["close"] for r in records]
    signals = ma_cross_signals(closes, fast, slow)

    trades = []
    position = None  # (buy_idx, buy_price)

    for i, sig in enumerate(signals):
        if sig == 1 and position is None:
            if closes[i] and closes[i] > 0:
                position = (i, closes[i])
        elif sig == -1 and position is not None:
            buy_idx, buy_price = position
            if buy_price <= 0:
                position = None
                continue
            sell_price = closes[i]
            ret_pct = (sell_price - buy_price) / buy_price * 100
            holding_days = i - buy_idx
            trades.append({
                "buy_date":   records[buy_idx]["date"],
                "sell_date":  records[i]["date"],
                "buy_price":  round(buy_price, 2),
                "sell_price": round(sell_price, 2),
                "return_pct": round(ret_pct, 2),
                "holding_days": holding_days,
            })
            position = None

    # 若結算時仍在倉，以最後收盤價結算
    if position is not None:
        buy_idx, buy_price = position
        if buy_price > 0:
            last_close = closes[-1]
            ret_pct = (last_close - buy_price) / buy_price * 100
            holding_days = len(records) - 1 - buy_idx
            trades.append({
                "buy_date":   records[buy_idx]["date"],
                "sell_date":  records[-1]["date"],
                "buy_price":  round(buy_price, 2),
                "sell_price": round(last_close, 2),
                "return_pct": round(ret_pct, 2),
                "holding_days": holding_days,
                "status":     "open",
            })
        position = None

    if not trades:
        return None

    total_return = sum(t["return_pct"] for t in trades)
    win_trades   = [t for t in trades if t["return_pct"] > 0]
    num_trades   = len(trades)
    win_rate     = len(win_trades) / num_trades * 100 if num_trades > 0 else 0
    avg_return   = total_return / num_trades if num_trades > 0 else 0
    avg_holding  = sum(t["holding_days"] for t in trades) / num_trades if num_trades > 0 else 0

    return {
        "total_return":   round(total_return, 2),
        "win_rate":       round(win_rate, 1),
        "avg_return":     round(avg_return, 2),
        "avg_holding":    round(avg_holding, 1),
        "num_trades":     num_trades,
        "trades":         trades,
    }

# ── ETF 排除 ────────────────────────────────────────────

def is_etf(code: str, name: str = "") -> bool:
    if code.startswith(("009", "008", "007", "00")):
        return True
    for kw in ("ETF", "ETN", "DR", "權證", "牛熊", "TRUST"):
        if kw in name:
            return True
    return False

# ── 速率控制───────────────────────────────

class RateLimiter:
    """滑動視窗速率限制器"""
    def __init__(self, max_per_window: int, window_secs: int):
        self.max_per_window = max_per_window
        self.window_secs    = window_secs
        self.requests: list[float] = []

    def can_request(self) -> bool:
        now = time.time()
        self.requests = [t for t in self.requests if now - t < self.window_secs]
        return len(self.requests) < self.max_per_window

    def record(self):
        self.requests.append(time.time())

    def wait_if_needed(self):
        while not self.can_request():
            # 等到 oldest request 過期
            if self.requests:
                sleep_sec = self.window_secs - (time.time() - self.requests[0]) + 0.5
                if sleep_sec > 0:
                    time.sleep(min(sleep_sec, 60))
            else:
                time.sleep(5)

# ── 全商品回測主流程 ────────────────────────────────────

def load_universe_codes() -> list[dict]:
    """從 StockList.csv 讀取全部股票代碼與名稱"""
    from stock_picker import load_universe
    return load_universe()

def append_result(code: str, name: str, industry: str,
                  indicator: str, params: dict, result: dict):
    """將單次回測結果 append 到 CSV"""
    row = {
        "股票代碼":     code,
        "股票名稱":     name,
        "產業別":      industry,
        "指標":        indicator,
        "參數":        str(params),
        "總報酬%":     result.get("total_return", 0),
        "勝率%":       result.get("win_rate", 0),
        "平均報酬%":   result.get("avg_return", 0),
        "平均持有天數": result.get("avg_holding", 0),
        "交易次數":    result.get("num_trades", 0),
    }
    file_exists = OUTPUT_CSV.exists()
    with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=row.keys())
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

def run_full_backtest(max_stocks: int | None = None,
                      resume: bool = True) -> dict:
    """
    對全市場股票跑 MA 黃金交叉回測。
    - resume=True：從已跑的股票跳過（讀取現有 OUTPUT_CSV）
    - max_stocks：限速期間最多跑 N 檔
    回傳統計摘要
    """
    limiter = RateLimiter(YHF_RATE_LIMIT, YHF_RATE_WINDOW)

    # 已跑的股票（resume 模式）
    done_codes = set()
    if resume and OUTPUT_CSV.exists():
        with open(OUTPUT_CSV, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                done_codes.add(row["股票代碼"].strip())
        print(f"📋 已完成：{len(done_codes)} 檔，將跳過")

    # 待補清單（今日超限的）
    pending_today = set()
    if PENDING_FILE.exists():
        try:
            pending_today = set(json.loads(PENDING_FILE.read_text(encoding="utf-8")))
        except Exception:
            pending_today = set()
        print(f"📋 代補清單（昨日殘留）：{len(pending_today)} 檔")

    universe = load_universe_codes()
    all_targets = pending_today | {u["code"] for u in universe}
    if max_stocks:
        all_targets = list(all_targets)[:max_stocks]
    else:
        all_targets = list(all_targets)

    total   = len(all_targets)
    done    = 0
    errors  = 0
    appended = 0
    rate_limited = 0

    print(f"\n{'='*60}")
    print(f"全商品回測啟動：{total} 檔目標 | YHF速率限制 {YHF_RATE_LIMIT}/h")
    print(f"{'='*60}\n")

    for i, code in enumerate(all_targets, 1):
        if code in done_codes:
            continue

        # 速率控制
        limiter.wait_if_needed()

        # 找股票名稱
        name = next((u.get("name", "") for u in universe if u.get("code") == code), "")
        industry = next((u.get("industry", "") for u in universe if u.get("code") == code), "")

        if is_etf(code, name):
            done += 1
            continue

        # 取得歷史
        records = get_history(code)
        if not records or len(records) < 65:
            # 補不到，跳過（寫入 pending）
            pending_today.add(code)
            done += 1
            if i % BATCH_REPORT_EVERY == 0:
                print(f"[{i}/{total}]  {code} {name} → 歷史不足，跳過")
            continue

        # 跑 8 種 MA 組合
        bt_count = 0
        for params in MA_COMBINATIONS:
            fast, slow = params["fast"], params["slow"]
            bt = backtest_ma_cross(records, fast, slow)
            if bt and bt["num_trades"] > 0:
                append_result(code, name, industry, "MA_CROSS", params, bt)
                bt_count += 1
                appended += 1

        done += 1
        limiter.record()

        if i % BATCH_REPORT_EVERY == 0:
            print(f"[{i}/{total}]  {code} {name} | {len(records)}筆 | {bt_count}策略 | 累計產出 {appended} 列")

    # 寫入代補清單（若有超限）
    if pending_today:
        PENDING_FILE.write_text(
            json.dumps(sorted(pending_today), ensure_ascii=False),
            encoding="utf-8"
        )
        print(f"\n⚠️  代補清單已寫入（{len(pending_today)} 檔）：{PENDING_FILE}")

    summary = {
        "total":    total,
        "done":     done,
        "appended": appended,
        "errors":   errors,
        "pending":  len(pending_today),
    }
    print(f"\n{'='*60}")
    print(f"✅ 回測完成！產出 {appended} 列 | 跳過 {done - appended - errors} 檔 | 代補 {len(pending_today)} 檔")
    print(f"{'='*60}")
    return summary

# ── CLI ────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="全商品 MA 黃金交叉回測")
    parser.add_argument("--max", type=int, default=None, help="最多跑 N 檔（速率控制時使用）")
    parser.add_argument("--no-resume", action="store_true", help="不使用 resume，全部重新跑")
    args = parser.parse_args()

    run_full_backtest(max_stocks=args.max, resume=not args.no_resume)
