#!/usr/bin/env python3
"""Generate a non-overlapping grid-based SVG flowchart."""
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart_v2.html')

PALETTE = {
    'bg':           '#0f172a',
    'card_bg':      '#1e293b',
    'border':       '#334155',
    'text':         '#f1f5f9',
    'muted':        '#64748b',
    'time_bg':      '#1d3a5f', 'time_fg':   '#60a5fa', 'time_border':   '#3b82f6',
    'growth_bg':    '#1a3a2a', 'growth_fg': '#4ade80', 'growth_border': '#22c55e',
    'backup_bg':    '#2a1a3a', 'backup_fg': '#c084fc', 'backup_border': '#a855f7',
    'standalone_bg':'#3a2a1a', 'standalone_fg':'#fb923c','standalone_border':'#f97316',
    'agent_bg':     '#1a3a3a', 'agent_fg':  '#2dd4bf', 'agent_border':  '#14b8a6',
    'report_bg':    '#3a3a1a', 'report_fg': '#fbbf24', 'report_border': '#f59e0b',
    'market_bg':    '#2a2a3a', 'market_fg': '#94a3b8', 'market_border': '#64748b',
    'list_bg':      '#1a2a3a', 'list_fg':   '#38bdf8', 'list_border':   '#0ea5e9',
    'industry_bg':  '#2a1a3a', 'industry_fg':'#a78bfa','industry_border':'#8b5cf6',
    'indicator_bg': '#3a1a2a', 'indicator_fg':'#fb7185','indicator_border':'#f43f5e',
    'ok':    '#22c55e',
    'error': '#ef4444',
    'paused': '#94a3b8',
    'arr_cron':   '#6366f1',
    'arr_script': '#10b981',
}
C = PALETTE

def R(x, y, w, h, bg, bc=None, sw=1.5, r=5):
    bc = bc or bg
    return f'<rect x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" rx="{r}" fill="{bg}" stroke="{bc}" stroke-width="{sw}"/>'

def T(x, y, s, size=10, color='#f1f5f9', bold=False, anchor='middle'):
    w = 'font-weight="700"' if bold else ''
    return f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{size}" fill="{color}" font-family="monospace" {w}>{s}</text>'

