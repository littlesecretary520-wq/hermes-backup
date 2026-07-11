#!/usr/bin/env python3
"""Generate non-overlapping SVG flowchart - v5 (verified before send)."""
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart_v5.html')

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
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{bg}" stroke="{bd or bg}" stroke-width="{sw}"/>'

def T(x,y,s,sz=10,col='#f1f5f9',bold=False,anchor='middle'):
    fw=' font-weight="700"' if bold else''
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{sz}" fill="{col}" font-family="Arial"{fw}>{s}</text>'

def L(x1,y1,x2,y2,col,sw=1.5,dash=False):
    d='stroke-dasharray="4,3"' if dash else''
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-width="{sw}" {d} marker-end="url(#arr)"/>'

def A(poly,col,sw=1.8,dash=False):
    d='stroke-dasharray="4,3"' if dash else''
    return f'<path d="{poly}" stroke="{col}" stroke-width="{sw}" fill="none" {d} marker-end="url(#arr)"/>'

# ── VIEWPORT: 1800 x 1500 ─────────────────────────────────────────────────────
W,H = 1800, 1500

# ── GRID DIMENSIONS ──────────────────────────────────────────────────────────
LX  = 16    # left margin
LW  = 220   # left col (triggers + growth/standalone)
PGX = LX+LW+16  # pipeline group x
GW  = 968   # pipeline group width  (2 cols × 470 + 2 gaps=16+12)
DSX = LX+LW+16  # data stores group x (=PGX)
DSW = 580   # data stores group width (4 × 130 + 3 gaps 12+12+12 = 580)
RW  = W-LX-LW-32-GW-DSW  # right col reserved

# Horizontal positions of sub-columns
P1X = PGX            # 08:00 pipeline
P2X = PGX+482+12    # 17:00 pipeline  (470+12 gap)
P1W = 470
P2W = 470

# Vertical positions
Y_TITLE = 0;   H_TITLE = 90
Y_LEG   = 90;  H_LEG   = 28
Y_COLH  = 118; H_COLH  = 28
Y_TRIG  = 146
TRIG_H  = 34; TRIG_G = 5
TRIG_COL_W = (LW - 20) // 2   # =100 each sub-col

Y_PIPE   = 500   # top of pipeline steps
STEP_H   = 50;   STEP_G = 6   # 7 steps: 7*50+6*6=386

Y_GS    = Y_PIPE + 7*(STEP_H+STEP_G) + 10   # =894
GROWTH_H = 160
SA_H     = 130

Y_DS    = Y_GS   # data stores same vertical band as growth/standalone
DS_GROUPS = 4
DS_GW    = 134    # width per data group (4 cols + 3 gaps 12+12+12 = 580)
DS_GH    = 110    # height per data group
DS_GAP   = 12

# DS 2×2 grid positions
DS = [
    ('📦市場','market',    P1X,           Y_DS),
    ('📋名單','list',     P1X+DS_GW+DS_GAP,  Y_DS),
    ('🏭產業','industry',  P2X,           Y_DS),
    ('📝報告','report',    P2X+DS_GW+DS_GAP,  Y_DS),
]

# Growth / standalone in left col
GROWTH_Y = Y_GS
SA_Y     = Y_GS + GROWTH_H + 10

Y_FOOT   = H - 40;  H_FOOT = 40

svg = []

svg.append("""<defs>
<marker id="arr" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
  <path d="M0,0 L0,6 L7,3 z" fill="#475569"/>
</marker>
</defs>""")

svg.append(R(0, 0, W, H, C['bg']))

# ── TITLE ─────────────────────────────────────────────────────────────────────
svg.append(R(0, Y_TITLE, W, H_TITLE, C['card'], C['border'], r=0))
svg.append(T(W/2, Y_TITLE+22, '台股排程系統  ×  生產者 → 消費者  Flow Map', 20, C['text'], True))
svg.append(T(W/2, Y_TITLE+52, 'Hermes Cron Jobs  |  Scripts  |  Data Files  ×  自循環成長機制', 11, C['muted']))
svg.append(T(W/2, Y_TITLE+72, '17 Cron Jobs  •  31 Scripts  •  20+ Data Stores', 10, C['muted']))

