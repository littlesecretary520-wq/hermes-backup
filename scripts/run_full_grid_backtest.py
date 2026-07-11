#!/usr/bin/env python3
"""
run_full_grid_backtest.py — 進場×出场完整網格回測

使用場景：
  帥哥指示：進場跟出场不一定是同個指標或同個參數。
  本腳本對全體股票執行 entry×exit 網格掃描，找出最佳績效組合。

輸入/輸出路徑（使用 config 常數）：
  輸入：
    backtest/history/*.json  → 個股日線（已有 2015 檔）
    backtest/backtest_results.csv → 候選股票池
  輸出：
    backtest/backtest_grid_results.csv → 網格回測結果（每次 append）

依賴說明：
  - 指標計算：直接內嵌（MA/EMA/RSI/MACD/BB/KD）
  - 不需要網路請求，直接讀取本地 history/*.json
  - 速率：~0.001s/stock/strategy，473 檔 × 300 combos ≈ 2 分鐘

限制/注意事項：
  - 目前專注 MA_CROSS × MA_CROSS 組合（黃金交叉進場，死亡交叉出场）
  - entry MA 和 exit MA 可用不同參數
  - 停損/停利固定 10%/20%（可調整）
  - 結果寫入 backtest_grid_results.csv（與現有 backtest_results.csv 分離）
"""

from __future__ import annotations
import sys, os, json, csv, time
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent))
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR

OUTPUT_CSV = BACKTEST_DIR / "backtest_grid_results.csv"
HIST_DIR   = HISTORY_DIR

os.makedirs(HIST_DIR, exist_ok=True)

# ── 技術指標計算（內嵌）────────────────────────────────────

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
    if len(prices) < slow:
        return [None]*len(prices), [None]*len(prices), [None]*len(prices)
    ema_fast = _ema(prices, fast)
    ema_slow = _ema(prices, slow)
    macd = [None]*len(prices)
    for i in range(len(prices)):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            macd[i] = ema_fast[i] - ema_slow[i]
    signal_line = _ema(macd, signal)
    hist = [None]*len(prices)
    for i in range(len(prices)):
        if macd[i] is not None and signal_line[i] is not None:
            hist[i] = macd[i] - signal_line[i]
    return macd, signal_line, hist

def _ema(data, period):
    if len(data) < period:
        return [None]*len(data)
    k = 2/(period+1)
    out = [None]*(period-1)
    valid = [x for x in data[:period] if x is not None]
    if len(valid) < period:
        return out + [None]*(len(data)-period+1)
    out.append(sum(valid)/period)
    for i in range(period, len(data)):
        if data[i] is not None:
            out.append(data[i]*k + out[-1]*(1-k))
        else:
            out.append(None)
    return out

def calc_bb(closes, period=20, std_mult=2):
    bb_upper = [None]*len(closes)
    bb_lower = [None]*len(closes)
    for i in range(period-1, len(closes)):
        if closes[i] is None:
            continue
        slice_ = [c for c in closes[i-period+1:i+1] if c is not None]
        if len(slice_) < period:
            continue
        mean = sum(slice_)/len(slice_)
        std = (sum((x-mean)**2 for x in slice_)/len(slice_))**0.5
        bb_upper[i] = mean + std_mult*std
        bb_lower[i] = mean - std_mult*std
    return bb_upper, bb_lower

def calc_kd(highs, lows, closes, k_period=9, d_period=3):
    k_vals = [None]*len(closes)
    d_vals = [None]*len(closes)
    if len(closes) < k_period:
        return k_vals, d_vals
    rsv = [None]*len(closes)
    for i in range(k_period-1, len(closes)):
        slice_h = highs[i-k_period+1:i+1]
        slice_l = lows[i-k_period+1:i+1]
        slice_c = closes[i-k_period+1:i+1]
        if None in slice_h+slice_l+slice_c:
            continue
        H = max(slice_h); L = min(slice_l); C = closes[i]
        if H == L:
            rsv[i] = 50
        else:
            rsv[i] = (C-L)/(H-L)*100
    k_vals[k_period-1] = sum(rsv[k_period-1:k_period+2])/3 if all(rsv[k_period-1:k_period+2]) else 50
    for i in range(k_period, len(closes)):
        if rsv[i] is not None and k_vals[i-1] is not None:
            k_vals[i] = (2/3)*k_vals[i-1] + (1/3)*rsv[i]
    d_vals[k_period-1] = k_vals[k_period-1]
    for i in range(k_period, len(closes)):
        if k_vals[i] is not None and d_vals[i-1] is not None:
            d_vals[i] = (2/3)*d_vals[i-1] + (1/3)*k_vals[i]
    return k_vals, d_vals

