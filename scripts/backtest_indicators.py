#!/usr/bin/env python3
"""
backtest_indicators.py — 台股技術指標回測系統
支援多指標、多參數、產業別分類，回測結果輸出CSV與摘要報告
"""

import json, csv, os, subprocess, time
from datetime import date, timedelta
from collections import defaultdict

# ── 基本設定 ──────────────────────────────────────────
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_LIST_CSV, BACKTEST_DIR, HISTORY_DIR, STOCK_DIR

STOCK_LIST_CSV_PATH = STOCK_LIST_CSV
HIST_DIR = HISTORY_DIR
OUTPUT_DIR = BACKTEST_DIR  # 向後相容別名
os.makedirs(HIST_DIR, exist_ok=True)
SNAPSHOT_DIR = STOCK_DIR  # TWSE_MI_INDEX.*.csv 所在

LOOKBACK_DAYS = 500   # 拉約500個交易日（約2年）

PERIODS = {
    "MA5":  5,
    "MA20": 20,
    "MA60": 60,
    "MA120": 120,
    "RSI14": 14,
    "RSI6": 6,
    "RSI9": 9,
    "MACD_FAST": 12,
    "MACD_SLOW": 26,
    "MACD_SIGNAL": 9,
    "BB_PERIOD": 20,
    "BB_STD": 2,
    "KD_K": 9,
    "KD_D": 3,
    "ATR_PERIOD": 14,
}

# ── 技術指標計算 ──────────────────────────────────────

