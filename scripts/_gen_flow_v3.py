#!/usr/bin/env python3
"""Generate a clean grid-based SVG flowchart - v3."""
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart_v3.html')

# Palette
C = {
    'bg':'#0f172a','card':'#1e293b','border':'#334155','text':'#f1f5f9','muted':'#64748b',
    'time_bg':'#1d3a5f','time_fg':'#60a5fa','time_bd':'#3b82f6',
    'growth_bg':'#1a3a2a','growth_fg':'#4ade80','growth_bd':'#22c55e',
    'backup_bg':'#2a1a3a','backup_fg':'#c084fc','backup_bd':'#a855f7',
    'agent_bg':'#1a3a3a','agent_fg':'#2dd4bf','agent_bd':'#14b8a6',
    'standalone_bg':'#3a2a1a','standalone_fg':'#fb923c','standalone_bd':'#f97316',
    'market_bg':'#2a2a3a','market_fg':'#94a3b8','market_bd':'#64748b',
    'list_bg':'#1a2a3a','list_fg':'#38bdf8','list_bd':'#0ea5e9',
    'industry_bg':'#2a1a3a','industry_fg':'#a78bfa','industry_bd':'#8b5cf6',
    'report_bg':'#3a3a1a','report_fg':'#fbbf24','report_bd':'#f59e0b',
    'ok':'#22c55e','error':'#ef4444','paused':'#94a3b8',
}

def R(x,y,w,h,bg,bd=None,sw=1.5,r=5):
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{r}" fill="{bg}" stroke="{bd or bg}" stroke-width="{sw}"/>'

def T(x,y,s,sz=10,col='#f1f5f9',bold=False,anchor='middle'):
    w=''if not bold else ' font-weight="700"'
    return f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{sz}" fill="{col}" font-family="monospace"{w}>{s}</text>'

