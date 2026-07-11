#!/usr/bin/env python3
"""surge_pick_report.py — 起漲點偵測報告（修復版）"""
import json, urllib.request, datetime, subprocess, time

# ── 抓週線 ──
time.sleep(1)
url = 'https://query1.finance.yahoo.com/v8/finance/chart/8358.TWO?interval=1wk&range=52wk'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req, timeout=15) as resp:
    wdata = json.loads(resp.read().decode('utf-8'))
wr  = wdata['chart']['result'][0]
wts = wr['timestamp']
wq  = wr['indicators']['quote'][0]
w_rows = [(datetime.datetime.fromtimestamp(wts[i]).strftime('%Y-%m-%d'),
           wq['open'][i], wq['high'][i], wq['low'][i], wq['close'][i], wq['volume'][i])
          for i in range(len(wts)) if wq['close'][i] is not None and wq['volume'][i] is not None]

closes_w = [r[4] for r in w_rows]
vols_w   = [r[5] for r in w_rows]

def ma(s, n):
    if len(s) < n: return None
    return sum(s[-n:]) / n

vol_ma20 = ma(vols_w, 20)
ma20_w   = ma(closes_w, 20)

price    = closes_w[-1]
vol_today = vols_w[-1]
vol_ratio = vol_today / vol_ma20 if vol_ma20 else 0

# 近4週爆量週數
consec_vol = 0
if vol_ma20:
    for r in w_rows[-4:]:
        if r[5] > vol_ma20 * 3:
            consec_vol += 1

# 週漲幅
last = w_rows[-1]; prev = w_rows[-2]
chg_w = (last[4] - prev[4]) / prev[4] * 100
breakout     = (price > ma20_w) and (chg_w > 8)
breakout_strong = chg_w > 15

# 壓縮形態（近8週）
lookback = min(8, len(w_rows))
recent = w_rows[-lookback:]
recent_h = [r[2] for r in recent]
recent_l = [r[3] for r in recent]
recent_c = [r[4] for r in recent]
rng = max(recent_h) - min(recent_l)
avg_p = sum(recent_c) / len(recent_c)
range_pct = (rng / avg_p * 100) if avg_p else 100
above_ma = all((c > ma20_w) for c in recent_c) if ma20_w else False

# ── 新聞 ──
time.sleep(1)
try:
    rr = subprocess.run(['ddgs','text','-q','8358 銅箔 AI 伺服器','-m','3','-t','w'],
        capture_output=True, text=True, timeout=15)
    news_ok = (rr.returncode == 0 and len(rr.stdout.strip()) > 50)
    news_txt = rr.stdout.strip()[:400] if news_ok else ''
except:
    news_ok = False; news_txt = ''

# ── FinMind ──
time.sleep(1)
today_s = datetime.date.today().strftime('%Y-%m-%d')
start_s = (datetime.date.today() - datetime.timedelta(days=5)).strftime('%Y-%m-%d')
url2 = ('https://api.finmindtrade.com/api/v4/data'
        '?dataset=TaiwanStockInstitutionalInvestorsBuySell'
        '&data_id=8358&start_date=' + start_s + '&end_date=' + today_s)
with urllib.request.urlopen(url2, timeout=10) as resp:
    fdata = json.loads(resp.read().decode('utf-8'))
by_date = {}
for r in fdata['data']:
    d = r['date']
    net = int(r['buy']) - int(r['sell'])
    n = r['name']
    if d not in by_date:
        by_date[d] = {'foreign': 0, 'inv': 0, 'dealer': 0}
    if 'Foreign' in n and 'Dealer' not in n:
        by_date[d]['foreign'] += net
    elif 'Investment' in n:
        by_date[d]['inv'] += net
    elif n == 'Dealer_self':
        by_date[d]['dealer'] += net
finmind = sorted(by_date.items(), reverse=True)

# ── 總分 ──
score = 0
if vol_ratio > 5:  score += 20
if breakout:        score += 20
if consec_vol >= 3: score += 15
if range_pct < 20 and above_ma: score += 15
if range_pct < 12: score += 10
if news_ok:        score += 10
for d, v in finmind[:3]:
    if v['foreign'] + v['inv'] + v['dealer'] <= 0:
        break
else:
    score += 10  # 近3日全數買超

# ── 輸出報告 ──
SEP = '=' * 65
print(SEP)
print('起漲點偵測報告  8358  (' + today_s + ')')
print(SEP)
print()
print('【目前價格資訊】')
print('  目前週收盤: ' + str(round(price, 2)))
print('  20週均線  : ' + (str(round(ma20_w, 2)) if ma20_w else 'N/A'))
dist_ma = ((price - ma20_w) / ma20_w * 100) if ma20_w else 0
print('  距MA20    : ' + ('+' if dist_ma >= 0 else '') + str(round(dist_ma, 2)) + '%')
print('  週成交量  : ' + str(int(vol_today)) + '  股')
print('  20週均量  : ' + (str(int(vol_ma20)) if vol_ma20 else 'N/A'))
print('  量比      : ' + str(round(vol_ratio, 2)) + 'x')
print()
print('── 七維度起漲訊號評估 ──')
print()
print('① 量能異變（倍數 20週均量）')
print('  倍數: ' + str(round(vol_ratio, 1)) + 'x')
print('  近4週連續高量週: ' + str(consec_vol) + ' 週')
if vol_ratio > 10 and consec_vol >= 3:
    lv = '🔥🔥🔥 很強'
