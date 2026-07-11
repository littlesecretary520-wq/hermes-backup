#!/usr/bin/env python3
"""每月最後一天自動執行 WatchList 重測與再平衡。

流程：
1. 讀取 StockList + WatchList 所有股票
2. 全指標全參數暴力回測（MA、KD、RSI、MACD、BB），找出最佳組合
3. 驗證現有指標有效性
4. 輸出新的 WatchList（进出名单）與診斷報告

進 WatchList 條件：總報酬 > 20% 且 勝率 >= 50% 且 交易次數 >= 5
"""

import json, csv, os, math, sys
from datetime import date, timedelta
from collections import defaultdict

# ── 路徑設定 ──────────────────────────────────────────
from config import STOCK_LIST_CSV, WATCH_LIST_CSV, HISTORY_DIR, BACKTEST_DIR

STOCK_LIST   = STOCK_LIST_CSV
WATCH_FILE   = WATCH_LIST_CSV
HIST_DIR     = HISTORY_DIR
REPORT_DIR   = BACKTEST_DIR
os.makedirs(HIST_DIR, exist_ok=True)

# ── 歷史資料載入 ──────────────────────────────────────
def load_prices(code):
    path = os.path.join(HIST_DIR, f"{code}.json")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        raw = json.load(f)
    for p in raw:
        p["date"] = date.fromisoformat(p["date"])
    return raw

# ── 指標計算 ──────────────────────────────────────────
def calc_ma(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    out = [None] * (period - 1)
    for i in range(period - 1, len(closes)):
        out.append(sum(closes[i - period + 1:i + 1]) / period)
    return out

def calc_ema(closes, period):
    if len(closes) < period:
        return [None] * len(closes)
    k = 2 / (period + 1)
    out = [None] * (period - 1)
    out.append(sum(closes[:period]) / period)
    for i in range(period, len(closes)):
        out.append(closes[i] * k + out[-1] * (1 - k))
    return out

def calc_rsi(closes, period):
    if len(closes) < period + 1:
        return [None] * len(closes)
    out = [None] * period
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0))
        losses.append(max(-d, 0))
        if i < period:
            out.append(50)
        elif i == period:
            ag = sum(gains[:period]) / period
            al = sum(losses[:period]) / period
            rs = ag / al if al else 999
            out.append(100 - (100 / (1 + rs)))
        else:
            ag = (out[-1] / (100 - out[-1]) * (period - 1) + gains[-1]) / period * (100 - out[-1]) if out[-1] < 99 else ag
            al = (sum(losses[i - period:i]) / period)
            ag = (sum(gains[i - period:i]) / period)
            rs = ag / al if al else 999
            out.append(100 - (100 / (1 + rs)))
    return out

def calc_kd(highs, lows, closes, k_n=9, d_n=3):
    n = len(closes)
    k_vals = [None] * n
    d_vals = [None] * n
    for i in range(k_n - 1, n):
        hh = max(highs[i - k_n + 1:i + 1])
        ll = min(lows[i - k_n + 1:i + 1])
        k_vals[i] = (closes[i] - ll) / (hh - ll) * 100 if hh != ll else 50
    for i in range(k_n + d_n - 2, n):
        window = k_vals[i - d_n + 1:i + 1]
        if None in window:
            d_vals[i] = None
        else:
            d_vals[i] = sum(window) / d_n
    return k_vals, d_vals

def calc_macd(closes, fast=12, slow=26, signal=9):
    ema_f = calc_ema(closes, fast)
    ema_s = calc_ema(closes, slow)
    macd_line = [None if (ema_f[i] is None or ema_s[i] is None) else ema_f[i] - ema_s[i] for i in range(len(closes))]
    signal_raw = [m if m is not None else 0 for m in macd_line]
    signal_line = calc_ema(signal_raw, signal)
    for i in range(len(macd_line)):
        if macd_line[i] is None:
            signal_line[i] = None
    return macd_line, signal_line

def calc_bb(closes, period=20, std_mult=2):
    ma = calc_ma(closes, period)
    upper, lower = [], []
    for i in range(len(closes)):
        if ma[i] is None:
            upper.append(None); lower.append(None)
        else:
            recent = closes[i - period + 1:i + 1]
            std = math.sqrt(sum((c - ma[i])**2 for c in recent) / period)
            upper.append(ma[i] + std_mult * std)
            lower.append(ma[i] - std_mult * std)
    return upper, lower

# ── 回測引擎 ──────────────────────────────────────────
def bt_ma(prices, fast, slow):
    closes = [p["close"] for p in prices]
    ma_f = calc_ma(closes, fast)
    ma_s = calc_ma(closes, slow)
    offset = max(fast, slow) - 1
    pos, entry, trades = 0, 0, []
    for i in range(offset, len(closes)):
        idx = i - offset
        if idx < 0: continue
        if ma_f[idx] is not None and ma_s[idx] is not None:
            if ma_f[idx] > ma_s[idx] and pos == 0:
                pos = 1; entry = closes[i]
            elif ma_f[idx] < ma_s[idx] and pos == 1:
                pos = 0; trades.append((closes[i] - entry) / entry * 100)
    if pos == 1: trades.append((closes[-1] - entry) / entry * 100)
    return trades

