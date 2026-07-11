"""
regime_aware_backtest.py v3（含產業方向感知）

使用場景：
  Phase 2 回測引擎，讀取歷史資料進行三層過濾系統回測。
  三種模式對比：BASELINE / FILTER_ONLY / INDUSTRY_AWARE。
  手動執行，無 cron。

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    三大法人買賣超日报/*.csv → STOCK_DIR（法人日交易）
    backtest/history/*.json → BACKTEST_DIR（個股日線）
    industry_signals_timeseries.json → BACKTEST_DIR（產業方向，由 industry_flow_analysis.py 產出）
  輸出：
    回測結果寫入 stdout（無固定檔案）

三層過濾系統：
  Level 1: 大盤方向 (TWII MA20 vs MA60)
  Level 2: 個股法人信心分數
  Level 3: 產業方向 (該檔所屬產業的法人 aggregate)
"""

import json, csv, os, re, bisect
from collections import defaultdict

import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_DIR, BACKTEST_DIR, HISTORY_DIR, INST_HISTORY
HIST_DIR    = HISTORY_DIR
HIST_INDICATOR = BACKTEST_DIR / "indicators_history.csv"
OUTPUT_DIR  = BACKTEST_DIR
# ========================================================================
# 技術指標
# ========================================================================

def calc_ma(closes, period):
    if len(closes) < period: return [None]*len(closes)
    return [None if i<period-1 else sum(closes[i-period+1:i+1])/period for i in range(len(closes))]

def calc_ema(c, p):
    if len(c) < p: return [None]*len(c)
    k=2/(p+1); e=[None]*(p-1); e.append(sum(c[:p])/p)
    for i in range(p, len(c)): e.append(c[i]*k+e[-1]*(1-k))
    return e

def calc_rsi(prices, period=14):
    if len(prices) < period+1: return [None]*len(prices)
    rsi=[None]*period
    deltas=[prices[i]-prices[i-1] for i in range(1, len(prices))]
    ag=sum(d for d in deltas[:period] if d>0)/period
    al=sum(-d for d in deltas[:period] if d<0)/period
    for i in range(period, len(deltas)+1):
        g=deltas[i-1] if deltas[i-1]>0 else 0
        l=-deltas[i-1] if deltas[i-1]<0 else 0
        ag=(ag*(period-1)+g)/period; al=(al*(period-1)+l)/period
        rs=ag/al if al!=0 else 0
        rsi.append(100-(100/(1+rs)))
    return rsi

def calc_macd(prices, fast=12, slow=26, signal=9):
    ef=calc_ema(prices, fast); es=calc_ema(prices, slow)
    macd=[None if ef[i] is None or es[i] is None else ef[i]-es[i] for i in range(len(prices))]
    sig=calc_ema([m if m is not None else 0 for m in macd], signal)
    for i in range(len(macd)):
        if macd[i] is None: sig[i]=None
    hist=[None if macd[i] is None or sig[i] is None else macd[i]-sig[i] for i in range(len(macd))]
    return macd, sig, hist

def calc_bb(closes, period=20, std_mult=2):
    ma=calc_ma(closes, period); u, l=[], []
    for i in range(len(closes)):
        if ma[i] is None: u.append(None); l.append(None)
        else:
            recent=closes[i-period+1:i+1]
            std=(sum((c-ma[i])**2 for c in recent)/period)**0.5
            u.append(ma[i]+std_mult*std); l.append(ma[i]-std_mult*std)
    return u, l

def calc_kd(highs, lows, closes, k_period=9, d_period=3):
    n=len(closes); kv, dv=[None]*n, [None]*n
    for i in range(k_period-1, n):
        hh=max(highs[i-k_period+1:i+1]); ll=min(lows[i-k_period+1:i+1])
        kv[i]=50 if hh==ll else 100*(closes[i]-ll)/(hh-ll)
    for i in range(k_period+d_period-2, n):
        w=kv[i-d_period+1:i+1]; dv[i]=None if None in w else sum(w)/d_period
    return kv, dv

