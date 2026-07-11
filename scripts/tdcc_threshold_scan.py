#!/usr/bin/env python3
"""
TDCC 門檻掃描測試 — 不同 ratio threshold 對績效的影響
"""
import json, csv, os, re
from collections import defaultdict

import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from config import STOCK_DIR, HISTORY_DIR

HIST_DIR    = HISTORY_DIR

# ── 技術指標 ────────────────────────────────────────────
def calc_ma(closes, period):
    if len(closes) < period: return [None]*len(closes)
    return [None if i<period-1 else sum(closes[i-period+1:i+1])/period for i in range(len(closes))]

def calc_rsi(prices, period=14):
    if len(prices) < period+1: return [None]*len(prices)
    rsi=[None]*period
    deltas=[prices[i]-prices[i-1] for i in range(1,len(prices))]
    ag=sum(d for d in deltas[:period] if d>0)/period
    al=sum(-d for d in deltas[:period] if d<0)/period
    for i in range(period,len(deltas)+1):
        g=deltas[i-1] if deltas[i-1]>0 else 0
        l=-deltas[i-1] if deltas[i-1]<0 else 0
        ag=(ag*(period-1)+g)/period
        al=(al*(period-1)+l)/period
        rs=ag/al if al!=0 else 0
        rsi.append(100-(100/(1+rs)))
    return rsi

def calc_bb(closes,period=20,std_mult=2):
    ma=calc_ma(closes,period)
    u,l=[],[]
    for i in range(len(closes)):
        if ma[i] is None: u.append(None);l.append(None)
        else:
            recent=closes[i-period+1:i+1]
            std=(sum((c-ma[i])**2 for c in recent)/period)**0.5
            u.append(ma[i]+std_mult*std);l.append(ma[i]-std_mult*std)
    return u,l

def calc_kd(highs,lows,closes,k_period=9,d_period=3):
    n=len(closes)
    kv,dv=[None]*n,[None]*n
    for i in range(k_period-1,n):
        hh=max(highs[i-k_period+1:i+1]);ll=min(lows[i-k_period+1:i+1])
        kv[i]=50 if hh==ll else 100*(closes[i]-ll)/(hh-ll)
    for i in range(k_period+d_period-2,n):
        w=kv[i-d_period+1:i+1]
        dv[i]=None if None in w else sum(w)/d_period
    return kv,dv

def calc_ema(c,p):
    if len(c)<p: return [None]*len(c)
    k=2/(p+1)
    e=[None]*(p-1);e.append(sum(c[:p])/p)
    for i in range(p,len(c)): e.append(c[i]*k+e[-1]*(1-k))
    return e

def calc_macd(prices,fast=12,slow=26,signal=9):
    ef=calc_ema(prices,fast);es=calc_ema(prices,slow)
    macd=[None if ef[i] is None or es[i] is None else ef[i]-es[i] for i in range(len(prices))]
    sig=calc_ema([m if m is not None else 0 for m in macd],signal)
    for i in range(len(macd)):
        if macd[i] is None: sig[i]=None
    hist=[None if macd[i] is None or sig[i] is None else macd[i]-sig[i] for i in range(len(macd))]
    return macd,sig,hist

def make_cond(ind,params,closes,highs,lows):
    if ind=='MA_CROSS':
        f,s=params['fast'],params['slow']
        mf=calc_ma(closes,f);ms=calc_ma(closes,s)
        e=lambda i:(mf[i] and ms[i] and mf[i-1] and ms[i-1] and mf[i]>ms[i] and mf[i-1]<=ms[i-1])
        x=lambda i:(mf[i] and ms[i] and mf[i-1] and ms[i-1] and mf[i]<ms[i] and mf[i-1]>=ms[i-1])
    elif ind=='RSI':
        p=params['period'];b,sell=params.get('buy',30),params.get('sell',70)
        rsi=calc_rsi(closes,p)
        e=lambda i:rsi[i] is not None and rsi[i]<b
        x=lambda i:rsi[i] is not None and rsi[i]>sell
    elif ind=='MACD':
        f,sl,sig=params['fast'],params['slow'],params['signal']
        macd,sigl,hist=calc_macd(closes,f,sl,sig)
        e=lambda i:hist[i] is not None and hist[i]>0 and hist[i-1] is not None and hist[i-1]<=0
        x=lambda i:hist[i] is not None and hist[i]<0 and hist[i-1] is not None and hist[i-1]>=0
    elif ind=='BB':
        p,std=params['period'],params['std']
        u,l=calc_bb(closes,p,std)
        e=lambda i:l[i] is not None and closes[i]<=l[i]
        x=lambda i:u[i] is not None and closes[i]>=u[i]
    elif ind=='KD':
        k_,d_=params['k'],params['d']
        kv,dv=calc_kd(highs,lows,closes,k_,d_)
        e=lambda i:kv[i] is not None and dv[i] is not None and kv[i]<20 and dv[i]<20
        x=lambda i:kv[i] is not None and dv[i] is not None and kv[i]>80 and dv[i]>80
    else: return None,None
    return e,x