def LINE(x1,y1,x2,y2,color,sw=1.5,dash=False):
    d = 'stroke-dasharray="5,3"' if dash else ''
    return f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{color}" stroke-width="{sw}" {d} marker-end="url(#arr)"/>'

def PATH(points, color, sw=1.8, dash=False):
    d = ' '.join(f'{"M" if i==0 else "L"}{x:.0f},{y:.0f}' for i,(x,y) in enumerate(points))
    dash_attr = 'stroke-dasharray="5,3"' if dash else ''
    return f'<path d="{d}" stroke="{color}" stroke-width="{sw}" fill="none" {dash_attr} marker-end="url(#arr)"/>'

W, H = 1600, 3100
PAD = 20

COL = {
    'A': (20,  200),
    'B': (240, 430),
    'C': (690, 430),
    'D': (1140, 200),
    'E': (1360, 220),
}
def cx(c): return COL[c][0]
def cw(c): return COL[c][1]
def cx2(c): return cx(c)+cw(c)

ROW_TITLE   = 0
H_TITLE     = 60
ROW_LEGEND  = ROW_TITLE + H_TITLE
H_LEGEND    = 40
ROW_PIPE    = ROW_LEGEND + H_LEGEND
H_PIPE_HEAD = 35
ROW_STEP0   = ROW_PIPE + H_PIPE_HEAD
STEP_H      = 52
STEP_GAP    = 10

svg = []
svg.append("""<defs>
<marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
  <path d="M0,0 L0,6 L8,3 z" fill="#64748b"/>
</marker>
</defs>""")

svg.append(R(0, 0, W, H, C['bg']))
svg.append(R(0, ROW_TITLE, W, H_TITLE, C['card_bg'], C['border'], r=0))
svg.append(T(W/2, ROW_TITLE+22, '台股排程系統  x  生產者 → 消費者  Flow Map', 17, C['text'], True))
svg.append(T(W/2, ROW_TITLE+46, 'Hermes Cron Jobs  |  Scripts  |  Data Files  x  自循環成長機制', 11, C['muted']))

ly = ROW_LEGEND
svg.append(R(PAD, ly, W-2*PAD, H_LEGEND, C['card_bg'], C['border'], r=6))
legend_items = [
    ('time_bg','日排程'),('growth_bg','成長'),('backup_bg','系統'),('agent_bg','Agent'),
    ('standalone_bg','Standalone'),('market_bg','市場'),('list_bg','名單'),('industry_bg','產業'),('indicator_bg','指標'),('report_bg','報告'),
]
for i,(bg,lbl) in enumerate(legend_items):
    bx = PAD+15+i*150
    svg.append(R(bx, ly+10, 12, 12, C[bg], C[bg.replace('_bg','_border')], r=3, sw=1))
    svg.append(T(bx+18, ly+16, lbl, 9, C['muted']))

ch = ROW_PIPE
svg.append(R(PAD, ch, W-2*PAD, H_PIPE_HEAD, C['card_bg'], C['border'], r=4))
col_headers = [
    ('A','⏰ CRON 觸發器','time_fg'),
    ('B','🌅 晨報管線 08:00','time_fg'),
    ('C','🌆 17:00 管線','standalone_fg'),
    ('D','🌱 成長 + 獨立','growth_fg'),
    ('E','💾 DATA STORES','market_fg'),
]
for cid,lbl,ck in col_headers:
    svg.append(T(cx(cid)+cw(cid)/2, ch+H_PIPE_HEAD/2, lbl, 10, C[ck], True))

for cid in ['B','C','D','E']:
    svg.append(LINE(cx(cid), ch, cx(cid), 2900, C['border'], sw=1))

def step_card(cid, row, icon, name, sub, cat):
    x = cx(cid)+5
    y = ROW_STEP0 + row*(STEP_H+STEP_GAP)
    w = cw(cid)-10
    bg = C.get(f'{cat}_bg', C['card_bg'])
    fg = C.get(f'{cat}_fg', C['text'])
    bc = C.get(f'{cat}_border', C['border'])
    svg.append(R(x, y, w, STEP_H, bg, bc, r=5))
    svg.append(T(x+16, y+14, icon, 12, fg))
    svg.append(T(x+16, y+30, name[:28], 9, fg, True))
    svg.append(T(x+16, y+44, sub[:32], 8, C['muted']))
    if row < 5:
        ax = x+w/2
        svg.append(LINE(ax, y+STEP_H, ax, y+STEP_H+STEP_GAP, C['arr_script'], sw=1.5))

pipe_b = [
    ('①','download_twse_tdcc.py','TWSE日成交+TDCC','market'),
    ('②','download_institutional.py','FinMind法人日報告','market'),
    ('③','download_margin.py','融資融券(49檔)','market'),
    ('④','twse_whale_analysis.py','大戶+法人流向','agent'),
    ('⑤','stock_picker.py','Growth選股','growth'),
    ('⑥','supply_chain_scanner.py','供應鏈異動','growth'),
]
for i,(ic,n,s,cat) in enumerate(pipe_b):
    step_card('B',i,ic,n,s,cat)

pipe_c = [
    ('①','download_twse_tdcc.py','TWSE日成交(收盤)','market'),
    ('②','download_institutional.py','FinMind法人(收盤)','market'),
    ('③','twse_whale_analysis.py','大戶+法人流向','agent'),
    ('④','enhanced_backtest.py','產業輪動回測','backup'),
    ('⑤','regime_aware_backtest.py','體制感知回測','backup'),
    ('⑥','build_industry_signals.py','產業信號更新','industry'),
]
for i,(ic,n,s,cat) in enumerate(pipe_c):
    step_card('C',i,ic,n,s,cat)

dx = cx('D')+5
dy = ROW_STEP0
growth_h = 130
svg.append(R(dx-5, dy, cw('D'), growth_h, C['growth_bg'], C['growth_border'], r=5))
svg.append(T(dx+cw('D')/2-5, dy+14, '🌱 GROWTH', 9, C['growth_fg'], True))
gsteps = [
    ('stock_picker.py','產出推薦JSON'),
    ('analyze_recommended_stocks.py','→Telegram'),
    ('record_recommendations.py','寫入日誌'),
    ('evaluate_recommendations.py','30天評估'),
]
for j,(n,s) in enumerate(gsteps):
    gy = dy+24+j*24
    svg.append(T(dx+8, gy+7, '• '+n[:20], 8, C['growth_fg']))
    svg.append(T(dx+8, gy+18, s, 7, C['muted']))
svg.append(PATH([(dx+cw('D')-8,dy+growth_h-8),(dx+cw('D')+12,dy+growth_h-8),(dx+cw('D')+12,dy+8),(dx+cw('D')/2,dy+8)], C['growth_fg'], sw=1.5, dash=True))

sa_y = dy+growth_h+12
sa_h = 170
svg.append(R(dx-5, sa_y, cw('D'), sa_h, C['standalone_bg'], C['standalone_border'], r=5))
svg.append(T(dx+cw('D')/2-5, sa_y+14, '🔧 STANDALONE', 9, C['standalone_fg'], True))
sasteps = [
    ('forex_report.py','14:30外匯'),
    ('full_backup.py','週日備份'),
    ('monthly_watchlist_rebalance.py','月重測'),
    ('recalibrate_industry_weights.py','月底權重'),
    ('daily_email_check.py','09:00檢查'),
    ('check_github_issues.py','GitHub'),
    ('weekday_us_stock_news_scan','20:00美股'),
    ('download_tw_holidays.py','每年7月'),
]
for j,(n,s) in enumerate(sasteps):
    sy = sa_y+26+j*17
    svg.append(T(dx+8, sy+6, '• '+n[:20], 8, C['standalone_fg']))

ex = cx('E')+5
ey = ROW_STEP0
ds_groups = [
    ('📦市場','market',['TWSE_MI_INDEX/*.csv','TDCC_OD_1-5/*.csv','TDCC_Prev/','Margin/*.json','FinMind_Inst/*.json']),
    ('📋名單','list',['StockList.csv','WatchList.csv','StockIndustry.json','inst_full_history.json','indicators_history.csv']),
    ('🏭產業','industry',['industry_signals.json','industry_flow_*.txt','WhaleReport_*.txt','indicators_*.csv']),
    ('📝報告','report',['stock_picker_recommend.json','recommendations_log.jsonl','supply_chain_alerts.json','reports/whale.txt']),
]
for gname,cat,items in ds_groups:
    bg = C.get(f'{cat}_bg',C['card_bg'])
    fg = C.get(f'{cat}_fg',C['text'])
    bc = C.get(f'{cat}_border',C['border'])
    gh = 20+len(items)*17+6
    svg.append(R(ex-5, ey, cw('E'), gh, bg, bc, r=4))
    svg.append(T(ex+cw('E')/2-5, ey+13, gname, 8, fg, True))
    for k,item in enumerate(items):
        svg.append(T(ex+5, ey+22+k*17, item[:26], 7.5, fg))
    ey += gh+6

ax = cx('A')+5
ay = ROW_STEP0
TRIG_H = 37
TRIG_GAP = 6
triggers = [
    ('⏰08:00','台股晨報整合','time','ok'),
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
for i,(time,name,cat,status) in enumerate(triggers):
    sub_col = 0 if i < half else 1
    sub_row = i if i < half else i-half
    tx = ax + sub_col*(cw('A')//2)
    ty = ay + sub_row*(TRIG_H+TRIG_GAP)
    bg = C.get(f'{cat}_bg',C['card_bg'])
    fg = C.get(f'{cat}_fg',C['text'])
    bc = C.get(f'{cat}_border',C['border'])
    svg.append(R(tx, ty, cw('A')//2-6, TRIG_H, bg, bc, r=4))
    svg.append(T(tx+cw('A')//4-3, ty+12, time[:8], 7.5, fg))
    svg.append(T(tx+cw('A')//4-3, ty+27, name[:16], 8.5, fg, True))
    sc = C.get(status,'#94a3b8')
    svg.append(f'<circle cx="{tx+cw("A")//2-14}" cy="{ty+9}" r="4" fill="{sc}"/>')

fy = H-35
svg.append(R(0, fy, W, 35, C['card_bg'], C['border'], r=0))
svg.append(T(W/2, fy+18, 'Hermes Cron  x  Scripts  x  Data Files  x  自循環成長機制    |    20 Cron Jobs  •  31 Scripts  •  20+ Data Stores', 9, C['muted']))

svg_elems = '\n'.join(svg)
svg_tag = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="monospace" background="{C["bg"]}">\n{svg_elems}\n</svg>'

html = f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>台股排程系統全景地圖 v2</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0f172a; min-height: 100vh; display: flex; flex-direction: column; align-items: center; padding: 16px; }}
  .header {{ text-align: center; margin-bottom: 14px; }}
  .header h1 {{ color: #f8fafc; font-size: 20px; font-family: monospace; font-weight: 700; }}
  .header p {{ color: #64748b; font-size: 12px; font-family: monospace; margin-top: 4px; }}
  .svg-wrap {{ background: #0f172a; border-radius: 10px; overflow: auto; max-height: 92vh; width: 100%; box-shadow: 0 4px 24px rgba(0,0,0,0.5); }}
  .svg-wrap svg {{ display: block; width: 100%; height: auto; }}
  .footer {{ color: #475569; font-size: 11px; font-family: monospace; text-align: center; margin-top: 10px; }}
</style>
</head>
<body>
<div class="header">
  <h1>📊 台股排程系統全景地圖（v2 流程圖版）</h1>
  <p>Cron Jobs × Scripts × Data Files × 自循環成長機制</p>
</div>
<div class="svg-wrap">
{svg_tag}
</div>
<div class="footer">Hermes Agent 小秘書  •  20 Cron Jobs  •  31 Scripts  •  20+ Data Stores</div>
</body>
</html>'''

OUT.write_text(html, encoding='utf-8')
print(f"Saved: {OUT}")
print(f"HTML: {len(html):,} bytes  |  SVG elements: {svg_elems.count(chr(60))}")