def make_cond(ind, params, closes, highs, lows):
    if ind=='MA_CROSS':
        f, s=params['fast'], params['slow']
        mf=calc_ma(closes, f); ms=calc_ma(closes, s)
        e=lambda i:(mf[i] and ms[i] and mf[i-1] and ms[i-1] and mf[i]>ms[i] and mf[i-1]<=ms[i-1])
        x=lambda i:(mf[i] and ms[i] and mf[i-1] and ms[i-1] and mf[i]<ms[i] and mf[i-1]>=ms[i-1])
    elif ind=='RSI':
        p=params['period']; b, sell=params.get('buy',30), params.get('sell',70)
        rsi=calc_rsi(closes, p)
        e=lambda i:rsi[i] is not None and rsi[i]<b
        x=lambda i:rsi[i] is not None and rsi[i]>sell
    elif ind=='MACD':
        f, sl, sig=params['fast'], params['slow'], params['signal']
        macd, sigl, hist=calc_macd(closes, f, sl, sig)
        e=lambda i:hist[i] is not None and hist[i]>0 and hist[i-1] is not None and hist[i-1]<=0
        x=lambda i:hist[i] is not None and hist[i]<0 and hist[i-1] is not None and hist[i-1]>=0
    elif ind=='BB':
        p, std=params['period'], params['std']
        u, l=calc_bb(closes, p, std)
        e=lambda i:l[i] is not None and closes[i]<=l[i]
        x=lambda i:u[i] is not None and closes[i]>=u[i]
    elif ind=='KD':
        k_, d_=params['k'], params['d']
        kv, dv=calc_kd(highs, lows, closes, k_, d_)
        e=lambda i:kv[i] is not None and dv[i] is not None and kv[i]<20 and dv[i]<20
        x=lambda i:kv[i] is not None and dv[i] is not None and kv[i]>80 and dv[i]>80
    else: return None, None
    return e, x

# ========================================================================
# 加權指數市場方向偵測
# ========================================================================

def load_twii_regimes():
    twii_path=os.path.join(OUTPUT_DIR, "TWII_daily.json")
    if not os.path.exists(twii_path): return {}
    with open(twii_path, encoding='utf-8') as f:
        twii=json.load(f)
    dates=sorted(twii.keys()); closes=[twii[d] for d in dates]
    def ma(arr, p):
        if len(arr)<p: return [None]*len(arr)
        return [None if i<p-1 else sum(arr[i-p+1:i+1])/p for i in range(len(arr))]
    ma20=ma(closes, 20); ma60=ma(closes, 60)
    regimes={}
    for i in range(60, len(dates)):
        if ma20[i] is None or ma60[i] is None: regimes[dates[i]]='neutral'
        elif ma20[i]>ma60[i]*1.02: regimes[dates[i]]='bull'
        elif ma20[i]<ma60[i]*0.98: regimes[dates[i]]='bear'
        else: regimes[dates[i]]='neutral'
    return regimes

# ========================================================================
# 法人歷史
# ========================================================================

def load_all_inst_history():
    cache=os.path.join(OUTPUT_DIR, "inst_full_history.json")
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            return json.load(f)
    data=defaultdict(dict)
    files=sorted(
        [f for f in os.listdir(INST_DIR)
         if f.startswith("TWSE_3INSTI.") and f.endswith(".csv")],
        reverse=True)
    for fname in files:
        m=re.search(r'(\d{8})', fname)
        if not m: continue
        date_str=m.group(1)
        try:
            with open(os.path.join(INST_DIR, fname), encoding="utf-8-sig") as f:
                reader=csv.reader(f); next(reader); next(reader)
                for row in reader:
                    if not row or len(row)<18: continue
                    code=row[0].strip().strip("=").strip('"').strip()
                    if not code.isdigit() or len(code)!=4: continue
                    def n(s):
                        s=s.replace(",","").strip()
                        return int(s) if s and s not in ['-',''] else 0
                    data[code][date_str]={
                        "foreign_net": n(row[4]),
                        "inv_net":    n(row[10]),
                        "dealer_net": n(row[11]),
                        "total_net":  n(row[17]),
                    }
        except: continue
    result={code: dict(dates) for code, dates in data.items()}
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    return result