def backtest(records,ind,params,ratio_threshold=None,ratio_by_idx=None,stop=5,tp=10):
    if len(records)<60: return None
    closes=[r['close'] for r in records]
    highs=[r['high'] for r in records]
    lows=[r['low'] for r in records]
    e,x=make_cond(ind,params,closes,highs,lows)
    if e is None: return None
    trades=[];pos=None
    for i in range(20,len(records)):
        price=closes[i]
        if pos is None:
            if not e(i): continue
            if ratio_threshold is not None and ratio_by_idx is not None:
                rat=ratio_by_idx.get(i)
                if rat is None or rat<ratio_threshold: continue
            pos={'ep':price,'ed':records[i]['date'],'ei':i}
        else:
            ret=(price-pos['ep'])/pos['ep']*100
            if ret<=-stop:
                trades.append({'ret':round(ret,2),'r':'sl','h':i-pos['ei']});pos=None
            elif ret>=tp:
                trades.append({'ret':round(ret,2),'r':'tp','h':i-pos['ei']});pos=None
            elif x(i):
                trades.append({'ret':round(ret,2),'r':'sx','h':i-pos['ei']});pos=None
    if not trades: return None
    rets=[t['ret'] for t in trades]
    wins=[t for t in rets if t>0]
    return {
        'tr':round(sum(rets),2),
        'wr':round(len(wins)/len(rets)*100,1),
        'ar':round(sum(rets)/len(rets),2),
        'nt':len(rets),
        'trades':trades
    }

def load_history(code):
    path=os.path.join(HIST_DIR,code+'.json')
    if not os.path.exists(path): return []
    with open(path,encoding='utf-8') as f: raw=json.load(f)
    out=[]
    for p in raw:
        ds=p['date'][:10].replace('-','')
        out.append({'date':ds,'close':p['close'],'high':p.get('high'),'low':p.get('low'),'code':code})
    seen={}
    for r in out: seen[r['date']]=r
    return list(seen.values())

# ── TDCC ──────────────────────────────────────────────
def find_tdcc():
    files={}
    for f in os.listdir(STOCK_DIR):
        m=re.match(r'TDCC_OD_1-5\.(\d{8})\.csv$',f)
        if m: files[m.group(1)]=os.path.join(STOCK_DIR,f)
    return files

_tdcc_cache={}
def load_tdcc(path):
    if path in _tdcc_cache: return _tdcc_cache[path]
    d=defaultdict(dict)
    with open(path,encoding='utf-8-sig') as f:
        for row in csv.reader(f):
            if len(row)<5: continue
            code=row[1].strip();tier=row[2].strip()
            shares=int(row[4]) if row[4].strip().isdigit() else 0
            d[code][tier]=d[code].get(tier,0)+shares
    _tdcc_cache[path]=dict(d);return dict(d)

def get_tdcc_for(tdcc_files,date_str):
    ds=int(date_str)
    cands=[d for d in tdcc_files if int(d)<=ds]
    if not cands: return {}
    return load_tdcc(tdcc_files[max(cands)])

def calc_ratio(code,tdcc):
    if code not in tdcc: return None
    t=tdcc[code];t1=t.get('1',0);t17=t.get('17',0)
    return (t1/t17*100) if t17>0 else None

tdcc_files=find_tdcc()

# ── 主要測試 ──────────────────────────────────────────
stocks=['2330','2327','0050','3481','6770','3708','3035','2609','3005','5871','8422','2351','1734','2462','9958','9921']
strategies=[
    {'indicator':'RSI','params':{'period':6,'buy':30,'sell':70}},
    {'indicator':'RSI','params':{'period':14,'buy':30,'sell':70}},
    {'indicator':'KD', 'params':{'k':9,'d':3}},
    {'indicator':'MACD','params':{'fast':12,'slow':26,'signal':9}},
    {'indicator':'MA_CROSS','params':{'fast':5,'slow':20}},
]

thresholds=[0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0]
results_by_t={t:[] for t in thresholds}
results_base=[]

for code in stocks:
    records=load_history(code)
    if len(records)<60: continue
    # 建立 ratio_by_idx
    ratio_by_idx={}
    for i,r in enumerate(records):
        tdcc=get_tdcc_for(tdcc_files,r['date'])
        ratio_by_idx[i]=calc_ratio(code,tdcc)

    for strat in strategies:
        ind=strat['indicator'];par=strat['params']
        rb=backtest(records,ind,par)
        if rb: results_base.append({'code':code,'ind':ind,'par':str(par),**rb})
        for t in thresholds:
            rt=backtest(records,ind,par,ratio_threshold=t,ratio_by_idx=ratio_by_idx)
            if rt: results_by_t[t].append({'code':code,'ind':ind,'par':str(par),**rt})
    print(f"  {code} done ({len(records)} rows)")

# ── 摘要表格 ──────────────────────────────────────────
print()
print("="*72)
print(f"{'Threshold':>10}  {'N':>5}  {'Avg TR%':>10}  {'Avg WR%':>8}  {'Avg NT':>7}  {'Survive%':>9}")
print("-"*72)
base_n=len(results_base)
for t in thresholds:
    rows=results_by_t[t]
    if not rows: print(f"{t:>10.2f}      --");continue
    avg_tr=sum(r['tr'] for r in rows)/len(rows)
    avg_wr=sum(r['wr'] for r in rows)/len(rows)
    avg_nt=sum(r['nt'] for r in rows)/len(rows)
    survive=len(rows)/base_n*100 if base_n else 0
    print(f"{t:>10.3f}  {len(rows):>5}  {avg_tr:>+10.2f}  {avg_wr:>8.1f}  {avg_nt:>7.1f}  {survive:>8.1f}%")

print()
base_avg_tr=sum(r['tr'] for r in results_base)/len(results_base) if results_base else 0
base_avg_wr=sum(r['wr'] for r in results_base)/len(results_base) if results_base else 0
print(f"BASELINE (no filter): N={base_n}  avg TR={base_avg_tr:+.2f}%  avg WR={base_avg_wr:.1f}%")

# 最佳門檻
best_t=None;best_tr=-9999
for t in thresholds:
    rows=results_by_t[t]
    if rows:
        avg_tr=sum(r['tr'] for r in rows)/len(rows)
        if avg_tr>best_tr: best_tr=avg_tr;best_t=t
print(f"\nBest threshold: {best_t} (avg TR={best_tr:+.2f}%)")