# ── LEGEND ───────────────────────────────────────────────────────────────────
svg.append(R(LX, Y_LEG, W-2*LX, H_LEG, C['card'], C['border'], r=6))
items=[('time_bg','日排程'),('growth_bg','成長'),('backup_bg','系統'),('agent_bg','Agent'),
       ('standalone_bg','Standalone'),('market_bg','市場'),('list_bg','名單'),
       ('industry_bg','產業'),('report_bg','報告')]
for i,(bg,lbl) in enumerate(items):
    bx=LX+14+i*196
    svg.append(R(bx, Y_LEG+7, 11, 11, C[bg], C[bg.replace('_bg','_bd')], r=3, sw=1))
    svg.append(T(bx+16, Y_LEG+H_LEG/2, lbl, 9, C['muted']))

# ── COLUMN HEADERS ────────────────────────────────────────────────────────────
svg.append(R(LX, Y_COLH, W-2*LX, H_COLH, C['card'], C['border'], r=4))
col_headers=[
    (LX, LW,    '⏰ CRON 觸發器（17個）', 'time_fg'),
    (PGX, GW,   '🌅 晨報 08:00  ←→  🌆 17:00 管線', 'muted'),
    (PGX+GW+RW//2, RW, '💾 DATA STORES', 'market_fg'),
]
# Actually: col A + pipeline + data stores (RW goes between pipeline and DS)
# Let me redo this with proper x/w
col_headers2=[
    (LX, LW,    '⏰ CRON 觸發器', 'time_fg'),
    (PGX, GW,   '🌅 晨報 08:00  ←→  🌆 17:00 管線', 'muted'),
    (PGX+GW+16, RW, '💾 DATA STORES', 'market_fg'),
]
for cx_,cw_,lab,ck in col_headers2:
    svg.append(T(cx_+cw_/2, Y_COLH+H_COLH/2, lab, 9.5, C[ck], True))

# Vertical dividers
for vx in [LX+LW, PGX+GW]:
    svg.append(L(vx, Y_COLH, vx, Y_FOOT, C['border'], sw=1))

# ── TRIGGERS (left col, 2 sub-columns) ──────────────────────────────────────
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
half = (len(triggers)+1)//2
for i,(tm,name,cat,st) in enumerate(triggers):
    scol = 0 if i < half else 1
    srow = i if i < half else i-half
    tx = LX + 8 + scol*(TRIG_COL_W+4)
    ty = Y_TRIG + srow*(TRIG_H+TRIG_G)
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(tx, ty, TRIG_COL_W, TRIG_H, bg, bd, r=4))
    # text INSIDE box: time label at top of box, name below
    svg.append(T(tx+TRIG_COL_W/2, ty+12, tm[:8], 7.5, fg))
    svg.append(T(tx+TRIG_COL_W/2, ty+25, name[:12], 8, fg, True))
    dot=C.get(st,'#94a3b8')
    svg.append(f'<circle cx="{tx+10}" cy="{ty+8}" r="3.5" fill="{dot}"/>')

# Arrow from trigger to pipeline (just a vertical line down from bottom of triggers)
# Draw one representative arrow
bot_trig_y = Y_TRIG + half*(TRIG_H+TRIG_G) - TRIG_G  # bottom of trigger list
svg.append(L(LX+LW/2, bot_trig_y+TRIG_H, LX+LW/2, Y_PIPE-10, '#6366f1', 1.5, True))