def compute_confidence(inst_data, date_str, lookback=5):
    if not inst_data: return 50
    dates_asc=sorted(inst_data.keys())
    idx=bisect.bisect_right(dates_asc, date_str)-1
    if idx<0: return 50
    window_dates=dates_asc[max(0, idx-lookback+1):idx+1]
    if not window_dates: return 50
    t_sum=sum(inst_data.get(d,{}).get('total_net',0) for d in window_dates)
    f_sum=sum(inst_data.get(d,{}).get('foreign_net',0) for d in window_dates)
    i_sum=sum(inst_data.get(d,{}).get('inv_net',0) for d in window_dates)
    score=50
    score+=max(-40, min(40, int(t_sum/500000)*4))
    score+=max(-20, min(20, int(f_sum/200000)*4))
    score+=max(-20, min(20, int(i_sum/50000)*5))
    return max(0, min(100, score))

def build_inst_signals(inst_history, code, all_price_dates, lookback=5):
    inst_data=inst_history.get(code, {})
    signals={}
    if not inst_data:
        return {d:{"confidence":50,"bullish":False,"bearish":False} for d in all_price_dates}
    inst_dates_asc=sorted(inst_data.keys())
    for cur_date in all_price_dates:
        idx=bisect.bisect_right(inst_dates_asc, cur_date)-1
        if idx<0:
            signals[cur_date]={"confidence":50,"bullish":False,"bearish":False}; continue
        window_dates=inst_dates_asc[max(0,idx-lookback+1):idx+1]
        t_sum=sum(inst_data.get(d,{}).get('total_net',0) for d in window_dates)
        conf=compute_confidence(inst_data, cur_date, lookback)
        signals[cur_date]={
            "confidence":conf,
            "total_net_5d":t_sum,
            "bullish":t_sum>0,
            "bearish":t_sum<0,
        }
    return signals

# ========================================================================
# 股票產業對照
# ========================================================================

def load_stock_industry():
    path=os.path.join(STOCK_DIR, "StockIndustry.json")
    if not os.path.exists(path): return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)

# ========================================================================
# 產業方向信號
# ========================================================================

def load_industry_signals():
    path = os.path.join(OUTPUT_DIR, "industry_signals_timeseries.json")
    if not os.path.exists(path): return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)

# ========================================================================
# 股價歷史
# ========================================================================

def load_history(code):
    path=os.path.join(HIST_DIR, code+'.json')
    if not os.path.exists(path): return []
    with open(path, encoding='utf-8') as f: raw=json.load(f)
    seen={}
    for p in raw:
        ds=p['date'][:10].replace('-','')
        seen[ds]={'date':ds,'close':p['close'],'high':p.get('high'),
                   'low':p.get('low'),'open':p.get('open'),'code':code}
    return list(seen.values())

# ========================================================================
# 核心回測引擎
# ========================================================================

