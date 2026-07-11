"""
Phase 2 第二步：回測引擎

功能：
1. 計算各指標維度的日 IC（資訊係數）— 指標值與未來 N 日報酬的相關性
2. 滾動視窗 IC 統計（訓練期 80 天）
3. 策略回測：Top/Bottom 30% composite score 為買/賣訊號，持有 5/10/20 日結算
4. 與現有技術指標（MA_CROSS/MACD/KD/RSI/BB）績效對比

產出：
- backtest/bt_ic_report.txt：各維度 IC 統計
- backtest/bt_strategy_report.txt：策略績效 vs 技術指標

依賴：Python 標準 library（csv / json / os / statistics）
"""

import csv
import json
import os
import math
from collections import defaultdict
from datetime import datetime, timedelta

# ── 路徑 ──────────────────────────────────────────────────────────
STOCK_DIR    = r"C:\Users\Claw\Documents\StockInfos"
HIST_INDICATOR = os.path.join(STOCK_DIR, "backtest", "indicators_history.csv")
HIST_PRICE_DIR = os.path.join(STOCK_DIR, "backtest", "history")
WATCHLIST_CSV  = os.path.join(STOCK_DIR, "WatchList.csv")
OUTPUT_DIR     = os.path.join(STOCK_DIR, "backtest")

FACTORS = [
    'foreign_5d', 'inv_5d', 'dealer_5d',
    'inst_streak', 'inst_agree',
    'ratio', 'director_chg_pct',
    'ret_20d', 'ret_vs_ind',
    'composite',
]

# ── 輔助 ──────────────────────────────────────────────────────────

def load_indicators():
    """讀 indicators_history.csv，回傳 {date: {code: factor_dict}}"""
    data = defaultdict(dict)
    with open(HIST_INDICATOR, encoding='utf-8-sig') as f:
        for row in csv.DictReader(f):
            date = row['date']
            code = row['code']
            rec = {}
            for fld in FACTORS + ['industry']:
                rec[fld] = row.get(fld, '')
            data[date][code] = rec
    return data