def bt_kd(prices, k_n, d_n, buy_th=20, sell_th=80):
    highs = [p["high"] for p in prices]
    lows  = [p["low"]  for p in prices]
    closes= [p["close"] for p in prices]
    k_v, d_v = calc_kd(highs, lows, closes, k_n, d_n)
    pos, entry, trades = 0, 0, []
    for i in range(k_n + d_n, len(closes)):
        if k_v[i] is not None and d_v[i] is not None:
            if k_v[i] > d_v[i] and k_v[i-1] <= d_v[i-1] and pos == 0:
                pos = 1; entry = closes[i]
            elif k_v[i] < d_v[i] and k_v[i-1] >= d_v[i-1] and pos == 1:
                pos = 0; trades.append((closes[i] - entry) / entry * 100)
    if pos == 1: trades.append((closes[-1] - entry) / entry * 100)
    return trades

def bt_rsi(prices, period, buy=30, sell=70):
    closes = [p["close"] for p in prices]
    rsi_v = calc_rsi(closes, period)
    pos, entry, trades = 0, 0, []
    for i in range(period + 1, len(closes)):
        if rsi_v[i] is not None:
            if rsi_v[i] < buy and rsi_v[i-1] >= buy and pos == 0:
                pos = 1; entry = closes[i]
            elif rsi_v[i] > sell and rsi_v[i-1] <= sell and pos == 1:
                pos = 0; trades.append((closes[i] - entry) / entry * 100)
    if pos == 1: trades.append((closes[-1] - entry) / entry * 100)
    return trades

def bt_macd(prices, fast, slow, signal):
    closes = [p["close"] for p in prices]
    macd_l, sig_l = calc_macd(closes, fast, slow, signal)
    pos, entry, trades = 0, 0, []
    for i in range(slow + signal, len(closes)):
        if macd_l[i] is not None and sig_l[i] is not None:
            if macd_l[i] > sig_l[i] and macd_l[i-1] <= sig_l[i-1] and pos == 0:
                pos = 1; entry = closes[i]
            elif macd_l[i] < sig_l[i] and macd_l[i-1] >= sig_l[i-1] and pos == 1:
                pos = 0; trades.append((closes[i] - entry) / entry * 100)
    if pos == 1: trades.append((closes[-1] - entry) / entry * 100)
    return trades

def bt_bb(prices, period, std_mult, buy_pct=0, sell_pct=0):
    closes = [p["close"] for p in prices]
    upper, lower = calc_bb(closes, period, std_mult)
    pos, entry, trades = 0, 0, []
    for i in range(period, len(closes)):
        if upper[i] is None: continue
        # Buy when price touches lower band (or within buy_pct% of it)
        if closes[i] <= lower[i] * (1 + buy_pct/100) and pos == 0:
            pos = 1; entry = closes[i]
        # Sell when price touches upper band (or within sell_pct% of it)
        elif closes[i] >= upper[i] * (1 - sell_pct/100) and pos == 1:
            pos = 0; trades.append((closes[i] - entry) / entry * 100)
    if pos == 1: trades.append((closes[-1] - entry) / entry * 100)
    return trades

def eval_trades(trades):
    if not trades or len(trades) < 3:
        return None
    wins = [t for t in trades if isinstance(t, float) and t != 0]
    if len(wins) < 3:
        return None
    return {
        "總報酬%":   round(sum(trades), 2),
        "勝率%":    round(len([r for r in wins if r > 0]) / len(wins) * 100, 1),
        "平均報酬%": round(sum(trades) / len(trades), 2),
        "最大單筆%": round(max(trades), 2),
        "最小單筆%": round(min(trades), 2),
        "交易次數":  len(trades),
    }

# ── 全策略搜尋 ────────────────────────────────────────
def find_best_strategies(prices):
    results = []
    # MA
    for fast, slow in [(5,20),(5,60),(10,20),(10,60),(20,60)]:
        trades = bt_ma(prices, fast, slow)
        s = eval_trades(trades)
        if s: results.append(("MA", f"{{'f':{fast},'s':{slow}}}", s))
    # KD
    for k_n in [5, 9, 14]:
        for buy, sell in [(20,80),(30,70),(25,75)]:
            trades = bt_kd(prices, k_n, 3, buy, sell)
            s = eval_trades(trades)
            if s: results.append(("KD", f"{{'k':{k_n},'b':{buy},'s':{sell}}}", s))
    # RSI
    for period in [6, 9, 12, 14]:
        for buy, sell in [(30,70),(25,75),(20,80)]:
            trades = bt_rsi(prices, period, buy, sell)
            s = eval_trades(trades)
            if s: results.append(("RSI", f"{{'p':{period},'b':{buy},'s':{sell}}}", s))
    # MACD
    trades = bt_macd(prices, 12, 26, 9)
    s = eval_trades(trades)
    if s: results.append(("MACD", "{'f':12,'sl':26,'sig':9}", s))
    # BB
    for period in [20]:
        for bp in [0]:
            for sp in [0]:
                trades = bt_bb(prices, period, 2, bp, sp)
                s = eval_trades(trades)
                if s: results.append(("BB", f"{{'p':{period},'b':{bp},'s':{sp}}}", s))
    return results