elif vol_ratio > 5:
    lv = '🔥🔥  強'
elif vol_ratio > 3:
    lv = '⚠️  注意'
else:
    lv = '普通'
print('  → ' + lv)
print('  (8358對照: 起漲前均量12M，爆發週212M=18x)')
print()
print('② 價格突破（週漲幅 + 站上MA20）')
print('  週漲幅: ' + ('+' if chg_w >= 0 else '') + str(round(chg_w, 1)) + '%')
print('  站上MA20: ' + ('是' if price > ma20_w else '否'))
if breakout_strong:
    lv2 = '🔥🔥🔥 很強 (>15%)'
elif breakout:
    lv2 = '🔥🔥 強 (>8%突破)'
else:
    lv2 = '普通'
print('  → ' + lv2)
print('  (8358對照: Jul07(+27%) Jul14(+15%) Jul21(+17%) Jul28(+22%))')
print()
print('③ 法人連續買超（FinMind，近5日）')
all_pos = True
for d, v in finmind[:5]:
    total = v['foreign'] + v['inv'] + v['dealer']
    mark = '🟢' if total > 0 else '🔴'
    print('  ' + str(d) + '  外資:' + str(v['foreign']) + '  投信:' + str(v['inv']) + '  自營:' + str(v['dealer']) + '  合計:' + str(total) + ' ' + mark)
    if total <= 0:
        all_pos = False
if all_pos and len(finmind) >= 3:
    lv3 = '🔥🔥🔥 全數買超'
elif any(v['foreign'] + v['inv'] + v['dealer'] > 0 for d, v in finmind[:3]):
    lv3 = '🔥 部分日買超'
else:
    lv3 = '⚠️ 偏賣或無資料'
print('  → ' + lv3)
print()
print('④ 型態壓縮（近' + str(lookback) + '週整理形態）')
print('  價格範圍: ' + str(round(range_pct, 1)) + '%（<12%=很緊湊，<20%=正常整理）')
print('  股價在MA20上: ' + ('是 ✅' if above_ma else '否'))
if range_pct < 12 and above_ma:
    lv4 = '🔥🔥🔥 很強（旗形/三角收斂完成）'
elif range_pct < 20:
    lv4 = '🔥🔥 型態收斂中'
else:
    lv4 = '普通（無明顯壓縮整理）'
print('  → ' + lv4)
print('  (8358對照: 2025/06 在54-58整理6週，範圍7.4%，之後直接噴出)')
print()
print('⑤ 新聞催化劑')
if news_ok:
    print('  → 🔥 有相關新聞')
    for line in news_txt.split('\n')[:3]:
        if line.strip():
            print('  ' + line.strip()[:120])
else:
    print('  → ⚠️ 近週無明顯產業新聞')
print()
print('── 總分評估 ──')
print('  總分: ' + str(score) + '/100')
if score >= 70:
    grade = 'A 🟢 很強進場點（同時滿足多項條件）'
elif score >= 45:
    grade = 'B 🟡 關注中（滿足部分條件，可分批試單）'
elif score >= 25:
    grade = 'C ⚠️ 觀望（未達進場條件）'
else:
    grade = 'D 🔴 未達進場條件'
print('  等級: ' + grade)
print()
print('── 操作建議 ──')
if score >= 70:
    print('  🟢 積極進場區')
    print('  - 設 MA20 為停損價')
    print('  - 跌破 MA20 全數退出')
elif score >= 45:
    print('  🟡 關注區：等待價格回測 MA20 時進場')
else:
    print('  🔴 觀望區：持續追蹤，等待下一次整理結束')
print()
print('── 8358 個案學習：起漲完整軌跡 ──')
print('  2024/07~2025/06: 底部整理期（52→58元）')
print('    - MA20 走平，成交量低迷（3-15M/週）')
print('    - 價格在 MA20 上下來回，無明顯趨勢')
print()
print('  2025/06/30: 第一進場訊號')
print('    - MA20=57，當週收72（+27%），成交量212M（18x均量）')
print('    - 同時滿足：爆量15x + 突破MA20 + 漲幅27%')
print()
print('  2025/07/07~07/28: 連續噴出期（4週）')
print('    - 週週漲幅 15-27%，脫離成本區')
print('    - 成交量維持 200-340M（持續高量）')
print()
print('  2025/08/11: 題材確認爆發')
print('    - 單週 +34%（AI 伺服器 HVLP4 銅箔缺口消息）')
print()
print('  2026/04~06: 第二波、第三波')
print('    - 整理後再噴出，最後高點 700（+1027%）')
print()
print(SEP)
print('【關鍵學習：起漲點的規律】')
print('  1. 起漲前一定有長時間底部整理（半年以上）')
print('  2. 整理末期：成交量萎縮（人氣低點）→突然爆量')
print('  3. 爆量同時股價突破 MA20，且漲幅 > 8%')
print('  4. 法人在整理期就開始低接（投信、自營商）')
print('  5. 新聞/題材是催化劑，讓整理後的股票直直噴')
print()
print('【偵測系統的設計方向】')
print('  → 每日掃描：量比 > 5x + 週漲幅 > 8% + 股價站上 MA20')
print('  → 當三個條件同時成立：列為「關注股」')
print('  → 連續觀察 2-3 週都滿足 → 確認起漲，積極進場')
print(SEP)