def calc_ma(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    ma = []
    for i in range(len(closes)):
        if i < period - 1:
            ma.append(None)
        else:
            ma.append(sum(closes[i-period+1:i+1]) / period)
    return ma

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

def calc_macd(prices, fast=12, slow=26, signal=9):
    ema_fast = calc_ema(prices, fast)
    ema_slow = calc_ema(prices, slow)
    macd_line = [None if (ema_fast[i] is None or ema_slow[i] is None) else ema_fast[i] - ema_slow[i] for i in range(len(prices))]
    signal_line = calc_ema([m if m is not None else 0 for m in macd_line], signal)
    for i in range(len(macd_line)):
        if macd_line[i] is None:
            signal_line[i] = None
    hist = [None if (macd_line[i] is None or signal_line[i] is None) else macd_line[i] - signal_line[i] for i in range(len(prices))]
    return macd_line, signal_line, hist

def calc_bb(closes, period=20, std_mult=2):
    ma = calc_ma(closes, period)
    bb_upper, bb_lower = [], []
    for i in range(len(closes)):
        if ma[i] is None:
            bb_upper.append(None)
            bb_lower.append(None)
        else:
            recent = closes[i-period+1:i+1]
            variance = sum((c - ma[i])**2 for c in recent) / period
            stdev = variance ** 0.5
            bb_upper.append(ma[i] + std_mult * stdev)
            bb_lower.append(ma[i] - std_mult * stdev)
    return bb_upper, bb_lower

def calc_kd(highs, lows, closes, k_period=9, d_period=3):
    n = len(closes)
    k_vals, d_vals = [None] * n, [None] * n
    for i in range(k_period - 1, n):
        window_high = max(highs[i-k_period+1:i+1])
        window_low = min(lows[i-k_period+1:i+1])
        if window_high == window_low:
            k_vals[i] = 50
        else:
            k_vals[i] = 100 * (closes[i] - window_low) / (window_high - window_low)
    for i in range(k_period + d_period - 2, n):
        if i < k_period + d_period - 2:
            continue
        window = k_vals[i-d_period+1:i+1]
        if None in window:
            d_vals[i] = None
        else:
            d_vals[i] = sum(window) / d_period
    return k_vals, d_vals

def calc_atr(highs, lows, closes, period=14):
    if len(closes) < 2:
        return [None] * len(closes)
    tr_list = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
        tr_list.append(tr)
    atr = [None] * (period - 1)
    if len(tr_list) >= period:
        atr.append(sum(tr_list[:period]) / period)
        for i in range(period, len(tr_list)):
            atr.append((atr[-1] * (period - 1) + tr_list[i]) / period)
    return atr

# ── 拉 Yahoo Finance 歷史資料 ─────────────────────────

def load_from_twse_snapshots(code):
    """從 TWSE_MI_INDEX.*.csv 快照讀取個股歷史（日線 OHLCV）"""
    # 找出所有快照檔，日期由新到舊
    files = sorted(
        [f for f in os.listdir(SNAPSHOT_DIR) if f.startswith("TWSE_MI_INDEX.") and f.endswith(".csv")],
        reverse=True
    )
    records = []
    for fname in files:
        fpath = os.path.join(SNAPSHOT_DIR, fname)
        try:
            with open(fpath, encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                for row in reader:
                    if not row or len(row) < 9:
                        continue
                    c = row[0].strip().strip("=").strip('"')
                    if c == code:
                        # [2]=成交量 [5]=開 [6]=高 [7]=低 [8]=收
                        vol = row[2].replace(",", "").strip()
                        opn = row[5].replace(",", "").strip()
                        high = row[6].replace(",", "").strip()
                        low  = row[7].replace(",", "").strip()
                        close= row[8].replace(",", "").strip()
                        if not vol or not close:
                            continue
                        date_str = fname.replace("TWSE_MI_INDEX.", "").replace(".csv", "")
                        records.append({
                            "date": date_str,
                            "open":  float(opn)  if opn  else None,
                            "high":  float(high) if high else None,
                            "low":   float(low)  if low  else None,
                            "close": float(close),
                            "volume": int(vol) if vol.isdigit() else 0,
                        })
                        break  # 找到這天就下一個檔
        except Exception:
            continue
    # 由舊到新排序
    records.sort(key=lambda x: x["date"])
    return records

def fetch_yahoo_history(symbol, days=500):
    """從 Yahoo Finance 拉歷史日線"""
    end_ts = int(time.time())
    start_ts = end_ts - days * 86400
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?period1={start_ts}&period2={end_ts}&interval=1d")
    raw = subprocess.run(
        ["curl", "-s", "-H", "User-Agent: Mozilla/5.0", url],
        capture_output=True, text=True, timeout=20
    ).stdout
    try:
        data = json.loads(raw)
        result = data["chart"]["result"][0]
        if result is None:
            return None
        timestamps = result["timestamp"]
        quotes = result["indicators"]["quote"][0]
        highs = quotes.get("high", [])
        lows = quotes.get("low", [])
        closes = quotes.get("close", [])
        volumes = quotes.get("volume", [])
        adjcloses = result["indicators"]["adjclose"][0]["adjclose"] if "adjclose" in result["indicators"] else closes
        records = []
        for i in range(len(timestamps)):
            if closes[i] is not None:
                records.append({
                    "date": date.fromtimestamp(timestamps[i]).isoformat(),
                    "open": quotes["open"][i],
                    "high": highs[i],
                    "low": lows[i],
                    "close": closes[i],
                    "adjclose": adjcloses[i],
                    "volume": volumes[i],
                })
        return records
    except Exception as e:
        return None

# ── 回測引擎 ──────────────────────────────────────────

def backtest_strategy(records, indicator_type, params, stop_loss_pct=5, take_profit_pct=10):
    """
    單一策略回測，回傳交易記錄與績效
    indicator_type: "MA_CROSS" | "RSI" | "MACD" | "BB" | "KD"
    params: dict of indicator parameters
    """
    if len(records) < 60:
        return None

    closes = [r["close"] for r in records]
    highs = [r["high"] for r in records]
    lows = [r["low"] for r in records]

    # 計算指標
    if indicator_type == "MA_CROSS":
        fast_p = params["fast"]   # e.g. 5
        slow_p = params["slow"]   # e.g. 20
        ma_fast = calc_ma(closes, fast_p)
        ma_slow = calc_ma(closes, slow_p)
        entry_cond = lambda i: (ma_fast[i] is not None and ma_slow[i] is not None and
                                ma_fast[i-1] is not None and ma_slow[i-1] is not None and
                                ma_fast[i] > ma_slow[i] and ma_fast[i-1] <= ma_slow[i-1])
        exit_cond  = lambda i: (ma_fast[i] is not None and ma_slow[i] is not None and
                                ma_fast[i-1] is not None and ma_slow[i-1] is not None and
                                ma_fast[i] < ma_slow[i] and ma_fast[i-1] >= ma_slow[i-1])

    elif indicator_type == "RSI":
        rsi_period = params["period"]
        rsi = calc_rsi(closes, rsi_period)
        buy_threshold = params.get("buy", 30)
        sell_threshold = params.get("sell", 70)
        entry_cond = lambda i: (rsi[i] is not None and rsi[i] < buy_threshold)
        exit_cond  = lambda i: (rsi[i] is not None and rsi[i] > sell_threshold)

    elif indicator_type == "MACD":
        f, s, sig = params["fast"], params["slow"], params["signal"]
        macd_l, signal_l, hist = calc_macd(closes, f, s, sig)
        entry_cond = lambda i: (hist[i] is not None and hist[i] > 0 and hist[i-1] is not None and hist[i-1] <= 0)
        exit_cond  = lambda i: (hist[i] is not None and hist[i] < 0 and hist[i-1] is not None and hist[i-1] >= 0)

    elif indicator_type == "BB":
        period = params["period"]
        std = params["std"]
        bb_upper, bb_lower = calc_bb(closes, period, std)
        entry_cond = lambda i: (bb_lower[i] is not None and closes[i] <= bb_lower[i])
        exit_cond  = lambda i: (bb_upper[i] is not None and closes[i] >= bb_upper[i])

    elif indicator_type == "KD":
        k_p, d_p = params["k"], params["d"]
        k_vals, d_vals = calc_kd(highs, lows, closes, k_p, d_p)
        entry_cond = lambda i: (k_vals[i] is not None and d_vals[i] is not None and
                                k_vals[i] < 20 and d_vals[i] < 20)
        exit_cond  = lambda i: (k_vals[i] is not None and d_vals[i] is not None and
                                k_vals[i] > 80 and d_vals[i] > 80)

    else:
        return None

    # 模擬交易
    trades = []
    position = None  # {"entry_price", "entry_date", "entry_idx"}
    results = []

    for i in range(20, len(records)):
        price = closes[i]

        if position is None:
            if entry_cond(i):
                position = {"entry_price": price, "entry_date": records[i]["date"], "entry_idx": i}
        else:
            # 停損停利
            ret_pct = (price - position["entry_price"]) / position["entry_price"] * 100
            if ret_pct <= -stop_loss_pct or ret_pct >= take_profit_pct:
                trades.append({
                    "entry_date": position["entry_date"],
                    "entry_price": position["entry_price"],
                    "exit_date": records[i]["date"],
                    "exit_price": price,
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": "stop_loss" if ret_pct <= -stop_loss_pct else "take_profit",
                    "holding_days": i - position["entry_idx"],
                })
                position = None
            elif exit_cond(i):
                trades.append({
                    "entry_date": position["entry_date"],
                    "entry_price": position["entry_price"],
                    "exit_date": records[i]["date"],
                    "exit_price": price,
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": "signal_exit",
                    "holding_days": i - position["entry_idx"],
                })
                position = None

    if len(trades) == 0:
        return None

    total_return = sum(t["return_pct"] for t in trades)
    win_rate = sum(1 for t in trades if t["return_pct"] > 0) / len(trades) * 100
    avg_return = total_return / len(trades)
    max_return = max(t["return_pct"] for t in trades)
    min_return = min(t["return_pct"] for t in trades)
    avg_holding = sum(t["holding_days"] for t in trades) / len(trades)

    return {
        "total_return": round(total_return, 2),
        "win_rate": round(win_rate, 1),
        "avg_return": round(avg_return, 2),
        "max_return": round(max_return, 2),
        "min_return": round(min_return, 2),
        "num_trades": len(trades),
        "avg_holding_days": round(avg_holding, 1),
        "trades": trades,
    }

# ── 主要執行 ──────────────────────────────────────────

def main():
    # 讀股票清單
    stocks = []
    industry_map = {}
    with open(STOCK_LIST_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            stocks.append({"code": row["股票代號"], "name": row["股票名稱"], "industry": row["產業別"]})
            industry_map[row["股票代號"]] = row["產業別"]

    print(f"開始回測研究，共 {len(stocks)} 支股票")
    print(f"回測期間：近 {LOOKBACK_DAYS} 個交易日")
    print()

    # 策略參數組合
    STRATEGIES = [
        # MA 交叉
        {"indicator": "MA_CROSS", "params": {"fast": 5,  "slow": 20}},
        {"indicator": "MA_CROSS", "params": {"fast": 10, "slow": 20}},
        {"indicator": "MA_CROSS", "params": {"fast": 5,  "slow": 60}},
        {"indicator": "MA_CROSS", "params": {"fast": 10, "slow": 60}},
        {"indicator": "MA_CROSS", "params": {"fast": 20, "slow": 60}},
        # RSI
        {"indicator": "RSI", "params": {"period": 14, "buy": 30, "sell": 70}},
        {"indicator": "RSI", "params": {"period": 14, "buy": 25, "sell": 75}},
        {"indicator": "RSI", "params": {"period": 6,  "buy": 30, "sell": 70}},
        {"indicator": "RSI", "params": {"period": 9,  "buy": 30, "sell": 70}},
        # MACD
        {"indicator": "MACD", "params": {"fast": 12, "slow": 26, "signal": 9}},
        {"indicator": "MACD", "params": {"fast": 6,  "slow": 13, "signal": 5}},
        {"indicator": "MACD", "params": {"fast": 19, "slow": 39, "signal": 9}},
        # BB
        {"indicator": "BB", "params": {"period": 20, "std": 2}},
        {"indicator": "BB", "params": {"period": 20, "std": 2.5}},
        {"indicator": "BB", "params": {"period": 10, "std": 2}},
        # KD
        {"indicator": "KD", "params": {"k": 9, "d": 3}},
        {"indicator": "KD", "params": {"k": 5, "d": 3}},
        {"indicator": "KD", "params": {"k": 14, "d": 3}},
    ]

    STOP_LOSS = 5
    TAKE_PROFIT = 10

    # 結果收集
    all_results = []

    for stock in stocks:
        code = stock["code"]
        name = stock["name"]
        industry = stock["industry"]
        sym = f"{code}.TW" if code.isdigit() and len(code) == 4 else code

        hist_file = os.path.join(HIST_DIR, f"{code}.json")

        # 嘗試讀快取，否則拉 Yahoo
        if os.path.exists(hist_file):
            with open(hist_file, encoding="utf-8") as f:
                records = json.load(f)
            print(f"[{code}] 讀取快取 ({len(records)} 筆)")
        else:
            print(f"[{code}] 拉取 Yahoo Finance...", end=" ", flush=True)
            records = fetch_yahoo_history(sym, LOOKBACK_DAYS)
            if records:
                with open(hist_file, "w", encoding="utf-8") as f:
                    json.dump(records, f, ensure_ascii=False)
                print(f"OK ({len(records)} 筆)")
            else:
                print(f"失敗，跳過")
                continue

        # 跑每個策略
        for strat in STRATEGIES:
            result = backtest_strategy(records, strat["indicator"], strat["params"], STOP_LOSS, TAKE_PROFIT)
            if result:
                row = {
                    "股票代碼": code,
                    "股票名稱": name,
                    "產業別": industry,
                    "指標": strat["indicator"],
                    "參數": str(strat["params"]),
                    "總報酬%": result["total_return"],
                    "勝率%": result["win_rate"],
                    "平均報酬%": result["avg_return"],
                    "最大單筆報酬%": result["max_return"],
                    "最小單筆報酬%": result["min_return"],
                    "交易次數": result["num_trades"],
                    "平均持有天數": result["avg_holding_days"],
                    "停損%": STOP_LOSS,
                    "停利%": TAKE_PROFIT,
                }
                all_results.append(row)
                print(f"  ✓ {strat['indicator']} {strat['params']} → 總報酬 {result['total_return']:.1f}%  勝率 {result['win_rate']:.0f}%")

        time.sleep(0.5)

    # 寫 CSV
    csv_path = BACKTEST_RESULTS_CSV
    if all_results:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=all_results[0].keys())
            writer.writeheader()
            writer.writerows(all_results)
        print(f"\n結果已寫入：{csv_path}")

    # 產業別Top指標排名
    industry_summary(csv_path)

    # 全部Top排名
    all_top(csv_path)

    print("\n✅ 回測完成！")


def industry_summary(csv_path):
    """依產業別，統計每種指標的平均報酬"""
    rows = []
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)

    # 按產業別 + 指標分組
    groups = defaultdict(list)
    for r in rows:
        key = (r["產業別"], r["指標"])
        groups[key].append(float(r["總報酬%"]))

    summary = []
    for (industry, indicator), rets in sorted(groups.items()):
        avg = sum(rets) / len(rets)
        summary.append({
            "產業別": industry,
            "指標": indicator,
            "平均總報酬%": round(avg, 2),
            "測試檔數": len(rets),
        })

    summary.sort(key=lambda x: x["平均總報酬%"], reverse=True)
    out = os.path.join(OUTPUT_DIR, "industry_indicator_summary.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=summary[0].keys())
        writer.writeheader()
        writer.writerows(summary)

    # 印出前10
    print("\n── 產業別 × 指標 平均報酬 TOP 10 ──")
    for r in summary[:10]:
        print(f"  {r['產業別']} / {r['指標']}：平均 {r['平均總報酬%']:.1f}%（{r['測試檔數']}檔）")

    return summary


def all_top(csv_path):
    """全體股票策略排名"""
    rows = []
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)

    rows.sort(key=lambda x: float(x["總報酬%"]), reverse=True)

    out = os.path.join(OUTPUT_DIR, "all_strategies_ranked.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print("\n── 全部策略排名 TOP 20 ──")
    for r in rows[:20]:
        print(f"  {r['股票代碼']} {r['股票名稱']} | {r['指標']} {r['參數']} | "
              f"報酬 {r['總報酬%']}% | 勝率 {r['勝率%']}% | {r['交易次數']}筆")

    return rows


if __name__ == "__main__":
    main()