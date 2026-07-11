#!/usr/bin/env python3
"""
Add market regime (bull/bear/ranging) to backtest trades.
Replaces backtest_mixed() with regime-aware version, updates main() to
write per-regime stats, and adds industry_category to output CSV.
"""
import sys, os, json, csv, time
from pathlib import Path
from datetime import datetime, date

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR

OUTPUT_CSV = BACKTEST_DIR / "backtest_grid_results.csv"
HIST_DIR   = HISTORY_DIR
TWII_PATH  = HISTORY_DIR / "^TWII.json"

os.makedirs(HIST_DIR, exist_ok=True)

# ── Re-import the expanded grid ──────────────────────────────
sys.path.insert(0, r'C:\Users\Claw\AppData\Local\hermes\scripts')
import run_full_grid_backtest as rg
# Force re-eval of GRID_COMBINATIONS
from importlib import reload
reload(rg)
GRID_COMBINATIONS = rg.GRID_COMBINATIONS

# ── Regime classification (same logic as screen_stocks.py) ───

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

def calc_adx(highs, lows, closes, period=14):
    n = len(closes)
    trs  = [None] * n
    dmp  = [None] * n
    dmn  = [None] * n
    for i in range(1, n):
        h, l, c, pc = highs[i], lows[i], closes[i], closes[i-1]
        trs[i]  = max(h-l, abs(h-pc), abs(l-pc))
        dmp[i]  = max(h-pc, 0) if not (h-pc < 0 and abs(h-pc) < 0) else 0
        dmn[i]  = max(pc-l, 0)
    alpha = 2 / (period + 1)
    adx_out = [None] * n
    seed = 50.0
    adx_out[period * 2 - 1] = seed
    dx = [None] * n
    for i in range(period, n):
        if trs[i] and trs[i] != 0:
            dx[i] = (abs(dmp[i] / trs[i] - dmn[i] / trs[i])) * 100
        else:
            dx[i] = 0
    adx_out[period * 2 - 1] = sum(dx[i] for i in range(period, period*2) if dx[i] is not None) / period
    for i in range(period * 2, n):
        if dx[i] is not None:
            adx_out[i] = alpha * dx[i] + (1 - alpha) * adx_out[i-1]
    return adx_out

def classify_regime_at(closes, highs, lows, idx):
    """Return 'bull' | 'bear' | 'ranging' | 'unknown' at index idx."""
    if idx < 60 or len(closes) < idx + 1:
        return "unknown"
    # MA200
    ma200 = calc_ma(closes, 200)
    if ma200[idx] is None:
        return "unknown"
    above_ma200 = closes[idx] > ma200[idx]
    # ADX
    adx_vals = calc_adx(highs, lows, closes, 14)
    a = adx_vals[idx]
    if a is None:
        return "unknown"
    if a > 25 and above_ma200:
        return "bull"
    elif a > 25 and not above_ma200:
        return "bear"
    elif a <= 25:
        return "ranging"
    return "unknown"

# ── Load TWII and pre-compute regime for every date ───────────

def load_twii_regimes():
    """Returns dict: date_str → 'bull'|'bear'|'ranging'|'unknown'"""
    if not TWII_PATH.exists():
        print(f"[WARN] TWII file not found: {TWII_PATH}")
        return {}
    records = json.loads(TWII_PATH.read_text(encoding="utf-8"))
    if not records:
        return {}
    closes = [r["close"] for r in records]
    highs  = [r.get("high", c) or c for r, c in zip(records, closes)]
    lows   = [r.get("low",  c) or c for r, c in zip(records, closes)]
    regime_map = {}
    for i, rec in enumerate(records):
        regime_map[rec["date"]] = classify_regime_at(closes, highs, lows, i)
    return regime_map

TWII_REGIMES = load_twii_regimes()
print(f"Loaded {len(TWII_REGIMES)} TWII date→regime entries")

# ── Indicator calcs (copied from run_full_grid_backtest.py) ──

