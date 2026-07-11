#!/usr/bin/env python3
"""Generate a single-viewport horizontal SVG flowchart - v4."""
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart_v4.html')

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
    fw=' font-weight="700"' if bold else''
    return f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{sz}" fill="{col}" font-family="Arial,monospace"{fw}>{s}</text>'
def L(x1,y1,x2,y2,col,sw=1.5,dash=False):
    d='stroke-dasharray="4,3"' if dash else''
    return f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{col}" stroke-width="{sw}" {d} marker-end="url(#arr)"/>'
def A(poly,col,sw=1.8,dash=False):
    d='stroke-dasharray="4,3"' if dash else''
    return f'<path d="{poly}" stroke="{col}" stroke-width="{sw}" fill="none" {d} marker-end="url(#arr)"/>'

# ── LAYOUT ───────────────────────────────────────────────────────────────────
# Single viewport: 2400 x 1200 px (landscape, fits on one screen)
W, H = 2400, 1200
PAD = 16

# Rows
R_TITLE = 0; H_TITLE = 48
R_LEG   = R_TITLE + H_TITLE; H_LEG = 30
R_CRON  = R_LEG + H_LEG;     H_CRON = 80   # all cron jobs in ONE row
R_PIPE  = R_CRON + H_CRON + 10; H_PIPE = 380  # two pipeline columns
R_DATA  = R_PIPE + H_PIPE + 10; H_DATA = 200  # data stores

# Cols
C_CRON = PAD;          W_CRON = 220        # left label col
C_PIPE1 = C_CRON+W_CRON+PAD; W_PIPE1 = 440  # 08:00 pipeline
C_PIPE2 = C_PIPE1+W_PIPE1+PAD; W_PIPE2 = 440  # 17:00 pipeline
C_GS    = C_PIPE2+W_PIPE2+PAD; W_GS    = 260  # growth + standalone
C_DATA  = C_GS+W_GS+PAD;       W_DATA  = 260  # data stores

def cx(col): return col
def cw(col): return {'cron':W_CRON,'p1':W_PIPE1,'p2':W_PIPE2,'gs':W_GS,'data':W_DATA}[col]

svg = []

svg.append("""<defs>
<marker id="arr" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
  <path d="M0,0 L0,6 L7,3 z" fill="#475569"/>
</marker>
</defs>""")

svg.append(R(0, 0, W, H, C['bg']))

# ── Title ───────────────────────────────────────────────────────────────────
svg.append(R(0, R_TITLE, W, H_TITLE, C['card'], C['border'], r=0))
svg.append(T(W/2, R_TITLE+16, '台股排程系統  ×  生產者 → 消費者  Flow Map', 18, C['text'], True))
svg.append(T(W/2, R_TITLE+34, 'Hermes Cron Jobs  |  Scripts  |  Data Files  ×  自循環成長機制', 10, C['muted']))

# ── Legend ───────────────────────────────────────────────────────────────────
svg.append(R(PAD, R_LEG, W-2*PAD, H_LEG, C['card'], C['border'], r=6))
items=[('time_bg','日排程'),('growth_bg','成長'),('backup_bg','系統'),('agent_bg','Agent'),
       ('standalone_bg','Standalone'),('market_bg','市場'),('list_bg','名單'),
       ('industry_bg','產業'),('report_bg','報告')]
for i,(bg,lbl) in enumerate(items):
    bx=PAD+14+i*250
    svg.append(R(bx, R_LEG+7, 10, 10, C[bg], C[bg.replace('_bg','_bd')], r=3, sw=1))
    svg.append(T(bx+14, R_LEG+H_LEG/2, lbl, 9, C['muted']))

# ── Col Headers ─────────────────────────────────────────────────────────────
R_CH = R_CRON - 26
svg.append(R(PAD, R_CH, W-2*PAD, 22, C['card'], C['border'], r=4))
headers=[(C_CRON,W_CRON,'⏰ CRON 觸發器','time_fg'),
         (C_PIPE1,W_PIPE1,'🌅 晨報 08:00','time_fg'),
         (C_PIPE2,W_PIPE2,'🌆 17:00 管線','standalone_fg'),
         (C_GS,   W_GS,   '🌱 Growth / 🔧 Standalone','growth_fg'),
         (C_DATA, W_DATA, '💾 DATA STORES','market_fg')]
for cx_,cw_,lab,ck in headers:
    svg.append(T(cx_+cw_/2, R_CH+11, lab, 9, C[ck], True))

# Vertical dividers
for cx_ in [C_PIPE1, C_PIPE2, C_GS, C_DATA]:
    svg.append(L(cx_, R_CH, cx_, H-30, C['border'], sw=1))

# ── CRON Jobs row (R_CRON) ───────────────────────────────────────────────────
# 17 triggers in a single horizontal ribbon, each in a small card
TRIG_W = (W - 2*PAD - W_CRON) // 17 - 4
TRIG_H2 = H_CRON - 8
TRIG_Y = R_CRON + 4

triggers=[
    ('⏰08:00','晨報整合','time','ok'),
    ('⏰08:00','晨報新聞','time','paused'),
    ('⏰08:15','大戶動向','agent','ok'),
    ('⏰08:30','盤前LINE','standalone','ok'),
    ('⏰08:30','盤前推薦','agent','ok'),
    ('⏰09:00','個股分析','growth','ok'),
    ('⏰09:00','記錄推薦','growth','ok'),
    ('⏰09:00','邮件检查','backup','ok'),
    ('🟡14:30','外匯報告','standalone','ok'),
    ('🌆17:00','17:00分析','time','ok'),
    ('🌙21:00','法人下載','market','ok'),
    ('📅每月','月重測','growth','ok'),
    ('📅每月','月底權重','growth','ok'),
    ('📅週日','週日備份','backup','ok'),
    ('🔄720m','GitHub','backup','ok'),
    ('🌙20:00','美股新聞','agent','ok'),
    ('📅每年','台灣假日','market','ok'),
]

for i,(tm,name,cat,st) in enumerate(triggers):
    tx = C_CRON + W_CRON + PAD + i*(TRIG_W+4)
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(tx, TRIG_Y, TRIG_W, TRIG_H2, bg, bd, r=4))
    svg.append(T(tx+TRIG_W/2, TRIG_Y+16, tm[:8], 7.5, fg))
    svg.append(T(tx+TRIG_W/2, TRIG_Y+32, name[:8], 8, fg, True))
    svg.append(f'<circle cx="{tx+10}" cy="{TRIG_Y+10}" r="3.5" fill="{C.get(st,"#94a3b8")}"/>')
    # Arrow down to pipeline
    p_y1 = TRIG_Y + TRIG_H2
    step_row = {'晨報':0,'大戶':3,'盤前':4,'個股':5,'記錄':6,'邮件':7,'外匯':8,'17:00':9,'法人':10}
    row = step_row.get(name, 0)
    p_y2 = R_PIPE + row*60
    if '08:' in tm and '新聞' not in name:
        ax = tx+TRIG_W/2
        svg.append(L(ax, p_y1, ax, p_y2, '#6366f1', 1.2, True))
    elif '17:00' in tm:
        ax = tx+TRIG_W/2
        svg.append(L(ax, p_y1, ax, p_y2, '#6366f1', 1.2, True))

