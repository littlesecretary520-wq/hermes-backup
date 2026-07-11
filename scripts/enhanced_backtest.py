#!/usr/bin/env python3
"""
enhanced_backtest.py v3 — 完整版
TWSE 三大法人歷史回測 + TDCC 靜態當週增強

策略對比：
  BASELINE      ：純技術指標
  INST_FILTER   ：技術指標 + 三大法人淨買超/賣超 當日過濾
  TDCC_STRUCT   ：技術指標 + 法人過濾 + TDCC 股權結構（當週可用時）
"""

import json, csv, os, glob, time, re
from collections import defaultdict

import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from config import STOCK_DIR, BACKTEST_DIR, INST_HISTORY, HISTORY_DIR, STOCK_LIST_CSV

INST_DIR    = STOCK_DIR / "三大法人買賣超日報"
HIST_DIR    = HISTORY_DIR
OUTPUT_DIR  = BACKTEST_DIR
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ═══════════════════════════════════════════════════════
# 技術指標
# ═══════════════════════════════════════════════════════

def calc_ma(closes, period):
    if len(closes) < period: return [None]*len(closes)
    return [None if i<period-1 else sum(closes[i-period+1:i+1])/period for i in range(len(closes))]

def calc_ema(c,p):
    if len(c)<p: return [None]*len(c)
    k=2/(p+1);e=[None]*(p-1);e.append(sum(c[:p])/p)
    for i in range(p,len(c)): e.append(c[i]*k+e[-1]*(1-k))
    return e

def calc_rsi(prices,period=14):
    if len(prices)<period+1: return [None]*len(prices)
    rsi=[None]*period
    deltas=[prices[i]-prices[i-1] for i in range(1,len(prices))]
    ag=sum(d for d in deltas[:period] if d>0)/period
    al=sum(-d for d in deltas[:period] if d<0)/period
    for i in range(period,len(deltas)+1):
        g=deltas[i-1] if deltas[i-1]>0 else 0
        l=-deltas[i-1] if deltas[i-1]<0 else 0
        ag=(ag*(period-1)+g)/period; al=(al*(period-1)+l)/period
        rs=ag/al if al!=0 else 0
        rsi.append(100-(100/(1+rs)))
    return rsi

def calc_macd(prices,fast=12,slow=26,signal=9):
    ef=calc_ema(prices,fast);es=calc_ema(prices,slow)
    macd=[None if ef[i] is None or es[i] is None else ef[i]-es[i] for i in range(len(prices))]
    sig=calc_ema([m if m is not None else 0 for m in macd],signal)
    for i in range(len(macd)):
        if macd[i] is None: sig[i]=None
    hist=[None if macd[i] is None or sig[i] is None else macd[i]-sig[i] for i in range(len(macd))]
    return macd,sig,hist

def calc_bb(closes,period=20,std_mult=2):
    ma=calc_ma(closes,period);u,l=[],[]
    for i in range(len(closes)):
        if ma[i] is None: u.append(None);l.append(None)
        else:
            recent=closes[i-period+1:i+1]
            std=(sum((c-ma[i])**2 for c in recent)/period)**0.5
            u.append(ma[i]+std_mult*std);l.append(ma[i]-std_mult*std)
    return u,l

def calc_kd(highs,lows,closes,k_period=9,d_period=3):
    n=len(closes);kv,dv=[None]*n,[None]*n
    for i in range(k_period-1,n):
        hh=max(highs[i-k_period+1:i+1]);ll=min(lows[i-k_period+1:i+1])
        kv[i]=50 if hh==ll else 100*(closes[i]-ll)/(hh-ll)
    for i in range(k_period+d_period-2,n):
        w=kv[i-d_period+1:i+1];dv[i]=None if None in w else sum(w)/d_period
    return kv,dv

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

# ═══════════════════════════════════════════════════════
# 三大法人歷史讀取器（TWSE 完整歷史）
# ═══════════════════════════════════════════════════════