def load_watchlist_perf():
    """讀 WatchList.csv，回傳 {code: {indicator, 總報酬%, 勝率%, avg_ret%, ...}}"""
    perf = {}
    with open(WATCHLIST_CSV, encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = row.get('股票代碼', '').strip()
            if not code:
                continue
            perf[code] = {
                'indicator': row.get('指標', ''),
                '總報酬%':   float(row.get('總報酬%', 0) or 0),
                '勝率%':     float(row.get('勝率%', 0) or 0),
                'AvgRet%':   float(row.get('平均報酬%', 0) or 0),
                '交易次數':  int(row.get('交易次數', 0) or 0),
            }
    return perf


def load_price_history(code):
    """讀 history/{code}.json，回傳 {date_str: close}"""
    path = os.path.join(HIST_PRICE_DIR, f"{code}.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        rows = json.load(f)
    return {r['date']: r['close'] for r in rows}


def pearson_ic(xs, ys):
    """兩組等長數值的皮爾森相關係數（-1~1）"""
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)


def rank_ic(xs, ys):
    """
    Spearman 等级相關係數（Rank IC）。
    xs, ys 為等長數值列表。
    """
    n = len(xs)
    if n < 3:
        return None
    # rank xs
    ranked_x = {v: r for r, v in enumerate(sorted(set(xs)), 1)}
    rx = [ranked_x.get(v, 0) for v in xs]
    # rank ys
    ranked_y = {v: r for r, v in enumerate(sorted(set(ys)), 1)}
    ry = [ranked_y.get(v, 0) for v in ys]
    return pearson_ic(rx, ry)


# ── Step 1: 計算每日 IC ───────────────────────────────────────────

def calc_daily_ic(indicators, forward_days=5):
    """
    對每個交易日，計算各因子與未來 forward_days 日報酬的 Rank IC。
    回傳 {date: {factor: ic_value}}
    """
    all_dates = sorted(indicators.keys())

    # 建立股價 lookup：{code: {date: close}}
    # （延遲載入，按需讀取）
    price_cache = {}

    def get_ret(code, date_str, days):
        """date_str 的 YYYY-MM-DD，回測 days 日後報酬%"""
        if code not in price_cache:
            price_cache[code] = load_price_history(code)
        ph = price_cache[code]
        if not ph:
            return None
        dates_sorted = sorted(ph.keys())
        # 找 date_str 的位置
        try:
            idx = dates_sorted.index(date_str)
        except ValueError:
            # 找 <= date_str
            idx = None
            for i, d in enumerate(dates_sorted):
                if d <= date_str:
                    idx = i
            if idx is None:
                return None
        if idx + days >= len(dates_sorted):
            return None
        p0 = ph[dates_sorted[idx]]
        p1 = ph[dates_sorted[idx + days]]
        if p0 == 0:
            return None
        return (p1 - p0) / p0 * 100

    daily_ic = {}  # {date: {factor: ic}}

    for i, date_str in enumerate(all_dates):
        # 需要有足夠未來天數
        # 用 YYYYMMDD 格式，但 get_ret 需要 YYYY-MM-DD
        date_iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

        # 收集這天所有股票各因子值與未來報酬
        factor_values = {f: [] for f in FACTORS}
        future_rets   = []

        for code, rec in indicators[date_str].items():
            fret = get_ret(code, date_iso, forward_days)
            if fret is None:
                continue
            future_rets.append(fret)
            for f in FACTORS:
                val = rec.get(f, '')
                factor_values[f].append(float(val) if val not in ('', 'None') else None)

        ic_row = {}
        for f in FACTORS:
            # 移除 None
            pairs = [(v, r) for v, r in zip(factor_values[f], future_rets)
                     if v is not None and not (isinstance(v, float) and math.isnan(v))]
            if len(pairs) < 5:
                ic_row[f] = None
                continue
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            ic_row[f] = rank_ic(xs, ys)

        daily_ic[date_str] = ic_row

    return daily_ic


# ── Step 2: 滾動 IC 統計 ──────────────────────────────────────────

def rolling_ic_stats(daily_ic, window=80):
    """對每日 IC 序列做滾動 window 日平均，回傳 Mean IC / IC>0 比率"""
    dates = sorted(daily_ic.keys())
    stats = {}

    for i in range(window - 1, len(dates)):
        window_dates = dates[i - window + 1:i + 1]
        for f in FACTORS:
            ics = [daily_ic[d].get(f) for d in window_dates if daily_ic[d].get(f) is not None]
            if len(ics) < 10:
                continue
            mean_ic = sum(ics) / len(ics)
            pos_ratio = sum(1 for v in ics if v > 0) / len(ics)
            if f not in stats:
                stats[f] = []
            stats[f].append({'date': dates[i], 'mean_ic': mean_ic, 'pos_ratio': pos_ratio, 'n': len(ics)})

    return stats


# ── Step 3: 策略回測 ─────────────────────────────────────────────

def strategy_backtest(indicators, daily_ic, top_pct=0.3, hold_days=5, window=80):
    """
    複合指標策略回測。

    每天：
    1. 取 window 天內 composite score 平均最高的 top_pct 檔為買訊
    2. 持有 hold_days 日後結算報酬
    3. 記錄 vs同期 buy&hold 超額報酬
    """
    all_dates = sorted(indicators.keys())

    trades = []  # [{date, code, signal, ret, bh_ret, excess}]

    for i in range(window, len(all_dates) - hold_days):
        signal_date = all_dates[i]

        # window 天內的 composite score 平均（滾動基準）
        window_dates = all_dates[i - window + 1:i + 1]

        scores = {}
        for code in indicators[signal_date]:
            vals = []
            for wd in window_dates:
                if code in indicators[wd]:
                    c = indicators[wd][code].get('composite', '')
                    if c not in ('', 'None'):
                        vals.append(float(c))
            if vals:
                scores[code] = sum(vals) / len(vals)

        if len(scores) < 5:
            continue

        # 排序，取 Top/Bottom
        sorted_codes = sorted(scores.keys(), key=lambda c: scores[c], reverse=True)
        n = max(1, int(len(sorted_codes) * top_pct))
        top_codes    = set(sorted_codes[:n])
        bottom_codes = set(sorted_codes[-n:])

        # 取得信號日的 IC（Composite 的 IC）
        ic_val = daily_ic.get(signal_date, {}).get('composite')

        # 計算持有回報（用 price history）
        signal_date_iso = f"{signal_date[:4]}-{signal_date[4:6]}-{signal_date[6:8]}"
        future_date_idx = None
        # 找信號日之後 hold_days 個交易日
        all_prices_dates = None  # lazy load
        for ci, cd in enumerate(all_dates[i:]):
            if cd >= signal_date:
                if all_prices_dates is None:
                    all_prices_dates = sorted(all_dates)
                if ci >= hold_days:
                    break
                future_date_idx = ci

        # 簡化：用信號日 vs hold_days 後的日期直接算
        # 收集報酬
        for code in top_codes:
            ret, bh_ret = single_trade_ret(code, signal_date, hold_days)
            if ret is not None:
                trades.append({
                    'date': signal_date,
                    'code': code,
                    'signal': 'LONG',
                    'ret': ret,
                    'bh_ret': bh_ret,
                    'excess': ret - bh_ret if bh_ret is not None else None,
                    'composite_ic': ic_val,
                })
        for code in bottom_codes:
            ret, bh_ret = single_trade_ret(code, signal_date, hold_days)
            if ret is not None:
                trades.append({
                    'date': signal_date,
                    'code': code,
                    'signal': 'SHORT',
                    'ret': ret,
                    'bh_ret': bh_ret,
                    'excess': ret - bh_ret if bh_ret is not None else None,
                    'composite_ic': ic_val,
                })

    return trades


def single_trade_ret(code, signal_date_str, hold_days):
    """
    信號日（YYYYMMDD）買進，持有 hold_days 個交易日後賣出，計算報酬%
    回傳 (ret%, bh_ret%)
    """
    signal_date_iso = f"{signal_date_str[:4]}-{signal_date_str[4:6]}-{signal_date_str[6:8]}"

    # 從 history 找信號日收盤價
    ph = load_price_history(code)
    if not ph:
        return None, None

    all_dates_sorted = sorted(ph.keys())

    # 找信號日 index
    try:
        idx0 = all_dates_sorted.index(signal_date_iso)
    except ValueError:
        # 找最近的
        idx0 = None
        for ii, dd in enumerate(all_dates_sorted):
            if dd <= signal_date_iso:
                idx0 = ii
        if idx0 is None:
            return None, None

    idx1 = idx0 + hold_days
    if idx1 >= len(all_dates_sorted):
        return None, None

    p0 = ph[all_dates_sorted[idx0]]
    p1 = ph[all_dates_sorted[idx1]]
    if p0 == 0:
        return None, None

    ret = (p1 - p0) / p0 * 100

    # buy&hold：同期大盤報酬（用 0050 代表）
    bh_ph = load_price_history('0050')
    if bh_ph:
        bh_dates = sorted(bh_ph.keys())
        try:
            bhidx0 = bh_dates.index(signal_date_iso)
        except ValueError:
            bhidx0 = None
            for ii, dd in enumerate(bh_dates):
                if dd <= signal_date_iso:
                    bhidx0 = ii
        if bhidx0 and bhidx0 + hold_days < len(bh_dates):
            bp0 = bh_ph[bh_dates[bhidx0]]
            bp1 = bh_ph[bh_dates[bhidx0 + hold_days]]
            if bp0 != 0:
                bh_ret = (bp1 - bp0) / bp0 * 100
            else:
                bh_ret = None
        else:
            bh_ret = None
    else:
        bh_ret = None

    return ret, bh_ret


# ── 主報告生成 ───────────────────────────────────────────────────

def build_reports():
    print("📊 回測引擎啟動...")

    print("  讀取 indicators_history.csv...")
    indicators = load_indicators()
    dates = sorted(indicators.keys())
    print(f"  {len(dates)} 天 × {len(indicators[dates[-1]])} 檔")

    print("  讀取 WatchList 績效...")
    watchlist_perf = load_watchlist_perf()

    # ── IC 計算 ──────────────────────────────────────────────────
    for fdays in [5, 10, 20]:
        print(f"\n  計算 Rank IC（持有 {fdays} 日）...")
        daily_ic = calc_daily_ic(indicators, forward_days=fdays)

        # 全部時間的 IC 統計
        all_ics = {f: [] for f in FACTORS}
        for d, row in daily_ic.items():
            for f in FACTORS:
                if row.get(f) is not None:
                    all_ics[f].append(row[f])

        ic_lines = []
        ic_lines.append(f"\n{'='*60}")
        ic_lines.append(f"Rank IC 統計（持有 {fdays} 日，{len(dates)} 天）")
        ic_lines.append(f"{'='*60}")
        ic_lines.append(f"{'因子':<22} {'Mean IC':>9} {'IC>0比率':>9} {'Min IC':>9} {'Max IC':>9} {'筆數':>6}")
        ic_lines.append(f"{'-'*60}")

        ic_summary = {}
        for f in FACTORS:
            ics = all_ics[f]
            if len(ics) < 5:
                continue
            mean_ic = sum(ics) / len(ics)
            pos_r   = sum(1 for v in ics if v > 0) / len(ics)
            ic_summary[f] = {
                'mean_ic': mean_ic, 'pos_ratio': pos_r,
                'min_ic': min(ics), 'max_ic': max(ics), 'n': len(ics)
            }
            ic_lines.append(
                f"{f:<22} {mean_ic:>+9.4f} {pos_r:>9.1%} "
                f"{min(ics):>+9.4f} {max(ics):>+9.4f} {len(ics):>6}"
            )

        ic_report = "\n".join(ic_lines)
        print(ic_report)

        # 寫檔
        ic_out = os.path.join(OUTPUT_DIR, f"bt_ic_report_{fdays}d.txt")
        with open(ic_out, 'w', encoding='utf-8') as f:
            f.write(ic_report)
        print(f"  ✅ {ic_out}")

        # ── 策略回測（Top 30% 持有 5/10/20 日）──
        print(f"\n  策略回測（持有 {fdays} 日）...")
        trades = strategy_backtest(indicators, daily_ic, top_pct=0.3, hold_days=fdays, window=80)

        if trades:
            long_trades  = [t for t in trades if t['signal'] == 'LONG']
            short_trades = [t for t in trades if t['signal'] == 'SHORT']
            excess_list  = [t['excess'] for t in long_trades if t['excess'] is not None]

            def avg(lst):
                return sum(lst) / len(lst) if lst else None

            long_avg  = avg([t['ret'] for t in long_trades])
            short_avg = avg([t['ret'] for t in short_trades])
            excess_avg = avg(excess_list)
            win_rate  = sum(1 for t in long_trades if t['ret'] > 0) / len(long_trades) if long_trades else 0

            print(f"\n  Long 策略（Top 30%，持有 {fdays} 日）:")
            print(f"    交易次數: {len(long_trades)}")
            print(f"    平均報酬: {long_avg:+.2f}%" if long_avg else "    平均報酬: N/A")
            print(f"    勝率:     {win_rate:.1%}")
            print(f"    vs BH:    {excess_avg:+.2f}%（平均超額報酬）" if excess_avg else "    vs BH: N/A")

            # 對比 WatchList 技術指標
            wl_lines = []
            wl_lines.append(f"\n{'='*60}")
            wl_lines.append(f"技術指標 benchmark vs 複合指標策略（持有 {fdays} 日）")
            wl_lines.append(f"{'='*60}")
            wl_lines.append(f"{'代碼':>6} {'指標':<10} {'總報酬%':>9} {'勝率%':>7} {'AvgRet%':>8} {'次數':>5}  {'複合指標AvgRet':>14}")
            wl_lines.append(f"{'-'*60}")
            for code, perf in sorted(watchlist_perf.items()):
                indicator = perf['indicator']
                # 找同期複合指標報酬（用該檔在所有 long_trades 的平均報酬當代理）
                code_trades = [t for t in long_trades if t['code'] == code]
                comp_avg = avg([t['ret'] for t in code_trades]) if code_trades else None
                comp_str = f"{comp_avg:+.2f}%" if comp_avg is not None else "  N/A  "
                wl_lines.append(
                    f"{code:>6} {indicator:<10} {perf['總報酬%']:>+9.1f} "
                    f"{perf['勝率%']:>7.1f} {perf['AvgRet%']:>+8.2f} "
                    f"{perf['交易次數']:>5}  {comp_str}"
                )
            wl_report = "\n".join(wl_lines)
            print(wl_report)

            strat_out = os.path.join(OUTPUT_DIR, f"bt_strategy_report_{fdays}d.txt")
            with open(strat_out, 'w', encoding='utf-8') as f:
                f.write(ic_report + "\n" + wl_report)
            print(f"  ✅ {strat_out}")

        else:
            print(f"  ⚠️  無交易记录（視窗內資料不足）")

    print("\n✅ 回測完成")


if __name__ == "__main__":
    build_reports()