def run_backtest(records, indicator, params,
                mode='BASELINE',
                inst_signals=None,
                regimes=None,
                industry_signals=None,
                stock_industry=None,
                lookback=5,
                stop_loss=5.0,
                take_profit=10.0):
    """
    三種模式：
      BASELINE        : 純技術指標
      FILTER_ONLY     : Level1 + Level2 (信心分門檻進場/出场)
      INDUSTRY_AWARE  : Level1 + Level2 + Level3 (加入產業方向確認)
    """
    if len(records)<60: return None
    closes=[r['close'] for r in records]
    highs=[r['high'] for r in records]
    lows=[r['low'] for r in records]
    dates=[r['date'] for r in records]
    code=records[0]['code']

    entry_cond, exit_cond=make_cond(indicator, params, closes, highs, lows)
    if entry_cond is None: return None

    trades=[]; pos=None
    pos_conf_entry=None; pos_ind_bullish=None

    for i in range(20, len(records)):
        price=closes[i]; cur_date=dates[i]
        sig=inst_signals.get(cur_date, {}) if inst_signals else {}
        conf=sig.get('confidence', 50)
        regime=regimes.get(cur_date, 'neutral') if regimes else 'neutral'
        code_industry=(stock_industry.get(code,'其他') if stock_industry else '其他')
        ind_sig=(industry_signals.get(cur_date, {}).get(code_industry, {}) if industry_signals else {})
        ind_bull=ind_sig.get('bullish', None)  # None=無資料, True=產業法人看多, False=看空
        ind_score=ind_sig.get('score', 50)

        # ---------- 進場門檻（Level 1 + 2 + 3） ----------
        def can_entry():
            if not entry_cond(i): return False
            if mode=='BASELINE': return True

            # Level 1: 空頭市場不進場
            if regime=='bear': return False

            # Level 2: 信心分數門檻
            if regime=='bull':   entry_thresh=40
            elif regime=='bear': entry_thresh=55
            else:                entry_thresh=50
            if conf <= entry_thresh: return False

            # Level 3: 產業方向
            # 邏輯：當大盤方向和產業方向衝突時，用產業方向輔助判斷
            # - 大盤bull + 產業bear：謹慎（可能輪動，技術訊號可能失真）
            # - 大盤neutral + 產業bull：加分（輪動到該產業）
            # - 大盤neutral + 產業bear：減分（該產業可能補跌）
            # - bear market時不做以下判斷（已在Level 1擋掉）
            if mode=='INDUSTRY_AWARE' and ind_bull is not None:
                if regime=='neutral' and ind_bull==False:
                    # 中性市場 + 產業走跌，提高進場門檻
                    if conf < 60: return False
                elif regime=='bull' and ind_bull==False:
                    # 多頭市場中該產業走跌，可能是輪動先兆，提高門檻
                    if conf < 55: return False

            return True

        # ---------- 出場決策 ----------
        def should_exit(ret):
            if ret<=-stop_loss: return True, '停損'
            if ret>=take_profit: return True, '停利'
            if not exit_cond(i): return False, None

            if mode=='BASELINE':
                return True, '訊號'

            if mode in ('FILTER_ONLY','INDUSTRY_AWARE'):
                # Level 3 trigger: 產業由多做空（不論大盤，立刻離場）
                # 這是「輪動警訊」：機構已集體撤離該產業
                if mode=='INDUSTRY_AWARE' and ind_bull is not None and pos_ind_bullish is not None:
                    if pos_ind_bullish==True and ind_bull==False:
                        return True, '產業轉空離場'

                # Level 2 trigger: 信心明顯下滑
                if pos_conf_entry is not None:
                    drop=pos_conf_entry-conf
                    if regime=='bull' and drop>25: return True, '信心明顯下滑'
                    if regime=='bear' and drop>15: return True, '信心明顯下滑'
                    if regime=='neutral' and drop>20: return True, '信心明顯下滑'

                # Level 2 trigger: 低信心
                if regime=='bear' and conf<50: return True, '空頭信心不足'
                if regime=='neutral' and conf<45: return True, '中性信心不足'

                # Level 3 trigger (FILTER_ONLY): 法人看空（不論原因）
                if mode=='FILTER_ONLY' and ind_bull==False: return True, '法人看空離場'

                # 多頭市場不輕易離場
                if regime=='bull': return False, None
                return True, '技術訊號'

            return True, '訊號'

        # ---------- 主迴圈 ----------
        if pos is None:
            if not can_entry(): continue
            pos={'ep':price,'ed':cur_date,'ei':i,
                 'conf_entry':conf,'ind_bull_entry':ind_bull,
                 'prev_conf':conf}
            pos_conf_entry=conf
            pos_ind_bullish=ind_bull
        else:
            ret=(price-pos['ep'])/pos['ep']*100
            do_exit, reason=should_exit(ret)
            if do_exit:
                trades.append({
                    'ed':pos['ed'],'ep':pos['ep'],
                    'xd':cur_date,'xp':price,
                    'ret':round(ret,2),
                    'reason':reason,
                    'h':i-pos['ei'],
                })
                pos=None

    if not trades: return None
    rets=[t['ret'] for t in trades]
    wins=[r for r in rets if r>0]; losses=[r for r in rets if r<=0]
    regimes_hit=defaultdict(int); reasons=defaultdict(int)
    for t in trades:
        regimes_hit[regimes.get(t['xd'],'unknown') if regimes else 'unknown']+=1
        reasons[t['reason']]+=1
    return {
        'total_return':    round(sum(rets),2),
        'win_rate':       round(len(wins)/len(rets)*100,1),
        'avg_return':     round(sum(rets)/len(rets),2),
        'avg_win':        round(sum(wins)/len(wins),2) if wins else 0,
        'avg_loss':       round(sum(losses)/len(losses),2) if losses else 0,
        'max_return':     round(max(rets),2),
        'num_trades':    len(rets),
        'num_wins':      len(wins),
        'num_losses':    len(losses),
        'avg_holding_days': round(sum(t['h'] for t in trades)/len(trades),1),
        'regimes': dict(regimes_hit),
        'reasons': dict(reasons),
        'trades': trades,
    }