def load_all_inst_history():
    """
    讀取所有 TWSE_3INSTI.*.csv，回傳 {股票代碼: {日期: {foreign_net, inv_net, total_net}}}
    完整覆蓋所有有法人資料的日期
    """
    cache_path = os.path.join(OUTPUT_DIR, "inst_full_history.json")
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            print(f"  📂 使用法人歷史快取（{os.path.getsize(cache_path)//1024}KB）")
            return json.load(f)

    files = sorted(
        [f for f in os.listdir(INST_DIR) if f.startswith("TWSE_3INSTI.") and f.endswith(".csv")],
        reverse=True
    )
    print(f"  📂 讀取 {len(files)} 個 TWSE 法人歷史檔...")
    data = defaultdict(dict)

    for fname in files:
        m = re.search(r'(\d{8})', fname)
        if not m: continue
        date_str = m.group(1)
        fpath = os.path.join(INST_DIR, fname)
        try:
            with open(fpath, encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                next(reader); next(reader)
                for row in reader:
                    if not row or len(row) < 18: continue
                    code = row[0].strip().strip("=").strip('"').strip()
                    if not code.isdigit() or len(code) != 4: continue
                    def n(s):
                        s=s.replace(",","").strip()
                        return int(s) if s and s not in ['-',''] else 0
                    foreign = n(row[4])    # 外陸資（不含自營商）
                    inv     = n(row[10])   # 投信
                    dealer  = n(row[11])   # 自營商
                    total   = n(row[17])   # 三大法人合計
                    data[code][date_str] = {
                        "foreign_net": foreign,
                        "inv_net":     inv,
                        "dealer_net":  dealer,
                        "total_net":   total,
                    }
        except Exception as e:
            print(f"    ⚠️  {fname}: {e}")
            continue

    # 擴展 date 到完整價格歷史的日期（用前一營業日對應）
    # 建立 code→所有有資料的日期集合
    result = {code: dict(dates) for code, dates in data.items()}
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    print(f"  ✅ 法人歷史快取已寫入（{len(result)} 支股票）")
    return result

# ═══════════════════════════════════════════════════════
# TDCC 讀取器（當週靜態結構）
# ═══════════════════════════════════════════════════════

def find_tdcc_files():
    files={}
    for f in os.listdir(STOCK_DIR):
        m=re.match(r'TDCC_OD_1-5\.(\d{8})\.csv',f)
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

def get_tdcc_nearest(tdcc_files, date_str):
    """取得 <= date_str 的最近 TDCC 檔"""
    ds=int(date_str)
    cands=[d for d in tdcc_files if int(d)<=ds]
    if not cands: return {}
    return load_tdcc(tdcc_files[max(cands)])

def calc_ratio(code, tdcc):
    if code not in tdcc: return None
    t=tdcc[code];t1=t.get('1',0);t17=t.get('17',0)
    return (t1/t17*100) if t17>0 else None

# ═══════════════════════════════════════════════════════
# 法人信號建構（滑動窗口，N日累計）
# ═══════════════════════════════════════════════════════

def build_inst_signals_rolling(inst_history, code, all_price_dates, lookback=5):
    """
    滾動窗口法人信號：對每個價格日期，往前湊 lookback 個有法人資料的交易日
    完全不依賴日期直接匹配，適合法人歷史與股價歷史交易日不完全對齊的情況
    """
    inst_data = inst_history.get(code, {})  # {date_str: {total_net, ...}}
    if not inst_data:
        return {d: {"inst_signal": "neutral", "foreign_net_5d": 0, "inv_net_5d": 0, "total_net_5d": 0}
                for d in all_price_dates}

    # 建立法人日期的有序列表（由新到舊）
    inst_dates_sorted = sorted(inst_data.keys(), reverse=True)

    # 對每個價格日期，找前一個營業日在法人資料中的位置
    # 用二分法加速：inst_dates_sorted 是遞減的
    signals = {}
    import bisect
    # 轉為遞增供二分用
    inst_dates_asc = sorted(inst_dates_sorted)

    for cur_date in all_price_dates:
        # 找 cur_date 在 inst_dates_asc 中的位置（第一個 >= cur_date）
        idx = bisect.bisect_right(inst_dates_asc, cur_date) - 1
        if idx < 0:
            signals[cur_date] = {"inst_signal": "neutral",
                                  "foreign_net_5d": 0, "inv_net_5d": 0, "total_net_5d": 0}
            continue

        # 從 idx 往前取 lookback 個
        window_dates = inst_dates_asc[max(0, idx-lookback+1):idx+1]
        f_sum = sum(inst_data.get(d, {}).get("foreign_net", 0) for d in window_dates)
        i_sum = sum(inst_data.get(d, {}).get("inv_net", 0) for d in window_dates)
        t_sum = sum(inst_data.get(d, {}).get("total_net", 0) for d in window_dates)

        if t_sum > 0:
            sig = "bullish"
        elif t_sum < 0:
            sig = "bearish"
        else:
            sig = "neutral"

        signals[cur_date] = {
            "inst_signal": sig,
            "foreign_net_5d": f_sum,
            "inv_net_5d": i_sum,
            "total_net_5d": t_sum,
        }
    return signals

# ═══════════════════════════════════════════════════════
# 股價歷史
# ═══════════════════════════════════════════════════════

def load_history(code):
    path=os.path.join(HIST_DIR,code+'.json')
    if not os.path.exists(path): return []
    with open(path,encoding='utf-8') as f: raw=json.load(f)
    out=[]
    for p in raw:
        ds=p['date'][:10].replace('-','')
        out.append({'date':ds,'close':p['close'],'high':p.get('high'),'low':p.get('low'),'open':p.get('open'),'code':code})
    seen={}
    for r in out: seen[r['date']]=r
    return list(seen.values())

# ═══════════════════════════════════════════════════════
# 核心回測引擎
# ═══════════════════════════════════════════════════════

def run_backtest(records, indicator, params,
                inst_signals=None,        # {date: {inst_signal, ...}}
                tdcc_files=None,           # {yyyymmdd: path}
                use_inst=False,            # 開啟法人過濾
                use_tdcc=False,            # 開啟 TDCC 結構過濾
                inst_require_bullish=True, # 進場時要求法人看多
                stop_loss=5, take_profit=10):
    if len(records)<60: return None
    closes=[r['close'] for r in records]
    highs=[r['high'] for r in records]
    lows=[r['low'] for r in records]
    dates=[r['date'] for r in records]

    entry_cond, exit_cond = make_cond(indicator, params, closes, highs, lows)
    if entry_cond is None: return None

    trades=[];pos=None

    # TDCC 追蹤（每週更新一次）
    cur_tdcc=None; cur_week=None

    for i in range(20, len(records)):
        price=closes[i]; cur_date=dates[i]

        # 法人信號
        inst = inst_signals.get(cur_date, {}) if inst_signals else {}
        inst_sig = inst.get("inst_signal", "neutral")

        # TDCC 每週更新
        if tdcc_files:
            wk = cur_date[:6]  # YYYYMM
            if wk != cur_week:
                cur_tdcc = get_tdcc_nearest(tdcc_files, cur_date)
                cur_week = wk

        if pos is None:
            # ── 進場 ──
            if not entry_cond(i): continue

            # 法人過濾
            if use_inst and inst_require_bullish:
                if inst_sig != "bullish": continue

            # TDCC 結構過濾
            if use_tdcc and cur_tdcc is not None:
                code=records[i]['code']
                ratio=calc_ratio(code, cur_tdcc)
                if ratio is None or ratio < 0.3: continue

            pos={'ep':price,'ed':cur_date,'ei':i}
        else:
            # ── 出場 ──
            ret=(price-pos['ep'])/pos['ep']*100
            if ret<=-stop_loss:
                trades.append({'ed':pos['ed'],'ep':pos['ep'],'xd':cur_date,'xp':price,
                               'ret':round(ret,2),'reason':'停損','h':i-pos['ei']});pos=None
            elif ret>=take_profit:
                trades.append({'ed':pos['ed'],'ep':pos['ep'],'xd':cur_date,'xp':price,
                               'ret':round(ret,2),'reason':'停利','h':i-pos['ei']});pos=None
            elif exit_cond(i):
                # 出場也用法人過濾（看不對就續抱）
                if use_inst and inst_sig == "bearish": continue
                trades.append({'ed':pos['ed'],'ep':pos['ep'],'xd':cur_date,'xp':price,
                               'ret':round(ret,2),'reason':'訊號','h':i-pos['ei']});pos=None

    if not trades: return None
    rets=[t['ret'] for t in trades]
    wins=[r for r in rets if r>0]
    losses=[r for r in rets if r<=0]
    return {
        'total_return':    round(sum(rets),2),
        'win_rate':        round(len(wins)/len(rets)*100,1),
        'avg_return':       round(sum(rets)/len(rets),2),
        'avg_win':         round(sum(wins)/len(wins),2) if wins else 0,
        'avg_loss':        round(sum(losses)/len(losses),2) if losses else 0,
        'max_return':      round(max(rets),2),
        'min_return':      round(min(rets),2),
        'num_trades':      len(rets),
        'num_wins':        len(wins),
        'num_losses':      len(losses),
        'avg_holding_days':round(sum(t['h'] for t in trades)/len(trades),1),
        'trades':          trades,
    }

# ═══════════════════════════════════════════════════════
# 策略池
# ═══════════════════════════════════════════════════════

STRATEGIES = [
    {"indicator":"MA_CROSS","params":{"fast":5,"slow":20}},
    {"indicator":"MA_CROSS","params":{"fast":10,"slow":20}},
    {"indicator":"MA_CROSS","params":{"fast":5,"slow":60}},
    {"indicator":"MA_CROSS","params":{"fast":10,"slow":60}},
    {"indicator":"RSI",     "params":{"period":14,"buy":30,"sell":70}},
    {"indicator":"RSI",     "params":{"period":14,"buy":25,"sell":75}},
    {"indicator":"RSI",     "params":{"period":6,"buy":30,"sell":70}},
    {"indicator":"RSI",     "params":{"period":9,"buy":30,"sell":70}},
    {"indicator":"MACD",    "params":{"fast":12,"slow":26,"signal":9}},
    {"indicator":"MACD",    "params":{"fast":6,"slow":13,"signal":5}},
    {"indicator":"MACD",    "params":{"fast":19,"slow":39,"signal":9}},
    {"indicator":"BB",       "params":{"period":20,"std":2}},
    {"indicator":"BB",       "params":{"period":20,"std":2.5}},
    {"indicator":"BB",       "params":{"period":10,"std":2}},
    {"indicator":"KD",       "params":{"k":9,"d":3}},
    {"indicator":"KD",       "params":{"k":5,"d":3}},
    {"indicator":"KD",       "params":{"k":14,"d":3}},
]

# ═══════════════════════════════════════════════════════
# 主程式
# ═══════════════════════════════════════════════════════

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--stocks",nargs="*",
        default=["2330","2327","0050","3481","6770","3708","3035","2609",
                 "3005","5871","8422","2351","1734","2462","9958","9921"])
    args=parser.parse_args()

    print("="*65)
    print("📊 台股增強回測｜BASELINE vs INST_FILTER vs INST+TDCC")
    print("="*65)

    # 1. 載入法人歷史
    print("\n── Step 1：載入三大法人歷史 ──")
    inst_history = load_all_inst_history()
    n_inst_stocks = len(inst_history)
    n_inst_dates  = len(next(iter(inst_history.values()))) if inst_history else 0
    print(f"  法人歷史：{n_inst_stocks} 支股票，約 {n_inst_dates} 個日期覆蓋")

    # 2. TDCC 檔案索引
    print("\n── Step 2：建立 TDCC 索引 ──")
    tdcc_files = find_tdcc_files()
    tdcc_dates = sorted(tdcc_files.keys())
    print(f"  TDCC：{len(tdcc_files)} 週檔案（{tdcc_dates[0]}~{tdcc_dates[-1]}）")

    # 3. 股票名稱
    sl_path = STOCK_LIST_CSV
    names={}
    if os.path.exists(sl_path):
        with open(sl_path,encoding="utf-8") as f:
            for row in csv.DictReader(f):
                names[row["股票代號"].strip()]=row["股票名稱"].strip()

    codes=args.stocks
    results={"BASELINE":[],"INST_FILTER":[],"INST+TDCC":[]}

    print(f"\n── Step 3：跑回測（{len(codes)} 檔 × {len(STRATEGIES)} 策略）──")

    for code in codes:
        records=load_history(code)
        if len(records)<60:
            print(f"  ⏭  {code}: 只有 {len(records)} 筆");continue

        dates=[r['date'] for r in records]

        # 建立法人信號（滾動窗口，自動對齊交易日）
        inst_signals = build_inst_signals_rolling(inst_history, code, dates, lookback=5)

        # 統計法人覆蓋率（有效信號 = 非 neutral）
        covered=sum(1 for d in dates if inst_signals.get(d,{}).get('inst_signal')!='neutral')
        coverage=covered/len(dates)*100 if dates else 0

        for strat in STRATEGIES:
            ind=strat['indicator'];par=strat['params']

            # BASELINE
            r=run_backtest(records,ind,par,use_inst=False)
            if r: results["BASELINE"].append({'股票代碼':code,'名稱':names.get(code,''),
                                              '指標':ind,'參數':str(par),**r})

            # INST_FILTER（法人看多才進場，看空可續抱或提前出）
            r2=run_backtest(records,ind,par,
                           inst_signals=inst_signals,
                           use_inst=True,inst_require_bullish=True)
            if r2: results["INST_FILTER"].append({'股票代碼':code,'名稱':names.get(code,''),
                                                   '指標':ind,'參數':str(par),**r2})

            # INST+TDCC（再加 TDCC 結構門檻）
            r3=run_backtest(records,ind,par,
                           inst_signals=inst_signals,
                           tdcc_files=tdcc_files,
                           use_inst=True,use_tdcc=True)
            if r3: results["INST+TDCC"].append({'股票代碼':code,'名稱':names.get(code,''),
                                                 '指標':ind,'參數':str(par),**r3})

        print(f"  ✅ {code} 完成（{len(records)}筆，法 人覆蓋率 {coverage:.0f}%）")

    # ── 4. 寫 CSV ───────────────────────────────────
    print("\n── Step 4：寫出結果 ──")
    fields=["股票代碼","名稱","指標","參數","total_return","win_rate",
            "avg_return","avg_win","avg_loss","max_return","min_return",
            "num_trades","num_wins","num_losses","avg_holding_days"]

    for mode,rows in results.items():
        if not rows: continue
        clean=[{k:v for k,v in r.items() if k!='trades'} for r in rows]
        path=os.path.join(OUTPUT_DIR,f"backtest_{mode}.csv")
        with open(path,"w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=fields)
            writer.writeheader();writer.writerows(clean)
        print(f"  ✅ {mode}: {len(rows)} 筆記錄 → {path}")

    # ── 5. 統計摘要 ─────────────────────────────────
    print("\n"+"="*65)
    print("📈 績效比較摘要")
    print("="*65)

    summary={}
    for mode,rows in results.items():
        if not rows: summary[mode]=None; continue
        tots=[r['total_return'] for r in rows]
        wins_r=[r['win_rate'] for r in rows]
        trades_n=[r['num_trades'] for r in rows]
        avg_rets=[r['avg_return'] for r in rows]
        avg_w=[r['avg_win'] for r in rows]
        avg_l=[r['avg_loss'] for r in rows]
        max_rets=[r['max_return'] for r in rows]
        summary[mode]={
            "avg_total_return":round(sum(tots)/len(tots),2),
            "avg_win_rate":round(sum(wins_r)/len(wins_r),1),
            "avg_num_trades":round(sum(trades_n)/len(trades_n),1),
            "avg_trade_return":round(sum(avg_rets)/len(avg_rets),2),
            "avg_win_size":round(sum(avg_w)/len(avg_w),2),
            "avg_loss_size":round(sum(avg_l)/len(avg_l),2),
            "avg_max_return":round(sum(max_rets)/len(max_rets),2),
            "num_strategies":len(rows),
        }

    for mode,s in summary.items():
        if not s: continue
        print(f"\n【{mode}】（{s['num_strategies']} 組）")
        print(f"  平均總報酬：   {s['avg_total_return']:+.2f}%")
        print(f"  平均勝率：    {s['avg_win_rate']:.1f}%")
        print(f"  平均交易次數： {s['avg_num_trades']:.1f} 次/檔")
        print(f"  平均單筆報酬： {s['avg_trade_return']:+.2f}%")
        print(f"  平均獲利單：   {s['avg_win_size']:+.2f}%")
        print(f"  平均虧損單：   {s['avg_loss_size']:+.2f}%")
        print(f"  平均最大單筆： {s['avg_max_return']:+.2f}%")

    # ── 6. 配對比較 ────────────────────────────────
    print("\n── 效果分析（配對）──")
    for enhanced, label in [("INST_FILTER","INST_FILTER"),("INST+TDCC","INST+TDCC")]:
        base_map={f"{r['股票代碼']}|{r['指標']}|{r['參數']}":r for r in results["BASELINE"]}
        enh_map ={f"{r['股票代碼']}|{r['指標']}|{r['參數']}":r for r in results[enhanced]}
        common=set(base_map.keys())&set(enh_map.keys())
        if not common: continue
        better_ret =sum(1 for k in common if enh_map[k]['total_return']>base_map[k]['total_return'])
        better_wr  =sum(1 for k in common if enh_map[k]['win_rate']>base_map[k]['win_rate'])
        fewer_t    =sum(1 for k in common if enh_map[k]['num_trades']<base_map[k]['num_trades'])
        avg_diff_tr=sum(enh_map[k]['total_return']-base_map[k]['total_return'] for k in common)/len(common)
        avg_diff_wr=sum(enh_map[k]['win_rate']-base_map[k]['win_rate'] for k in common)/len(common)
        avg_diff_nt=sum(enh_map[k]['num_trades']-base_map[k]['num_trades'] for k in common)/len(common)
        print(f"\n  {label} vs BASELINE（{len(common)} 配對）")
        print(f"    總報酬提升：  {better_ret}/{len(common)} ({better_ret/len(common)*100:.0f}%）")
        print(f"    勝率提升：    {better_wr}/{len(common)} ({better_wr/len(common)*100:.0f}%）")
        print(f"    交易次數減少：{fewer_t}/{len(common)} ({fewer_t/len(common)*100:.0f}%）")
        print(f"    平均總報酬差值：{avg_diff_tr:+.2f}%")
        print(f"    平均勝率差值：  {avg_diff_wr:+.1f}%")
        print(f"    平均交易次差值：{avg_diff_nt:+.1f} 次")

    # ── 7. TOP 10 ─────────────────────────────────
    print("\n── 各模式總報酬 TOP 5 ──")
    for mode,rows in results.items():
        if not rows: continue
        top=sorted(rows,key=lambda x:x['total_return'],reverse=True)[:5]
        print(f"\n【{mode}】")
        for r in top:
            print(f"  {r['股票代碼']} {r['指標']} {r['參數']} "
                  f"→ TR {r['total_return']:+.2f}%  WR {r['win_rate']:.0f}%  "
                  f"均單 {r['avg_return']:+.2f}%  N={r['num_trades']}")

    # ── 8. 當日法人現況 ────────────────────────────
    print("\n── 當日三大法人現況（近期資料）──")
    latest_inst_file = sorted([f for f in os.listdir(INST_DIR) if f.startswith("TWSE_3INSTI.")],
                               reverse=True)[0]
    m = re.search(r'(\d{8})', latest_inst_file)
    latest_date = m.group(1) if m else "N/A"
    latest_path = os.path.join(INST_DIR, latest_inst_file)

    latest_inst={}
    with open(latest_path,encoding="utf-8-sig") as f:
        reader=csv.reader(f);next(reader);next(reader)
        for row in reader:
            if not row or len(row)<18: continue
            code=row[0].strip().strip("=").strip('"').strip()
            if not code.isdigit() or len(code)!=4: continue
            def n(s):
                s=s.replace(",","").strip()
                return int(s) if s and s not in ['-',''] else 0
            latest_inst[code]={
                "foreign_net":n(row[4]),
                "inv_net":n(row[10]),
                "total_net":n(row[17]),
            }

    print(f"  資料日期：{latest_date}｜{len(latest_inst)} 支股票\n")
    inst_summary=[]
    for code in codes:
        d=latest_inst.get(code,{})
        if not d: continue
        inst_summary.append({
            "code":code,"name":names.get(code,""),
            "foreign_w":round(d["foreign_net"]/1000,1),
            "inv_w":round(d["inv_net"]/1000,1),
            "total_w":round(d["total_net"]/1000,1),
        })
    top_f=sorted(inst_summary,key=lambda x:x["foreign_w"],reverse=True)[:5]
    top_i=sorted(inst_summary,key=lambda x:x["inv_w"],reverse=True)[:5]
    top_t=sorted(inst_summary,key=lambda x:x["total_w"],reverse=True)[:5]
    print("  外資買超 TOP5（萬股）：")
    for s in top_f: print(f"    {s['code']} {s['name']:<8} {s['foreign_w']:>+10.1f}")
    print("  投信買超 TOP5（萬股）：")
    for s in top_i: print(f"    {s['code']} {s['name']:<8} {s['inv_w']:>+10.1f}")
    print("  三大法人合計 TOP5（萬股）：")
    for s in top_t: print(f"    {s['code']} {s['name']:<8} {s['total_w']:>+10.1f}")

    # ── 9. TDCC 當週結構 ───────────────────────────
    print("\n── 當週 TDCC 股權結構（分級1/分級17 比值）──")
    if tdcc_files:
        latest_tdcc_path = tdcc_files[sorted(tdcc_files.keys())[-1]]
        latest_tdcc = load_tdcc(latest_tdcc_path)
        ratios=[]
        for code in codes:
            r=calc_ratio(code,latest_tdcc)
            if r is not None:
                ratios.append({"code":code,"name":names.get(code,""),"ratio":r})
        top_r=sorted(ratios,key=lambda x:x["ratio"],reverse=True)[:5]
        print(f"  最新 TDCC：{sorted(tdcc_files.keys())[-1]}")
        for s in top_r:
            print(f"    {s['code']} {s['name']:<8} 主力/散戶比 {s['ratio']:.3f}%")

    print("\n✅ 增強回測完成！")
    return summary

if __name__=="__main__":
    main()