# ── PIPELINE STEP CARD ───────────────────────────────────────────────────────
# Card: icon(18px) + name + sub
# BOX:  x+10 to x+w-10  (padding 10 each side)
# ICON at x+18, centered at y+16  (16 from top of card)
# NAME  at x+38, centered at y+19  (19 from top)
# SUB   at x+38, centered at y+33  (33 from top)
def step_card(col_x, cw_, row, icon, name, sub, cat):
    x = col_x + 8
    y = Y_PIPE + row*(STEP_H+STEP_G)
    w = cw_ - 16
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(x, y, w, STEP_H, bg, bd, r=5))
    # ICON at x+18 (circle center), y+16
    svg.append(T(x+18, y+16, icon, 12, fg))
    # NAME at x+40, y+17
    svg.append(T(x+40, y+17, name, 9, fg, True))
    # SUB at x+40, y+31
    svg.append(T(x+40, y+31, sub, 7.5, C['muted']))
    if row < 6:
        svg.append(L(x+w/2, y+STEP_H, x+w/2, y+STEP_H+STEP_G, C['market_fg'], sw=1.5))

# 08:00 pipeline (P1X, P1W)
B=[('①','download_twse_tdcc.py','TWSE 日成交 + TDCC','market'),
   ('②','download_institutional.py','FinMind 法人日報告','market'),
   ('③','download_margin.py','融資融券（49檔）','market'),
   ('④','twse_whale_analysis.py','大戶 + 法人流向','agent'),
   ('⑤','stock_picker.py','Growth 選股','growth'),
   ('⑥','supply_chain_scanner.py','供應鏈異動偵測','growth'),
   ('⑦','enhanced_backtest.py','產業輪動回測','backup')]
for i,(ic,n,s,cat) in enumerate(B):
    step_card(P1X, P1W, i, ic, n, s, cat)

# 17:00 pipeline (P2X, P2W)
C2=[('①','download_twse_tdcc.py','TWSE 日成交（收盤）','market'),
    ('②','download_institutional.py','FinMind 法人（收盤）','market'),
    ('③','twse_whale_analysis.py','大戶 + 法人流向','agent'),
    ('④','regime_aware_backtest.py','體制感知回測','backup'),
    ('⑤','build_industry_signals.py','產業信號更新','industry'),
    ('⑥','compute_daily_composite.py','Composite 指標','industry'),
    ('⑦','twse_eps_screener.py','EPS 價值篩選','growth')]
for i,(ic,n,s,cat) in enumerate(C2):
    step_card(P2X, P2W, i, ic, n, s, cat)

# Vertical divider between pipelines
svg.append(L(P1X+P1W+6, Y_PIPE, P1X+P1W+6, Y_GS+GROWTH_H+SA_H+10, C['border'], sw=1))

# ── GROWTH BOX (left col, below triggers) ────────────────────────────────────
svg.append(R(LX+8, GROWTH_Y, LW-16, GROWTH_H, C['growth_bg'], C['growth_bd'], r=6))
svg.append(T(LX+LW/2, GROWTH_Y+16, '🌱 GROWTH', 10, C['growth_fg'], True))
gsteps=[('stock_picker.py','→ 推薦結果 JSON'),
        ('analyze_recommended_stocks.py','→ 分析 → Telegram'),
        ('record_recommendations.py','→ 寫入日誌'),
        ('evaluate_recommendations.py','→ 30天績效評估')]
for j,(n,s) in enumerate(gsteps):
    gy=GROWTH_Y+30+j*32
    svg.append(T(LX+18, gy+8, '• '+n[:20], 8.5, C['growth_fg']))
    svg.append(T(LX+18, gy+20, s, 7.5, C['muted']))
# feedback loop
svg.append(A(f'M{LX+LW-10},{GROWTH_Y+GROWTH_H-10} C{LX+LW+18},{GROWTH_Y+GROWTH_H-10} {LX+LW+18},{GROWTH_Y+10} {LX+LW/2},{GROWTH_Y+10}',
    C['growth_fg'],1.5,True))
svg.append(T(LX+LW+20, GROWTH_Y+GROWTH_H/2, '⟳30d', 8, C['growth_bd']))