# ── 網格組合定義 ─────────────────────────────────────────────
# 完整交叉：5 entry types × 5 exit types
# Entry types: MA_CROSS, RSI, MACD, KD, BB_LOWER
# Exit  types: MA_CROSS, RSI, MACD, KD, BB_LOWER

# MA parameters
MA_PARAMS = [
    (5, 20), (5, 60), (10, 20), (10, 60),
    (12, 26), (19, 39), (20, 60), (50, 200),
]

# RSI parameters  (entry/exit: threshold crossings)
RSI_PARAMS = [
    {"period": 14, "entry_buy": 30, "entry_sell": 70, "exit_buy": 70, "exit_sell": 30},
]

# MACD parameters (entry/exit: MACD crosses signal line)
MACD_PARAMS = [
    {"fast": 12, "slow": 26, "signal": 9},
]

# KD parameters   (entry: K crosses above D below lo_threshold; exit: K crosses below D above hi_threshold)
KD_PARAMS = [
    {"k_period": 9, "d_period": 3, "lo_threshold": 20, "hi_threshold": 80},
]

# BB parameters   (entry: price touches lower band; exit: price crosses above middle band)
BB_PARAMS = [
    {"period": 20, "std_mult": 2},
]

def _make_combo(entry_type, entry_params, exit_type, exit_params):
    return {
        "entry_type": entry_type, "entry_params": entry_params,
        "exit_type":  exit_type,  "exit_params":  exit_params,
    }

GRID_COMBINATIONS = []

# MA_CROSS × MA_CROSS
for e_ma in MA_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))

# MA_CROSS entry × (RSI | MACD | KD | BB_LOWER) exit
for e_ma in MA_PARAMS:
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "RSI",       rp,
        ))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "MACD",      mp,
        ))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "KD",        kp,
        ))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "BB_LOWER",  bp,
        ))

# RSI entry × (MA_CROSS | RSI | MACD | KD | BB_LOWER) exit
for rp in RSI_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "RSI",       rp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for xp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "RSI", xp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "MACD", mp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "KD", kp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "BB_LOWER", bp))

# MACD entry × all exits
for mp in MACD_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MACD",      mp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "RSI", rp))
    for xp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "MACD", xp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "KD", kp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "BB_LOWER", bp))

# KD entry × all exits
for kp in KD_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "KD",        kp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "RSI", rp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "MACD", mp))
    for xp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "KD", xp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "BB_LOWER", bp))

# BB_LOWER entry × all exits
for bp in BB_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "BB_LOWER",  bp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "RSI", rp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "MACD", mp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "KD", kp))
    for xp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "BB_LOWER", xp))

# ── 單檔回測（支援 entry/exit 分離）────────────────────────────