# ========================================================================
# 策略池
# ========================================================================

STRATEGIES=[
    {"indicator":"MA_CROSS",  "params":{"fast":5,"slow":20}},
    {"indicator":"MA_CROSS",  "params":{"fast":10,"slow":60}},
    {"indicator":"RSI",        "params":{"period":14,"buy":30,"sell":70}},
    {"indicator":"RSI",        "params":{"period":6,"buy":30,"sell":70}},
    {"indicator":"MACD",       "params":{"fast":12,"slow":26,"signal":9}},
    {"indicator":"MACD",       "params":{"fast":6,"slow":13,"signal":5}},
    {"indicator":"BB",         "params":{"period":20,"std":2}},
    {"indicator":"KD",         "params":{"k":9,"d":3}},
]

# ========================================================================
# 主程式
# ========================================================================

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--stocks", nargs="*",
        default=["2330","2327","0050","3481","6770","3708","3035","2609",
                 "3005","5871","8422","2351","1734","2462","9958","9921"])
    args=parser.parse_args()

    print("="*65)
    print("回測引擎 v3 | BASELINE vs FILTER_ONLY vs INDUSTRY_AWARE")
    print("="*65)

    print("\n-- Step 1: 載入資料 --")
    inst_history=load_all_inst_history()
    regimes=load_twii_regimes()
    stock_industry=load_stock_industry()
    industry_signals=load_industry_signals()

    n_dates=len(next(iter(inst_history.values()))) if inst_history else 0
    print(f"  法人: {len(inst_history)} 支 x {n_dates} 天")
    print(f"  市場方向: {len(regimes)} 天 (bull={sum(1 for v in regimes.values() if v=='bull')} "
          f"bear={sum(1 for v in regimes.values() if v=='bear')} "
          f"neutral={sum(1 for v in regimes.values() if v=='neutral')})")
    print(f"  產業信號: {len(industry_signals)} 天 x {len(stock_industry)} 支")
    print(f"  股票產業對照: {len(stock_industry)} 支")

    names={}
    sl=os.path.join(STOCK_DIR,"StockList.csv")
    if os.path.exists(sl):
        with open(sl, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                names[row["股票代號"].strip()]=row["股票名稱"].strip()

    codes=args.stocks
    MODES=['BASELINE','FILTER_ONLY','INDUSTRY_AWARE']
    results={m:[] for m in MODES}

    print(f"\n-- Step 2: 跑回測 ({len(codes)} 檔 x {len(STRATEGIES)} 策略) --")

    ref_records=load_history(codes[0])
    if not ref_records: print(" 無法載入股價歷史"); return
    ref_dates=[r['date'] for r in ref_records]
    print(f"  回測區間: {ref_dates[0]} ~ {ref_dates[-1]} ({len(ref_dates)} 天)")

    for code in codes:
        records=load_history(code)
        if len(records)<60: continue
        dates=[r['date'] for r in records]
        inst_sig=build_inst_signals(inst_history, code, dates, lookback=5)

        for strat in STRATEGIES:
            ind=strat['indicator']; par=strat['params']
            for mode in MODES:
                r=run_backtest(records, ind, par, mode=mode,
                              inst_signals=inst_sig,
                              regimes=regimes,
                              industry_signals=industry_signals,
                              stock_industry=stock_industry)
                if r:
                    results[mode].append({
                        '股票代碼':code,'名稱':names.get(code,''),
                        '指標':ind,'參數':str(par),**r})
        print(f"  {code}")

    # -- 寫 CSV --
    fields=["股票代碼","名稱","指標","參數","total_return","win_rate",
            "avg_return","avg_win","avg_loss","max_return",
            "num_trades","num_wins","num_losses","avg_holding_days",
            "regimes","reasons"]

    for mode, rows in results.items():
        if not rows: continue
        clean=[{k:v for k,v in r.items() if k!='trades'} for r in rows]
        path=os.path.join(OUTPUT_DIR, f"backtest_v3_{mode}.csv")
        with open(path,"w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=fields)
            writer.writeheader();writer.writerows(clean)

    # -- 摘要 --
    print("\n"+"="*65)
    print("績效比較摘要")
    print("="*65)

    summary={}
    for mode, rows in results.items():
        if not rows: summary[mode]=None; continue
        tots=[r['total_return'] for r in rows]
        wins_r=[r['win_rate'] for r in rows]
        trades_n=[r['num_trades'] for r in rows]
        avg_rets=[r['avg_return'] for r in rows]
        summary[mode]={
            "avg_total_return": round(sum(tots)/len(tots),2),
            "avg_win_rate":    round(sum(wins_r)/len(wins_r),1),
            "avg_num_trades":  round(sum(trades_n)/len(trades_n),1),
            "avg_trade_return":round(sum(avg_rets)/len(avg_rets),2),
            "num_strategies":  len(rows),
        }
        print(f"\n【{mode}】（{len(rows)} 組）")
        print(f"  平均總報酬:    {summary[mode]['avg_total_return']:+.2f}%")
        print(f"  平均勝率:      {summary[mode]['avg_win_rate']:.1f}%")
        print(f"  平均交易次數:  {summary[mode]['avg_num_trades']:.1f} 次/檔")
        print(f"  平均單筆報酬:  {summary[mode]['avg_trade_return']:+.2f}%")

    # -- 配對 --
    print("\n-- 效果分析（配對）--")
    for other, label in [("FILTER_ONLY","FILTER_ONLY"),("INDUSTRY_AWARE","INDUSTRY_AWARE")]:
        base_map={f"{r['股票代碼']}|{r['指標']}|{r['參數']}":r for r in results["BASELINE"]}
        oth_map={f"{r['股票代碼']}|{r['指標']}|{r['參數']}":r for r in results[other]}
        common=set(base_map.keys())&set(oth_map.keys())
        if not common: continue
        better_tr=sum(1 for k in common if oth_map[k]['total_return']>base_map[k]['total_return'])
        avg_diff_tr=sum(oth_map[k]['total_return']-base_map[k]['total_return'] for k in common)/len(common)
        avg_diff_wr=sum(oth_map[k]['win_rate']-base_map[k]['win_rate'] for k in common)/len(common)
        avg_diff_nt=sum(oth_map[k]['num_trades']-base_map[k]['num_trades'] for k in common)/len(common)
        print(f"\n  {label} vs BASELINE（{len(common)} 配對）")
        print(f"    總報酬提升:  {better_tr}/{len(common)} ({better_tr/len(common)*100:.0f}%)")
        print(f"    平均總報酬差: {avg_diff_tr:+.2f}%")
        print(f"    平均勝率差:  {avg_diff_wr:+.1f}%")
        print(f"    平均交易次差: {avg_diff_nt:+.1f} 次")

    # -- TOP 10 --
    print("\n-- 各模式總報酬 TOP 5 --")
    for mode, rows in results.items():
        if not rows: continue
        top=sorted(rows, key=lambda x:x['total_return'], reverse=True)[:5]
        print(f"\n【{mode}】")
        for r in top:
            regs=r.get('regimes',{}); reg_str=','.join(f"{k}:{v}" for k,v in regs.items()) if regs else 'N/A'
            reas=r.get('reasons',{}); rea_str=','.join(f"{k}:{v}" for k,v in reas.items()) if reas else 'N/A'
            print(f"  {r['股票代碼']} {r['指標']} {r['參數']} "
                  f"TR {r['total_return']:+.2f}% WR {r['win_rate']:.0f}% "
                  f"均單 {r['avg_return']:+.2f}% N={r['num_trades']} [{reg_str}]")
            print(f"    出場: {rea_str}")

    print("\nDone!")
    return summary

if __name__=="__main__":
    main()