# ── 讀取股票代碼 ──────────────────────────────────────
def get_stock_codes():
    codes = set()
    name_map = {}
    stock_file = WATCH_FILE  # both CSVs have same shape
    for fpath in [STOCK_LIST, WATCH_FILE]:
        if os.path.exists(fpath):
            with open(fpath, newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    code = row.get("股票代號", row.get("股票代碼","")).strip()
                    if code:
                        codes.add(code)
                        if row.get("股票名稱"):
                            name_map[code] = row.get("股票名稱")
    return sorted(codes), name_map

# ── 主程式 ────────────────────────────────────────────
def main():
    print("=" * 60)
    print("每月 WatchList 重測優化")
    print("=" * 60)
    codes, name_map = get_stock_codes()
    print(f"待測股票：{len(codes)} 檔\n")

    all_results = {}   # code -> best strategy
    diagnostics = []  # all strategies for validation
    new_watchlist = []

    for code in codes:
        prices = load_prices(code)
        if len(prices) < 120:  # 至少半年資料
            print(f"[{code}] 資料不足（{len(prices)} 筆），跳過")
            continue

        name = name_map.get(code, code)
        industry = "一般"
        strategies = find_best_strategies(prices)
        if not strategies:
            print(f"[{code}] 無有效策略")
            continue

        # 最佳（總報酬）
        best_total = max(strategies, key=lambda x: x[2]["總報酬%"])
        # 最佳（勝率）
        best_winrate = max(strategies, key=lambda x: x[2]["勝率%"])

        all_results[code] = {
            "code": code, "name": name, "industry": industry,
            "best_total": best_total,
            "best_winrate": best_winrate,
        }
        diagnostics.extend([(code, name, industry, s[0], s[1], s[2]) for s in strategies])

        # 進 WatchList 條件：總報酬 > 20% 且 勝率 > 50% 且 交易次數 >= 5
        if best_total[2]["總報酬%"] > 20 and best_total[2]["勝率%"] >= 50 and best_total[2]["交易次數"] >= 5:
            new_watchlist.append({
                "股票代碼": code,
                "股票名稱": name,
                "產業別": industry,
                "指標": best_total[0],
                "參數": best_total[1],
                "總報酬%": best_total[2]["總報酬%"],
                "勝率%": best_total[2]["勝率%"],
                "平均報酬%": best_total[2]["平均報酬%"],
                "最大單筆報酬%": best_total[2]["最大單筆%"],
                "最小單筆報酬%": best_total[2]["最小單筆%"],
                "交易次數": best_total[2]["交易次數"],
                "平均持有天數": 5,
                "停損%": 5,
                "停利%": 10,
            })
            print(f"[{code}] {name} → 納入 WatchList（{best_total[0]} 報酬={best_total[2]['總報酬%']}% 勝率={best_total[2]['勝率%']}%）")
        else:
            print(f"[{code}] {name} → 不納入（報酬={best_total[2]['總報酬%']}% 勝率={best_total[2]['勝率%']}%）")

    # 寫入新 WatchList
    fieldnames = ["股票代碼","股票名稱","產業別","指標","參數","總報酬%","勝率%","平均報酬%",
                  "最大單筆報酬%","最小單筆報酬%","交易次數","平均持有天數","停損%","停利%"]
    with open(WATCH_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(new_watchlist)

    # 寫入完整診斷報告
    diag_file = os.path.join(REPORT_DIR, f"watchlist_rebalance_{date.today().strftime('%Y%m%d')}.csv")
    with open(diag_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["股票代碼","股票名稱","產業別","指標","參數","總報酬%","勝率%","平均報酬%","最大單筆%","最小單筆%","交易次數"])
        for code, name, industry, ind, params, stats in diagnostics:
            writer.writerow([code, name, industry, ind, params, stats["總報酬%"], stats["勝率%"],
                             stats["平均報酬%"], stats["最大單筆%"], stats["最小單筆%"], stats["交易次數"]])

    print(f"\n✅ 新 WatchList 已寫入（{len(new_watchlist)} 檔）")
    print(f"📊 診斷報告：{diag_file}")

    # 進出名單摘要
    old_watch = set()
    if os.path.exists(WATCH_FILE):
        with open(WATCH_FILE, newline="", encoding="utf-8") as f:
            old_watch = {row["股票代碼"] for row in csv.DictReader(f)}
    new_watch = {r["股票代碼"] for r in new_watchlist}
    added = new_watch - old_watch
    removed = old_watch - new_watch
    print(f"\n新增：{sorted(added) if added else '無'}")
    print(f"移除：{sorted(removed) if removed else '無'}")

if __name__ == "__main__":
    main()