def backtest_mixed(records,
                   entry_type, entry_params,
                   exit_type,  exit_params,
                   stop_loss_pct=10.0, take_profit_pct=20.0):
    """
    支援 entry 和 exit 用不同指標/參數的回測。
    entry_type / exit_type: "MA_CROSS" | "RSI" | "MACD" | "BB" | "KD"
    """
    if len(records) < 60:
        return None

    closes  = [r["close"] for r in records]
    highs   = [r.get("high", 0) or 0 for r in records]
    lows    = [r.get("low", 0) or 0 for r in records]

    # 預先計算所有指標
    indicators = {}

    # MA indicators
    for fast, slow in MA_PARAMS:
        key_f = f"ma_{fast}_{slow}"
        key_s = f"ma_s_{slow}"
        if key_f not in indicators:
            indicators[key_f] = calc_ma(closes, fast)
        if key_s not in indicators:
            indicators[key_s] = calc_ma(closes, slow)

    # RSI
    indicators["rsi"] = calc_rsi(closes, 14)

    # MACD
    macd_l, signal_l, hist = calc_macd(closes, 12, 26, 9)
    indicators["macd_hist"] = hist

    # BB
    bb_u, bb_l = calc_bb(closes, 20, 2)
    indicators["bb_u"] = bb_u
    indicators["bb_l"] = bb_l

    # KD
    k_vals, d_vals = calc_kd(highs, lows, closes, 9, 3)
    indicators["k"] = k_vals
    indicators["d"] = d_vals

    # ── entry / exit 信號工廠 ─────────────────────────────────

    def make_entry_cond(t, p, i):
        if t == "MA_CROSS":
            f, s = p["fast"], p["slow"]
            ma_f = indicators.get(f"ma_{f}_{s}")
            ma_s = indicators.get(f"ma_s_{s}")
            if ma_f is None or ma_s is None:
                ma_f = calc_ma(closes, f)
                ma_s = calc_ma(closes, s)
            if i < 1 or ma_f[i] is None or ma_s[i] is None or ma_f[i-1] is None or ma_s[i-1] is None:
                return False
            return (ma_f[i] > ma_s[i] and ma_f[i-1] <= ma_s[i-1])
        elif t == "RSI":
            rsi = indicators["rsi"]
            if i < 14 or rsi[i] is None:
                return False
            return (rsi[i] < p.get("buy", 30))
        elif t == "MACD":
            hist = indicators["macd_hist"]
            if i < 1 or hist[i] is None:
                return False
            return (hist[i] > 0 and hist[i-1] <= 0)
        elif t == "BB":
            bb_l = indicators["bb_l"]
            if bb_l[i] is None:
                return False
            return (closes[i] <= bb_l[i])
        elif t == "KD":
            k = indicators["k"]; d = indicators["d"]
            if k[i] is None or d[i] is None:
                return False
            return (k[i] < 20 and d[i] < 20)
        return False

    def make_exit_cond(t, p, i):
        if t == "MA_CROSS":
            f, s = p["fast"], p["slow"]
            ma_f = indicators.get(f"ma_{f}_{s}")
            ma_s = indicators.get(f"ma_s_{s}")
            if ma_f is None or ma_s is None:
                ma_f = calc_ma(closes, f)
                ma_s = calc_ma(closes, s)
            if i < 1 or ma_f[i] is None or ma_s[i] is None or ma_f[i-1] is None or ma_s[i-1] is None:
                return False
            return (ma_f[i] < ma_s[i] and ma_f[i-1] >= ma_s[i-1])
        elif t == "RSI":
            rsi = indicators["rsi"]
            if i < 14 or rsi[i] is None:
                return False
            return (rsi[i] > p.get("sell", 70))
        elif t == "MACD":
            hist = indicators["macd_hist"]
            if i < 1 or hist[i] is None:
                return False
            return (hist[i] < 0 and hist[i-1] >= 0)
        elif t == "BB":
            bb_u = indicators["bb_u"]
            if bb_u[i] is None:
                return False
            return (closes[i] >= bb_u[i])
        elif t == "KD":
            k = indicators["k"]; d = indicators["d"]
            if k[i] is None or d[i] is None:
                return False
            return (k[i] > 80 and d[i] > 80)
        return False

    entry_cond = lambda i: make_entry_cond(entry_type, entry_params, i)
    exit_cond  = lambda i: make_exit_cond(exit_type, exit_params, i)

    # ── 模擬交易 ─────────────────────────────────────────────

    trades = []
    position = None  # (buy_idx, buy_price)

    for i in range(20, len(records)):
        price = closes[i]
        if price is None or price <= 0:
            continue

        if position is None:
            if entry_cond(i):
                position = (i, price)
        else:
            buy_idx, buy_price = position
            if buy_price <= 0:
                position = None
                continue
            ret_pct = (price - buy_price) / buy_price * 100

            # 停損/停利優先
            if ret_pct <= -stop_loss_pct:
                trades.append({
                    "entry_date": records[buy_idx]["date"],
                    "exit_date":  records[i]["date"],
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": "stop_loss",
                    "holding_days": i - buy_idx,
                })
                position = None
            elif ret_pct >= take_profit_pct:
                trades.append({
                    "entry_date": records[buy_idx]["date"],
                    "exit_date":  records[i]["date"],
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": "take_profit",
                    "holding_days": i - buy_idx,
                })
                position = None
            elif exit_cond(i):
                trades.append({
                    "entry_date": records[buy_idx]["date"],
                    "exit_date":  records[i]["date"],
                    "return_pct": round(ret_pct, 2),
                    "exit_reason": "signal_exit",
                    "holding_days": i - buy_idx,
                })
                position = None

    # 結算
    if trades:
        rets = [t["return_pct"] for t in trades]
        return {
            "num_trades":    len(trades),
            "total_return":  sum(rets),
            "win_rate":      sum(1 for r in rets if r > 0) / len(rets) * 100,
            "avg_return":    sum(rets) / len(trades),
            "max_return":    max(rets),
            "min_return":    min(rets),
            "avg_holding":   sum(t["holding_days"] for t in trades) / len(trades),
            "trades":        trades,
        }
    return None

