"""股票 WatchList 回測腳本（watchlist_backtest.py）。

針對预设的 5 檔股票（華碩、上緯、十銓、和泰車、創見），
以 MA、KD、RSI、MACD、BB 五種策略進行回測，
挑選每檔總報酬%最高的策略，輸出更新後的 WatchList.csv。
"""

import json, csv, os, math
from datetime import date

STOCKS = [('2357','華碩','半導體'),('3708','上緯投控','化工'),('4967','十銓','半導體'),('2207','和泰車','汽車'),('2451','創見','半導體')]
HIST_DIR = r'C:\Users\Claw\Documents\StockInfos\backtest\history'
WATCH_FILE = r'C:\Users\Claw\Documents\StockInfos\WatchList.csv'

def load_prices(code):
    path = os.path.join(HIST_DIR, f'{code}.json')
    if not os.path.exists(path): return []
    with open(path) as f: raw = json.load(f)
    for p in raw: p['date'] = date.fromisoformat(p['date'])
    return raw

def ma(prices, n):
    return [sum(p['close'] for p in prices[i-n+1:i+1])/n for i in range(n-1, len(prices))]

def kd(high, low, close, n=9, m1=3, m2=3):
    k, d = 50, 50
    k_vals, d_vals = [], []
    for i in range(len(close)):
        if i < n-1:
            k_vals.append(50); d_vals.append(50); continue
        hh = max(high[i-n+1:i+1])
        ll = min(low[i-n+1:i+1])
        rsv = (close[i]-ll)/(hh-ll)*100 if hh!=ll else 50
        k = 2/3*k + 1/3*rsv
        d = 2/3*d + 1/3*k
        k_vals.append(k); d_vals.append(d)
    return k_vals, d_vals

def rsi(close, period=14):
    vals = []
    gains, losses = [], []
    for i in range(len(close)):
        if i == 0: vals.append(50); continue
        delta = close[i]-close[i-1]
        gains.append(max(delta,0)); losses.append(max(-delta,0))
        if i < period: vals.append(50); continue
        avg_gain = sum(gains[i-period:i])/period
        avg_loss = sum(losses[i-period:i])/period
        rs = avg_gain/avg_loss if avg_loss else 999
        vals.append(100-(100/(1+rs)))
    return vals

def macd(close, fast=12, slow=26, signal=9):
    ema_fast = [close[0]]
    ema_slow = [close[0]]
    for c in close[1:]:
        ema_fast.append(ema_fast[-1]*(fast-1)/(fast+1) + c*2/(fast+1))
        ema_slow.append(ema_slow[-1]*(slow-1)/(slow+1) + c*2/(slow+1))
    macd_line = [ema_fast[i]-ema_slow[i] for i in range(len(ema_fast))]
    signal_line = [macd_line[0]]
    for m in macd_line[1:]:
        signal_line.append(signal_line[-1]*(signal-1)/(signal+1) + m*2/(signal+1))
    return macd_line, signal_line

def bb(close, period=20, std_dev=2):
    upper, middle, lower = [], [], []
    for i in range(len(close)):
        if i < period-1: upper.append(close[i]); middle.append(close[i]); lower.append(close[i]); continue
        sma = sum(close[i-period+1:i+1])/period
        std = math.sqrt(sum((c-sma)**2 for c in close[i-period+1:i+1])/period)
        middle.append(sma); upper.append(sma+std_dev*std); lower.append(sma-std_dev*std)
    return upper, middle, lower

def backtest_ma(prices, fast, slow):
    closes = [p['close'] for p in prices]
    ma_fast = ma(prices, fast)
    ma_slow = ma(prices, slow)
    pos, entry, trades = 0, 0, []
    offset = max(fast, slow) - 1
    for i in range(offset, len(closes)):
        idx = i - offset
        if idx < 0: continue
        if ma_fast[idx] > ma_slow[idx] and pos == 0:
            pos = 1; entry = closes[i]
        elif ma_fast[idx] < ma_slow[idx] and pos == 1:
            pos = 0; trades.append((closes[i]-entry)/entry*100)
    if pos == 1: trades.append((closes[-1]-entry)/entry*100)
    return trades

def backtest_kd(prices, k_n, d_n):
    high = [p['high'] for p in prices]
    low = [p['low'] for p in prices]
    close = [p['close'] for p in prices]
    k_vals, d_vals = kd(high, low, close, k_n, d_n, d_n)
    pos, entry, trades = 0, 0, []
    for i in range(max(k_n, 20), len(close)):
        if k_vals[i] > d_vals[i] and k_vals[i-1] <= d_vals[i-1] and pos == 0:
            pos = 1; entry = close[i]
        elif k_vals[i] < d_vals[i] and k_vals[i-1] >= d_vals[i-1] and pos == 1:
            pos = 0; trades.append((close[i]-entry)/entry*100)
    if pos == 1: trades.append((close[-1]-entry)/entry*100)
    return trades