# ── STANDALONE BOX ────────────────────────────────────────────────────────────
svg.append(R(LX+8, SA_Y, LW-16, SA_H, C['standalone_bg'], C['standalone_bd'], r=6))
svg.append(T(LX+LW/2, SA_Y+14, '🔧 STANDALONE', 10, C['standalone_fg'], True))
sasteps=[('forex_report.py','14:30外匯'),('full_backup.py','週日備份'),
         ('monthly_watchlist_rebalance.py','月重測'),('recalibrate_industry_weights.py','月底權重'),
         ('daily_email_check.py','09:00檢查'),('check_github_issues.py','GitHub'),
         ('weekday_us_stock_news_scan','20:00美股'),('download_tw_holidays.py','每年7月')]
for j,(n,s) in enumerate(sasteps):
    sy=SA_Y+28+j*15
    svg.append(T(LX+18, sy+6, '• '+n[:22], 8, C['standalone_fg']))

# ── DATA STORES (2×2 grid, right side) ─────────────────────────────────────
ds_groups_data=[
    ('📦市場','market',['TWSE_MI_INDEX/*.csv','TDCC_OD_1-5/*.csv','TDCC_Prev/','Margin/*.json','FinMind_Inst/*.json','StockIndustry.json']),
    ('📋名單','list',['StockList.csv','WatchList.csv','inst_full_history.json','indicators_history.csv','backtest_results.csv']),
    ('🏭產業','industry',['industry_signals.json','industry_flow_*.txt','WhaleReport_*.txt','indicators_*.csv','WhaleReport/*.txt']),
    ('📝報告','report',['stock_picker_recommend.json','recommendations_log.jsonl','supply_chain_alerts.json','reports/whale.txt']),
]
ITEM_H = 14
for k,(gname,cat,items) in enumerate(ds_groups_data):
    (gx,gy)=((DS[k][2],DS[k][3]))
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    gh=22+len(items)*ITEM_H+8
    svg.append(R(gx, gy, DS_GW, gh, bg, bd, r=4))
    svg.append(T(gx+DS_GW/2, gy+13, gname, 9, fg, True))
    for m,item in enumerate(items):
        svg.append(T(gx+10, gy+24+m*ITEM_H, item[:26], 8, fg))

# ── FOOTER ───────────────────────────────────────────────────────────────────
svg.append(R(0, Y_FOOT, W, H_FOOT, C['card'], C['border'], r=0))
svg.append(T(W/2, Y_FOOT+22, 'Hermes Cron  ×  Scripts  ×  Data Files  ×  自循環成長機制    |    17 Cron Jobs  •  31 Scripts  •  20+ Data Stores', 9, C['muted']))

svg_el = '\n'.join(svg)
svg_tag = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Arial" background="{C["bg"]}">\n{svg_el}\n</svg>'

html = f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>台股排程系統全景地圖 v5</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#0f172a;min-height:100vh;display:flex;flex-direction:column;align-items:center;padding:10px}}
.header{{text-align:center;margin-bottom:8px}}
.header h1{{color:#f8fafc;font-size:20px;font-family:Arial;font-weight:700}}
.header p{{color:#64748b;font-size:12px;font-family:Arial;margin-top:4px}}
.wrap{{background:#0f172a;border-radius:10px;overflow:auto;max-height:96vh;width:100%;
       box-shadow:0 4px 24px rgba(0,0,0,0.5)}}
.wrap svg{{display:block;width:100%;height:auto;max-height:96vh}}
.footer{{color:#475569;font-size:10px;font-family:Arial;text-align:center;margin-top:8px}}
</style>
</head>
<body>
<div class="header">
  <h1>📊 台股排程系統全景地圖（v5 流程圖版）</h1>
  <p>Cron Jobs × Scripts × Data Files × 自循環成長機制</p>
</div>
<div class="wrap">
{svg_tag}
</div>
<div class="footer">Hermes Agent 小秘書  •  17 Cron Jobs  •  31 Scripts  •  20+ Data Stores</div>
</body>
</html>'''

OUT.write_text(html, encoding='utf-8')
print(f"Saved: {OUT}  ({len(html):,} bytes)")