# ── Pipeline step card (single-row height = 60px, gap = 8px) ────────────────
STEP=60; SGAP=8

def step_card(col_x, cw_, row, icon, name, sub, cat):
    x=col_x+6
    y=R_PIPE+row*(STEP+SGAP)
    w=cw_-12
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(x,y,w,STEP,bg,bd,r=5))
    svg.append(T(x+16,y+18,icon,11,fg))
    svg.append(T(x+36,y+17,name,9,fg,True))
    svg.append(T(x+36,y+33,sub,7.5,C['muted']))
    if row<5:
        svg.append(L(x+w/2,y+STEP,x+w/2,y+STEP+SGAP,C['market_fg'],sw=1.5))

# 08:00 pipeline
B=[('①','download_twse_tdcc.py','TWSE 日成交 + TDCC','market'),
   ('②','download_institutional.py','FinMind 法人日報告','market'),
   ('③','download_margin.py','融資融券（49檔）','market'),
   ('④','twse_whale_analysis.py','大戶 + 法人流向','agent'),
   ('⑤','stock_picker.py','Growth 選股','growth'),
   ('⑥','supply_chain_scanner.py','供應鏈異動偵測','growth')]
for i,(ic,n,s,cat) in enumerate(B):
    step_card(C_PIPE1,W_PIPE1,i,ic,n,s,cat)

# 17:00 pipeline
C2=[('①','download_twse_tdcc.py','TWSE 日成交（收盤）','market'),
    ('②','download_institutional.py','FinMind 法人（收盤）','market'),
    ('③','twse_whale_analysis.py','大戶 + 法人流向','agent'),
    ('④','enhanced_backtest.py','產業輪動回測','backup'),
    ('⑤','regime_aware_backtest.py','體制感知回測','backup'),
    ('⑥','build_industry_signals.py','產業信號更新','industry')]
for i,(ic,n,s,cat) in enumerate(C2):
    step_card(C_PIPE2,W_PIPE2,i,ic,n,s,cat)

# Cross arrows
for rb,rc in [(3,3),(5,5)]:
    yb=R_PIPE+rb*(STEP+SGAP)+STEP/2
    yc=R_PIPE+rc*(STEP+SGAP)+STEP/2
    p=f'M{C_PIPE1+W_PIPE1-6},{yb} C{C_PIPE1+W_PIPE1+18},{yb} {C_PIPE1+W_PIPE1+18},{yc} {C_PIPE2+6},{yc}'
    svg.append(A(p,'#6366f1',1.5,True))

# ── Growth + Standalone (Col GS) ─────────────────────────────────────────────
gx=C_GS+6; gy=R_PIPE