def LINE(x1,y1,x2,y2,col,sw=1.5,dash=False):
    d='stroke-dasharray="4,3"'if dash else''
    return f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{col}" stroke-width="{sw}" {d} marker-end="url(#arr)"/>'

def ARR(poly,col,sw=1.8,dash=False):
    d='stroke-dasharray="4,3"'if dash else''
    return f'<path d="{poly}" stroke="{col}" stroke-width="{sw}" fill="none" {d} marker-end="url(#arr)"/>'

# Layout - total 1800 x 3400
W,H = 1800,3400
PAD=20

# Column widths
# A: triggers=220, B:pipeline=480, C:pipeline=480, D:growth/sa=240, E:datastores=280
CA=(20,220)   # triggers
CB=(260,480)  # pipeline B
CC=(760,480)  # pipeline C
CD=(1260,240) # growth+standalone
CE=(1520,260) # data stores

def cx(c): return c[0]
def cw(c): return c[1]
def cx2(c): return c[0]+c[1]

# Row positions
RT=0;HT=62
RL=RT+HT;HL=38
RH=RL+HL;HH=34
R0=RH+HH
STEP_H=58;STEP_G=8
PIPE_ROWS=6
GROWTH_Y=R0+PIPE_ROWS*(STEP_H+STEP_G)+20
SA_Y=GROWTH_Y+160
DS_Y=SA_Y+190

svg=[]

svg.append("""<defs>
<marker id="arr" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
  <path d="M0,0 L0,6 L7,3 z" fill="#475569"/>
</marker>
</defs>""")

svg.append(R(0,0,W,H,C['bg']))

# Title
svg.append(R(0,RT,W,HT,C['card'],C['border'],r=0))
svg.append(T(W/2,RT+24,'台股排程系統  x  生產者 → 消費者  Flow Map',18,C['text'],True))
svg.append(T(W/2,RT+46,'Hermes Cron Jobs  |  Scripts  |  Data Files  x  自循環成長機制',11,C['muted']))

# Legend
svg.append(R(PAD,RL,W-2*PAD,HL,C['card'],C['border'],r=6))
items=[
    ('time_bg','日排程'),('growth_bg','成長'),('backup_bg','系統'),('agent_bg','Agent'),
    ('standalone_bg','Standalone'),('market_bg','市場'),('list_bg','名單'),
    ('industry_bg','產業'),('report_bg','報告'),
]
for i,(bg,lbl) in enumerate(items):
    bx=PAD+15+i*190
    svg.append(R(bx,RL+10,11,11,C[bg],C[bg.replace('_bg','_bd')],r=3,sw=1))
    svg.append(T(bx+16,RL+HL/2,lbl,9,C['muted']))

# Column headers
svg.append(R(PAD,RH,W-2*PAD,HH,C['card'],C['border'],r=4))
headers=[(CA,'⏰ CRON 觸發器','time_fg'),(CB,'🌅 晨報 08:00','time_fg'),
         (CC,'🌆 17:00 管線','standalone_fg'),(CD,'🌱+🔧','growth_fg'),(CE,'💾 DATA STORES','market_fg')]
for col,lab,ck in headers:
    svg.append(T(cx(col)+cw(col)/2,RH+HH/2,lab,10,C[ck],True))

# Vertical dividers
for col in [CB,CC,CD,CE]:
    svg.append(LINE(cx(col),RH,cx(col),DS_Y+250,C['border'],sw=1))

# ── Trigger cards (Col A) ────────────────────────────────────────────────────
TRIG_H=38;TRIG_G=6
triggers=[
    ('⏰08:00','晨報整合管線','time','ok'),
    ('⏰08:00','晨報新聞掃描','time','paused'),
    ('⏰08:15','台股大戶動向','agent','ok'),
    ('⏰08:30','台股盤前LINE','standalone','ok'),
    ('⏰08:30','台股盤前推薦','agent','ok'),
    ('⏰09:00','推薦個股分析','growth','ok'),
    ('⏰09:00','記錄每日推薦','growth','ok'),
    ('⏰09:00','每日邮件检查','backup','ok'),
    ('🟡14:30','主要貨幣匯率','standalone','ok'),
    ('🌆17:00','台股17:00分析','time','ok'),
    ('🌙21:00','FinMind法人下載','market','ok'),
    ('📅每月','WatchList月重測','growth','ok'),
    ('📅每月','月底產業權重','growth','ok'),
    ('📅週日','每週完整備份','backup','ok'),
    ('🔄720m','GitHub Issues','backup','ok'),
    ('🌙20:00','美股重點新聞','agent','ok'),
    ('📅每年','下載台灣假日表','market','ok'),
]
half=(len(triggers)+1)//2
for i,(tm,name,cat,st) in enumerate(triggers):
    sc=0 if i<half else 1
    sr=i if i<half else i-half
    tx=cx(CA)+sc*(cw(CA)//2+2)
    ty=R0+sr*(TRIG_H+TRIG_G)
    bg=C.get(f'{cat}_bg',C['card'])
    fg=C.get(f'{cat}_fg',C['text'])
    bd=C.get(f'{cat}_bd',C['border'])
    w2=cw(CA)//2-6
    svg.append(R(tx,ty,w2,TRIG_H,bg,bd,r=4))
    svg.append(T(tx+w2/2,ty+14,tm[:8],8,fg))
    svg.append(T(tx+w2/2,ty+29,name[:14],8.5,fg,True))
    dot=C.get(st,'#94a3b8')
    svg.append(f'<circle cx="{tx+10}" cy="{ty+9}" r="4" fill="{dot}"/>')
    # Arrow to pipeline
    if '08:' in tm or '08:' in tm:
        ay1=ty+TRIG_H/2
        ay2=R0+(0 if '整合' in name or '新聞' in name else (1 if '大戶' in name else 2))*(STEP_H+STEP_G)+STEP_H/2
        p=f'M{tx+w2+2},{ay1} C{cx(CB)-10},{ay1} {cx(CB)-10},{ay2} {cx(CB)-5},{ay2}'
        svg.append(ARR(p,'#6366f1',1.2,True))
    elif '17:00' in tm:
        ay1=ty+TRIG_H/2
        ay2=R0+2*(STEP_H+STEP_G)+STEP_H/2
        p=f'M{tx+w2+2},{ay1} C{cx(CC)-10},{ay1} {cx(CC)-10},{ay2} {cx(CC)-5},{ay2}'
        svg.append(ARR(p,'#6366f1',1.2,True))

# ── Pipeline step card ──────────────────────────────────────────────────────
def step(cid,row,icon,name,sub,cat):
    x=cx(cid)+8
    y=R0+row*(STEP_H+STEP_G)
    w=cw(cid)-16
    bg=C.get(f'{cat}_bg',C['card'])
    fg=C.get(f'{cat}_fg',C['text'])
    bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(x,y,w,STEP_H,bg,bd,r=6))
    svg.append(T(x+18,y+19,icon,13,fg))
    svg.append(T(x+40,y+18,name,9.5,fg,True))
    svg.append(T(x+40,y+35,sub,8,C['muted']))
    if row<PIPE_ROWS-1:
        ax2=x+w/2
        svg.append(LINE(ax2,y+STEP_H,ax2,y+STEP_H+STEP_G,C['market_fg'],sw=1.5))

# 08:00 pipeline (Col B)
B=[
    ('①','download_twse_tdcc.py','TWSE 日成交 + TDCC','market'),
    ('②','download_institutional.py','FinMind 法人日報告','market'),
    ('③','download_margin.py','融資融券（49檔）','market'),
    ('④','twse_whale_analysis.py','大戶 + 法人流向','agent'),
    ('⑤','stock_picker.py','Growth 選股','growth'),
    ('⑥','supply_chain_scanner.py','供應鏈異動偵測','growth'),
]
for i,(ic,n,s,cat) in enumerate(B):
    step(CB,i,ic,n,s,cat)

# 17:00 pipeline (Col C)
C2=[
    ('①','download_twse_tdcc.py','TWSE 日成交（收盤）','market'),
    ('②','download_institutional.py','FinMind 法人（收盤）','market'),
    ('③','twse_whale_analysis.py','大戶 + 法人流向','agent'),
    ('④','enhanced_backtest.py','產業輪動回測','backup'),
    ('⑤','regime_aware_backtest.py','體制感知回測','backup'),
    ('⑥','build_industry_signals.py','產業信號更新','industry'),
]
for i,(ic,n,s,cat) in enumerate(C2):
    step(CC,i,ic,n,s,cat)

# Cross-arrow: B④→C④ and B⑥→C⑥
for rb,rc,label in[(3,3,'回測'),(5,5,'產業')]:
    yb=R0+rb*(STEP_H+STEP_G)+STEP_H/2
    yc=R0+rc*(STEP_H+STEP_G)+STEP_H/2
    p=f'M{cx2(CB)-8},{yb} C{cx2(CB)+20},{yb} {cx2(CB)+20},{yc} {cx(CC)+8},{yc}'
    svg.append(ARR(p,'#6366f1',1.5,True))

# ── Growth (Col D) ─────────────────────────────────────────────────────────
dx=cx(CD)+5
dy=R0
gh=160
svg.append(R(dx-5,dy,cw(CD),gh,C['growth_bg'],C['growth_bd'],r=6))
svg.append(T(dx+cw(CD)/2,dy+18,'🌱 GROWTH',10,C['growth_fg'],True))
gsteps=[
    ('stock_picker.py','→ 推薦結果 JSON'),
    ('analyze_recommended_stocks.py','→ 分析 → Telegram'),
    ('record_recommendations.py','→ 寫入日誌'),
    ('evaluate_recommendations.py','→ 30天績效評估'),
]
for j,(n,s) in enumerate(gsteps):
    gy=dy+32+j*30
    svg.append(T(dx+8,gy+8,'• '+n,8.5,C['growth_fg']))
    svg.append(T(dx+8,gy+20,s,7.5,C['muted']))
# feedback loop
svg.append(ARR(f'M{dx+cw(CD)-10},{dy+gh-10} C{dx+cw(CD)+20},{dy+gh-10} {dx+cw(CD)+20},{dy+10} {dx+cw(CD)/2},{dy+10}',
    C['growth_fg'],1.5,True))
svg.append(T(dx+cw(CD)+22,dy+gh/2,'⟳30d',8,C['growth_bd']))

# Standalone (Col D continued)
sa_y=dy+gh+12
sa_h=190
svg.append(R(dx-5,sa_y,cw(CD),sa_h,C['standalone_bg'],C['standalone_bd'],r=6))
svg.append(T(dx+cw(CD)/2,sa_y+18,'🔧 STANDALONE',10,C['standalone_fg'],True))
sasteps=[
    ('forex_report.py','14:30 外匯'),
    ('full_backup.py','週日 22:00 備份'),
    ('monthly_watchlist_rebalance.py','月重測 WatchList'),
    ('recalibrate_industry_weights.py','月底產業權重'),
    ('daily_email_check.py','09:00 邮件检查'),
    ('check_github_issues.py','GitHub Issues'),
    ('weekday_us_stock_news_scan','20:00 美股新聞'),
    ('download_tw_holidays.py','每年 7月 假日表'),
]
for j,(n,s) in enumerate(sasteps):
    sy=sa_y+32+j*19
    svg.append(T(dx+8,sy+7,'• '+n[:22],8,C['standalone_fg']))
    svg.append(T(dx+8,sy+18,s[:22],7.5,C['muted']))

# ── Data Stores (Col E) ─────────────────────────────────────────────────────
ex=cx(CE)+5
ey=R0
ds_groups=[
    ('📦市場','market',['TWSE_MI_INDEX/*.csv','TDCC_OD_1-5/*.csv','TDCC_Prev/','Margin/*.json','FinMind_Inst/*.json']),
    ('📋名單','list',['StockList.csv','WatchList.csv','StockIndustry.json','inst_full_history.json','indicators_history.csv']),
    ('🏭產業','industry',['industry_signals.json','industry_flow_*.txt','WhaleReport_*.txt','indicators_*.csv']),
    ('📝報告','report',['stock_picker_recommend.json','recommendations_log.jsonl','supply_chain_alerts.json','reports/whale.txt']),
]
ITEM_H=18
for gname,cat,items in ds_groups:
    bg=C.get(f'{cat}_bg',C['card']);fg=C.get(f'{cat}_fg',C['text']);bd=C.get(f'{cat}_bd',C['border'])
    gh=24+len(items)*ITEM_H+8
    svg.append(R(ex-5,ey,cw(CE),gh,bg,bd,r=4))
    svg.append(T(ex+cw(CE)/2,ey+15,gname,9,fg,True))
    for k,item in enumerate(items):
        svg.append(T(ex+8,ey+24+k*ITEM_H,item[:28],8,fg))
    ey+=gh+8

# Footer
fy=H-36
svg.append(R(0,fy,W,36,C['card'],C['border'],r=0))
svg.append(T(W/2,fy+20,'Hermes Cron  x  Scripts  x  Data Files  x  自循環成長機制    |    20 Cron Jobs  •  31 Scripts  •  20+ Data Stores',9,C['muted']))

svg_el='\n'.join(svg)
svg_tag=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="monospace" background="{C["bg"]}">\n{svg_el}\n</svg>'

html=f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>台股排程系統全景地圖 v3</title>
<style>
 *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:#0f172a;min-height:100vh;display:flex;flex-direction:column;align-items:center;padding:14px}}
  .header{{text-align:center;margin-bottom:12px}}
  .header h1{{color:#f8fafc;font-size:20px;font-family:monospace;font-weight:700}}
  .header p{{color:#64748b;font-size:12px;font-family:monospace;margin-top:4px}}
  .wrap{{background:#0f172a;border-radius:10px;overflow:auto;max-height:93vh;width:100%;box-shadow:0 4px 24px rgba(0,0,0,0.5)}}
  .wrap svg{{display:block;width:100%;height:auto}}
  .footer{{color:#475569;font-size:11px;font-family:monospace;text-align:center;margin-top:10px}}
</style>
</head>
<body>
<div class="header">
  <h1>📊 台股排程系統全景地圖（v3 流程圖版）</h1>
  <p>Cron Jobs × Scripts × Data Files × 自循環成長機制</p>
</div>
<div class="wrap">
{svg_tag}
</div>
<div class="footer">Hermes Agent 小秘書  •  20 Cron Jobs  •  31 Scripts  •  20+ Data Stores</div>
</body>
</html>'''

OUT.write_text(html,encoding='utf-8')
print(f"Saved: {OUT}  ({len(html):,} bytes)")