# ── 主程式 ─────────────────────────────────────────────────────

def main():
    import os
    os.makedirs(HIST_DIR, exist_ok=True)

    # 讀取候選股票池（取已有 history 的股票）
    hist_files = sorted(HIST_DIR.glob("*.json"))
    stocks = []
    for f in hist_files:
        code = f.stem
        if len(code) != 4:
            continue  # 跳過權證
        data = json.loads(f.read_text(encoding="utf-8"))
        if not data or len(data) < 60:
            continue
        name = data[0].get("name", code)
        stocks.append((code, name, data))

    print(f"股票池：{len(stocks)} 檔")
    print(f"網格組合：{len(GRID_COMBINATIONS)} 種")
    print(f"總回測：{len(stocks)} × {len(GRID_COMBINATIONS)} = {len(stocks)*len(GRID_COMBINATIONS)} 次")
    print()

    total_runs = len(stocks) * len(GRID_COMBINATIONS)
    done = 0
    t0 = time.time()

    for code, name, records in stocks:
        row_results = {}  # combo_key → result

        for combo in GRID_COMBINATIONS:
            result = backtest_mixed(
                records,
                combo["entry_type"], combo["entry_params"],
                combo["exit_type"],  combo["exit_params"],
                stop_loss_pct=10.0, take_profit_pct=20.0,
            )

            if result and result["num_trades"] > 0:
                # 寫入 CSV
                row = {
                    "股票代碼":   code,
                    "股票名稱":   name,
                    "進場指標":   combo["entry_type"],
                    "進場參數":   json.dumps(combo["entry_params"]),
                    "出场指標":   combo["exit_type"],
                    "出场參數":   json.dumps(combo["exit_params"]),
                    "總報酬%":    round(result["total_return"], 2),
                    "勝率%":      round(result["win_rate"], 1),
                    "平均報酬%":  round(result["avg_return"], 2),
                    "最大單筆%": round(result["max_return"], 2),
                    "最小單筆%": round(result["min_return"], 2),
                    "交易次數":   result["num_trades"],
                    "平均持有天數": round(result["avg_holding"], 1),
                    "停損%":      10.0,
                    "停利%":      20.0,
                    "評分":       round(result["total_return"] * result["win_rate"] / 100, 2),
                }

                file_exists = OUTPUT_CSV.exists()
                with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=row.keys())
                    if not file_exists:
                        w.writeheader()
                    w.writerow(row)

            done += 1

        elapsed = time.time() - t0
        pct = done / total_runs * 100
        eta = elapsed / done * (total_runs - done) if done > 0 else 0
        print(f"\r[{done:5d}/{total_runs} ({pct:.1f}%) ETA:{eta:.0f}s] {code} {name}", end="", flush=True)

    elapsed = time.time() - t0
    print(f"\n\n✅ 完成！{elapsed:.1f}s，平均 {elapsed/total_runs*1000:.2f}ms/次回測")
    print(f"結果寫入：{OUTPUT_CSV}")

if __name__ == "__main__":
    main()