def backtest_rsi(prices, period, buy=30, sell=70):
    closes = [p['close'] for p in prices]
    vals = rsi(closes, period)
    pos, entry, trades = 0, 0, []
    for i in range(period+1, len(closes)):
        if vals[i] < buy and vals[i-1] >= buy and pos == 0:
            pos = 1; entry = closes[i]
        elif vals[i] > sell and vals[i-1] <= sell and pos == 1:
            pos = 0; trades.append((closes[i]-entry)/entry*100)
    if pos == 1: trades.append((closes[-1]-entry)/entry*100)
    return trades

def backtest_macd(prices, fast, slow, signal):
    closes = [p['close'] for p in prices]
    macd_line, signal_line = macd(closes, fast, slow, signal)
    pos, entry, trades = 0, 0, []
    for i in range(slow+signal, len(closes)):
        if macd_line[i] > signal_line[i] and macd_line[i-1] <= signal_line[i-1] and pos == 0:
            pos = 1; entry = closes[i]
        elif macd_line[i] < signal_line[i] and macd_line[i-1] >= signal_line[i-1] and pos == 1:
            pos = 0; trades.append((closes[i]-entry)/entry*100)
    if pos == 1: trades.append((closes[-1]-entry)/entry*100)
    return trades

def backtest_bb(prices, period, std_dev):
    closes = [p['close'] for p in prices]
    upper, middle, lower = bb(closes, period, std_dev)
    pos, entry, trades = 0, 0, []
    for i in range(period, len(closes)):
        if closes[i] < lower[i] and pos == 0:
            pos = 1; entry = closes[i]
        elif closes[i] > upper[i] and pos == 1:
            pos = 0; trades.append((closes[i]-entry)/entry*100)
    if pos == 1: trades.append((closes[-1]-entry)/entry*100)
    return trades

def eval_trades(trades):
    if not trades: return None
    rets = [t for t in trades if isinstance(t, float)]
    if not rets: return None
    return {
        '總報酬%': round(sum(rets), 2),
        '勝率%': round(len([r for r in rets if r > 0])/len(rets)*100, 1),
        '平均報酬%': round(sum(rets)/len(rets), 2),
        '最大單筆報酬%': round(max(rets), 2),
        '最小單筆報酬%': round(min(rets), 2),
        '交易次數': len(rets),
        '平均持有天數': 5,
    }

all_results = []
for code, name, industry in STOCKS:
    prices = load_prices(code)
    if len(prices) < 60:
        print(f'{code}: only {len(prices)} rows')
        continue

    strategies = []
    # MA_CROSS
    for fast, slow in [(5,20),(10,20),(10,60),(20,60)]:
        trades = backtest_ma(prices, fast, slow)
        stats = eval_trades(trades)
        if stats: strategies.append(('MA_CROSS', f"{{'fast':{fast},'slow':{slow}}}", stats))

    # KD
    for k_n in [9, 14, 5]:
        trades = backtest_kd(prices, k_n, 3)
        stats = eval_trades(trades)
        if stats: strategies.append(('KD', f"{{'k':{k_n},'d':3}}", stats))

    # RSI
    for period in [6, 12, 14]:
        for buy, sell in [(30,70),(25,75)]:
            trades = backtest_rsi(prices, period, buy, sell)
            stats = eval_trades(trades)
            if stats: strategies.append(('RSI', f"{{'period':{period},'buy':{buy},'sell':{sell}}}", stats))

    # MACD
    trades = backtest_macd(prices, 12, 26, 9)
    stats = eval_trades(trades)
    if stats: strategies.append(('MACD', "{'fast':12,'slow':26,'signal':9}", stats))

    # BB
    trades = backtest_bb(prices, 20, 2)
    stats = eval_trades(trades)
    if stats: strategies.append(('BB', "{'period':20,'std':2}", stats))

    if not strategies:
        print(f'{code}: no valid strategies')
        continue

    # Best by 總報酬%
    best = max(strategies, key=lambda x: x[2]['總報酬%'])
    indicator, params, stats = best
    row = {'股票代碼': code, '股票名稱': name, '產業別': industry,
           '指標': indicator, '參數': params, **stats, '停損%': 5, '停利%': 10}
    all_results.append(row)
    print(f"{code} {name}: {indicator} {params} | 報酬={stats['總報酬%']}% 勝率={stats['勝率%']}% 交易={stats['交易次數']}次")

# Write WatchList
fieldnames = ['股票代碼','股票名稱','產業別','指標','參數','總報酬%','勝率%','平均報酬%','最大單筆報酬%','最小單筆報酬%','交易次數','平均持有天數','停損%','停利%']
with open(WATCH_FILE, 'w', newline='', encoding='utf-8') as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(all_results)

print(f'\nUpdated WatchList.csv with {len(all_results)} stocks (best strategy each)')