def calc_ma2(closes, period):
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
    if avg_loss == 0:
        rsi.append(100)
    else:
        rs = avg_gain / avg_loss
        rsi.append(100 - 100 / (1 + rs))
    for i in range(period, len(deltas)):
        gain = max(deltas[i], 0)
        loss = -min(deltas[i], 0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        if avg_loss == 0:
            rsi.append(100)
        else:
            rs = avg_gain / avg_loss
            rsi.append(100 - 100 / (1 + rs))
    return [None] + rsi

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

def calc_macd(prices, fast=12, slow=26, signal=9):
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

# ── Regime-aware backtest ─────────────────────────────────────

def backtest_regime(records,
                    entry_type, entry_params,
                    exit_type,  exit_params,
                    stop_loss_pct=10.0, take_profit_pct=20.0):
    """
    Same as backtest_mixed but tracks per-regime stats.
    Returns overall stats + {regime: {win_rate, total_return, num_trades}}.
    """
    if len(records) < 60:
        return None

    closes  = [r["close"] for r in records]
    highs   = [r.get("high", 0) or 0 for r in records]
    lows    = [r.get("low",  0) or 0 for r in records]

    # Pre-compute all indicators
    indicators = {}

    for fast, slow in rg.MA_PARAMS:
        key_f = f"ma_{fast}_{slow}"
        key_s = f"ma_s_{slow}"
        if key_f not in indicators:
            indicators[key_f] = calc_ma2(closes, fast)
        if key_s not in indicators:
            indicators[key_s] = calc_ma2(closes, slow)

    indicators["rsi"] = calc_rsi(closes, 14)
    macd_l, signal_l, hist = calc_macd(closes, 12, 26, 9)
    indicators["macd_hist"] = hist
    bb_u, bb_l = calc_bb(closes, 20, 2)
    indicators["bb_u"] = bb_u
    indicators["bb_l"] = bb_l
    k_vals, d_vals = calc_kd(highs, lows, closes, 9, 3)
    indicators["k"] = k_vals
    indicators["d"] = d_vals

    def make_entry_cond(t, p, i):
        if t == "MA_CROSS":
            f, s = p["fast"], p["slow"]
            ma_f = indicators.get(f"ma_{f}_{s}") or calc_ma2(closes, f)
            ma_s = indicators.get(f"ma_s_{s}") or calc_ma2(closes, s)
            if i < 1 or ma_f[i] is None or ma_s[i] is None or ma_f[i-1] is None or ma_s[i-1] is None:
                return False
            return (ma_f[i] > ma_s[i] and ma_f[i-1] <= ma_s[i-1])
        elif t == "RSI":
            rsi = indicators["rsi"]
            if i < 14 or rsi[i] is None:
                return False
            return (rsi[i] < p.get("entry_buy", 30))
        elif t == "MACD":
            hist = indicators["macd_hist"]
            if i < 1 or hist[i] is None:
                return False
            return (hist[i] > 0 and hist[i-1] <= 0)
        elif t == "BB_LOWER":
            bb_l = indicators["bb_l"]
            if bb_l[i] is None:
                return False
            return (closes[i] <= bb_l[i])
        elif t == "KD":
            k = indicators["k"]; d = indicators["d"]
            if k[i] is None or d[i] is None:
                return False
            return (k[i] < p.get("lo_threshold", 20) and d[i] < p.get("lo_threshold", 20))
        return False

    def make_exit_cond(t, p, i):
        if t == "MA_CROSS":
            f, s = p["fast"], p["slow"]
            ma_f = indicators.get(f"ma_{f}_{s}") or calc_ma2(closes, f)
            ma_s = indicators.get(f"ma_s_{s}") or calc_ma2(closes, s)
            if i < 1 or ma_f[i] is None or ma_s[i] is None or ma_f[i-1] is None or ma_s[i-1] is None:
                return False
            return (ma_f[i] < ma_s[i] and ma_f[i-1] >= ma_s[i-1])
        elif t == "RSI":
            rsi = indicators["rsi"]
            if i < 14 or rsi[i] is None:
                return False
            return (rsi[i] > p.get("exit_sell", 70))
        elif t == "MACD":
            hist = indicators["macd_hist"]
            if i < 1 or hist[i] is None:
                return False
            return (hist[i] < 0 and hist[i-1] >= 0)
        elif t == "BB_LOWER":
            bb_u = indicators["bb_u"]
            if bb_u[i] is None:
                return False
            return (closes[i] >= bb_u[i])
        elif t == "KD":
            k = indicators["k"]; d = indicators["d"]
            if k[i] is None or d[i] is None:
                return False
            return (k[i] > p.get("hi_threshold", 80) and d[i] > p.get("hi_threshold", 80))
        return False

    entry_cond = lambda i: make_entry_cond(entry_type, entry_params, i)
    exit_cond  = lambda i: make_exit_cond(exit_type, exit_params, i)

    # Collect all completed trades with regime
    all_trades = []
    position = None  # (buy_idx, buy_price)

    for i in range(20, len(records)):
        price = closes[i]
        if price is None or price <= 0:
            continue

        if position is None:
            if entry_cond(i):
                # Get regime at entry date
                entry_date = records[i]["date"]
                regime = TWII_REGIMES.get(entry_date, "unknown")
                position = (i, price, regime)
        else:
            buy_idx, buy_price, buy_regime = position
            ret_pct = (price - buy_price) / buy_price * 100

            exit_reason = "signal"
            if ret_pct <= -stop_loss_pct:
                exit_reason = "stop_loss"
            elif ret_pct >= take_profit_pct:
                exit_reason = "take_profit"
            elif exit_cond(i):
                exit_reason = "signal_exit"

            if exit_reason != "signal":
                all_trades.append({
                    "entry_date":   records[buy_idx]["date"],
                    "exit_date":    records[i]["date"],
                    "return_pct":   round(ret_pct, 2),
                    "exit_reason":  exit_reason,
                    "holding_days": i - buy_idx,
                    "regime":       buy_regime,
                })
                position = None

    if not all_trades:
        return None

    # Overall stats
    rets = [t["return_pct"] for t in all_trades]
    num_trades = len(rets)

    # Per-regime stats
    regime_stats = {}
    for r_key in ["bull", "bear", "ranging"]:
        r_trades = [t for t in all_trades if t["regime"] == r_key]
        if r_trades:
            r_rets = [t["return_pct"] for t in r_trades]
            regime_stats[r_key] = {
                "num_trades":    len(r_trades),
                "win_rate":      round(sum(1 for x in r_rets if x > 0) / len(r_rets) * 100, 1),
                "total_return":  round(sum(r_rets), 2),
                "avg_return":    round(sum(r_rets) / len(r_rets), 2),
            }
        else:
            regime_stats[r_key] = {"num_trades": 0, "win_rate": None, "total_return": None, "avg_return": None}

    return {
        "num_trades":    num_trades,
        "total_return":  sum(rets),
        "win_rate":      sum(1 for r in rets if r > 0) / num_trades * 100,
        "avg_return":    sum(rets) / num_trades,
        "max_return":    max(rets),
        "min_return":    min(rets),
        "avg_holding":   sum(t["holding_days"] for t in all_trades) / num_trades,
        "regime_stats":  regime_stats,
    }

# ── Industry lookup ──────────────────────────────────────────

INDUSTRY_MAP = {}
smi = Path("C:/Users/Claw/Documents/StockInfos/StockMarketInfo.csv")
if smi.exists():
    with open(smi, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            INDUSTRY_MAP[row["stock_id"]] = row.get("industry_category", "")

# ── Main ─────────────────────────────────────────────────────

def main():
    # Clear old CSV to avoid mixed schema
    if OUTPUT_CSV.exists():
        OUTPUT_CSV.unlink()
        print(f"[CLEAR] Removed old {OUTPUT_CSV}")

    # Field names (extended with regime columns)
    FIELDNAMES = [
        "股票代碼", "股票名稱", "產業類別",
        "進場指標", "進場參數", "出场指標", "出场參數",
        "總報酬%", "勝率%", "平均報酬%", "最大單筆%", "最小單筆%",
        "交易次數", "平均持有天數", "停損%", "停利%",
        "評分",
        # Per-regime breakdown
        "多頭交易次數", "多頭勝率%", "多頭總報酬%",
        "空頭交易次數", "空頭勝率%", "空頭總報酬%",
        "盤整交易次數", "盤整勝率%", "盤整總報酬%",
    ]

    hist_files = sorted(HIST_DIR.glob("*.json"))
    stocks = []
    for f in hist_files:
        code = f.stem
        if len(code) != 4:
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        if not data or len(data) < 60:
            continue
        name = data[0].get("name", code)
        stocks.append((code, name, data))

    print(f"股票池：{len(stocks)} 檔")
    print(f"網格組合：{len(GRID_COMBINATIONS)} 種")
    total_runs = len(stocks) * len(GRID_COMBINATIONS)
    print(f"總回測：{total_runs:,} 次")
    print()

    t0 = time.time()
    done = 0

    for code, name, records in stocks:
        industry = INDUSTRY_MAP.get(code, "")

        for combo in GRID_COMBINATIONS:
            result = backtest_regime(
                records,
                combo["entry_type"], combo["entry_params"],
                combo["exit_type"],  combo["exit_params"],
                stop_loss_pct=10.0, take_profit_pct=20.0,
            )

            if result and result["num_trades"] > 0:
                rs = result["regime_stats"]
                row = {
                    "股票代碼":        code,
                    "股票名稱":        name,
                    "產業類別":        industry,
                    "進場指標":        combo["entry_type"],
                    "進場參數":        json.dumps(combo["entry_params"]),
                    "出场指標":        combo["exit_type"],
                    "出场參數":        json.dumps(combo["exit_params"]),
                    "總報酬%":         round(result["total_return"], 2),
                    "勝率%":           round(result["win_rate"], 1),
                    "平均報酬%":       round(result["avg_return"], 2),
                    "最大單筆%":       round(result["max_return"], 2),
                    "最小單筆%":       round(result["min_return"], 2),
                    "交易次數":        result["num_trades"],
                    "平均持有天數":    round(result["avg_holding"], 1),
                    "停損%":           10.0,
                    "停利%":           20.0,
                    "評分":            round(result["total_return"] * result["win_rate"] / 100, 2),
                    # 多頭
                    "多頭交易次數":    rs["bull"]["num_trades"],
                    "多頭勝率%":       rs["bull"]["win_rate"] or "",
                    "多頭總報酬%":     rs["bull"]["total_return"] or "",
                    # 空頭
                    "空頭交易次數":    rs["bear"]["num_trades"],
                    "空頭勝率%":       rs["bear"]["win_rate"] or "",
                    "空頭總報酬%":     rs["bear"]["total_return"] or "",
                    # 盤整
                    "盤整交易次數":    rs["ranging"]["num_trades"],
                    "盤整勝率%":       rs["ranging"]["win_rate"] or "",
                    "盤整總報酬%":     rs["ranging"]["total_return"] or "",
                }

                with open(OUTPUT_CSV, "a", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, fieldnames=FIELDNAMES)
                    if OUTPUT_CSV.stat().st_size == 0:
                        w.writeheader()
                    w.writerow(row)

            done += 1

        elapsed = time.time() - t0
        pct = done / total_runs * 100
        eta = elapsed / done * (total_runs - done) if done > 0 else 0
        print(f"\r[{done:5d}/{total_runs} ({pct:.1f}%) ETA:{eta:.0f}s] {code} {name}   ", end="", flush=True)

    elapsed = time.time() - t0
    print(f"\n\n✅ 完成！{elapsed:.1f}s，平均 {elapsed/total_runs*1000:.2f}ms/次回測")
    print(f"結果寫入：{OUTPUT_CSV}")

if __name__ == "__main__":
    main()