# Growth box
gh=180
svg.append(R(gx-4,gy,W_GS,gh,C['growth_bg'],C['growth_bd'],r=6))
svg.append(T(gx+W_GS/2-4,gy+16,'🌱 GROWTH',10,C['growth_fg'],True))
gsteps=[('stock_picker.py','推薦結果 JSON'),
        ('analyze_recommended_stocks.py','分析→Telegram'),
        ('record_recommendations.py','寫入日誌'),
        ('evaluate_recommendations.py','30天績效評估')]
for j,(n,s) in enumerate(gsteps):
    gy2=gy+30+j*36
    svg.append(T(gx+8,gy2+8,'• '+n[:22],9,C['growth_fg']))
    svg.append(T(gx+8,gy2+20,s[:22],8,C['muted']))
svg.append(A(f'M{gx+W_GS-8},{gy+gh-8} C{gx+W_GS+16},{gy+gh-8} {gx+W_GS+16},{gy+8} {gx+W_GS/2},{gy+8}',C['growth_fg'],1.5,True))
svg.append(T(gx+W_GS+18,gy+gh/2,'⟳30d',8,C['growth_bd']))

# Standalone box
sa_y=gy+gh+8; sa_h=170
svg.append(R(gx-4,sa_y,W_GS,sa_h,C['standalone_bg'],C['standalone_bd'],r=6))
svg.append(T(gx+W_GS/2-4,sa_y+16,'🔧 STANDALONE',10,C['standalone_fg'],True))
sasteps=[('forex_report.py','14:30外匯'),('full_backup.py','週日備份'),
         ('monthly_watchlist_rebalance.py','月重測'),('recalibrate_industry_weights.py','月底權重'),
         ('daily_email_check.py','09:00檢查'),('check_github_issues.py','GitHub'),
         ('weekday_us_stock_news_scan','20:00美股'),('download_tw_holidays.py','每年7月')]
for j,(n,s) in enumerate(sasteps):
    sy=sa_y+30+j*17
    svg.append(T(gx+8,sy+7,'• '+n[:24],8.5,C['standalone_fg']))

# ── DATA STORES (Col Data) ───────────────────────────────────────────────────
dx=C_DATA+6; dy=R_PIPE
ds_groups=[
    ('📦市場','market',['TWSE_MI_INDEX/*.csv','TDCC_OD_1-5/*.csv','TDCC_Prev/','Margin/*.json','FinMind_Inst/*.json']),
    ('📋名單','list',['StockList.csv','WatchList.csv','StockIndustry.json','inst_full_history.json','indicators_history.csv']),
    ('🏭產業','industry',['industry_signals.json','industry_flow_*.txt','WhaleReport_*.txt','indicators_*.csv']),
    ('📝報告','report',['stock_picker_recommend.json','recommendations_log.jsonl','supply_chain_alerts.json','reports/whale.txt']),
]
ITEM_H=17
for gname,cat,items in ds_groups:
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    gh=22+len(items)*ITEM_H+8
    svg.append(R(dx-4,dy,W_DATA,gh,bg,bd,r=4))
    svg.append(T(dx+W_DATA/2-4,dy+14,gname,9,fg,True))
    for k,item in enumerate(items):
        svg.append(T(dx+6,dy+23+k*ITEM_H,item[:28],8,fg))
    dy+=gh+8

# ── Footer ────────────────────────────────────────────────────────────────────
fy=H-28
svg.append(R(0,fy,W,28,C['card'],C['border'],r=0))
svg.append(T(W/2,fy+16,'Hermes Cron  ×  Scripts  ×  Data Files  ×  自循環成長機制    |    17 Cron Jobs  •  31 Scripts  •  20+ Data Stores',8.5,C['muted']))

svg_el='\n'.join(svg)
svg_tag=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Arial,monospace" background="{C["bg"]}">\n{svg_el}\n</svg>'

html=f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>台股排程系統全景地圖 v4</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#0f172a;min-height:100vh;display:flex;flex-direction:column;align-items:center;padding:10px}}
.header{{text-align:center;margin-bottom:8px}}
.header h1{{color:#f8fafc;font-size:18px;font-family:Arial,monospace;font-weight:700}}
.header p{{color:#64748b;font-size:11px;font-family:Arial,monospace;margin-top:3px}}
.wrap{{background:#0f172a;border-radius:10px;overflow:auto;max-height:95vh;width:100%;
       box-shadow:0 4px 24px rgba(0,0,0,0.5)}}
.wrap svg{{display:block;width:100%;height:auto;max-height:95vh}}
.footer{{color:#475569;font-size:10px;font-family:Arial,monospace;text-align:center;margin-top:8px}}
</style>
</head>
<body>
<div class="header">
  <h1>📊 台股排程系統全景地圖（v4 流程圖版）</h1>
  <p>Cron Jobs × Scripts × Data Files × 自循環成長機制</p>
</div>
<div class="wrap">
{svg_tag}
</div>
<div class="footer">Hermes Agent 小秘書  •  17 Cron Jobs  •  31 Scripts  •  20+ Data Stores</div>
</body>
</html>'''

OUT.write_text(html,encoding='utf-8')
print(f"Saved: {OUT}  ({len(html):,} bytes)")