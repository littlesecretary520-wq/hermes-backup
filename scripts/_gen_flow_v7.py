#!/usr/bin/env python3
"""Generate SVG flowchart with JS pan-zoom inside SVG."""
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart_v7.html')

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

def R(x,y,w,h,bg,bd=None,sw=2,r=6):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{bg}" stroke="{bd or bg}" stroke-width="{sw}"/>'

def T(x,y,s,sz=14,col='#f1f5f9',bold=False,anchor='middle'):
    fw=' font-weight="bold"' if bold else''
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{sz}" fill="{col}" font-family="Arial"{fw}>{s}</text>'

def L(x1,y1,x2,y2,col,sw=2,dash=False):
    d='stroke-dasharray="6,4"' if dash else''
    return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{col}" stroke-width="{sw}" {d} marker-end="url(#arr)"/>'

def A(poly,col,sw=2,dash=False):
    d='stroke-dasharray="6,4"' if dash else''
    return f'<path d="{poly}" stroke="{col}" stroke-width="{sw}" fill="none" {d} marker-end="url(#arr)"/>'

# ── VIEWPORT ─────────────────────────────────────────────────────────────────
W,H = 2400, 1650

# ── LAYOUT ──────────────────────────────────────────────────────────────────
PAD=20

LX=PAD;   LW=300
PGX=LX+LW+PAD;  PGW=1160
DSX=PGX+PGW+PAD; DSW=820

P1X=PGX;          P1W=560
GAP=40
P2X=PGX+P1W+GAP; P2W=560

Y_TITLE=0;    H_TITLE=80
Y_LEG=80;     H_LEG=36
Y_COLH=116;   H_COLH=34
Y_TRIG=150

TRIG_W=(LW-20)//2
TRIG_H=52;    TRIG_G=7

Y_PIPE=500
STEP_H=62;    STEP_G=8

Y_GS=Y_PIPE+7*(STEP_H+STEP_G)+16
GROWTH_H=210
SA_H=180

DS_GW=(DSW-3*16)//4
DS_GH=210
DS_GAP=16

DS=[
    (DSX,                Y_GS,                   '📦市場','market'),
    (DSX+DS_GW+DS_GAP,   Y_GS,                   '📋名單','list'),
    (DSX,                Y_GS+DS_GH+DS_GAP,       '🏭產業','industry'),
    (DSX+DS_GW+DS_GAP,   Y_GS+DS_GH+DS_GAP,       '📝報告','report'),
]

Y_FOOT=H-44;  H_FOOT=44

svg=[]

svg.append("""<defs>
<marker id="arr" markerWidth="9" markerHeight="9" refX="8" refY="4" orient="auto">
  <path d="M0,0 L0,8 L9,4 z" fill="#475569"/>
</marker>
</defs>""")

svg.append(R(0,0,W,H,C['bg']))

# ── TITLE ────────────────────────────────────────────────────────────────────
svg.append(R(0,Y_TITLE,W,H_TITLE,C['card'],C['border'],r=0))
svg.append(T(W/2,Y_TITLE+26,'台股排程系統  ×  生產者 → 消費者  Flow Map',24,C['text'],True))
svg.append(T(W/2,Y_TITLE+58,'Hermes Cron Jobs  |  Scripts  |  Data Files  ×  自循環成長機制',13,C['muted']))

# ── LEGEND ───────────────────────────────────────────────────────────────────
svg.append(R(PAD,Y_LEG,W-2*PAD,H_LEG,C['card'],C['border'],r=6))
items=[('time_bg','日排程'),('growth_bg','成長'),('backup_bg','系統'),('agent_bg','Agent'),
       ('standalone_bg','Standalone'),('market_bg','市場'),('list_bg','名單'),
       ('industry_bg','產業'),('report_bg','報告')]
for i,(bg,lbl) in enumerate(items):
    bx=PAD+18+i*258
    svg.append(R(bx,Y_LEG+10,14,14,C[bg],C[bg.replace('_bg','_bd')],r=4,sw=2))
    svg.append(T(bx+20,Y_LEG+H_LEG/2,lbl,12,C['muted']))

# ── COLUMN HEADERS ───────────────────────────────────────────────────────────
svg.append(R(PAD,Y_COLH,W-2*PAD,H_COLH,C['card'],C['border'],r=4))
headers=[(LX,LW,'⏰ CRON 觸發器（17個）','time_fg'),
         (PGX,PGW,'🌅 晨報 08:00  ←→  🌆 17:00 管線','muted'),
         (DSX,DSW,'💾 DATA STORES','market_fg')]
for cx_,cw_,lab,ck in headers:
    svg.append(T(cx_+cw_/2,Y_COLH+H_COLH/2,lab,12,C[ck],True))

for vx in [LX+LW,PGX+PGW]:
    svg.append(L(vx,Y_COLH,vx,H-Y_FOOT-H_LEG-10,C['border'],sw=1.5))

# ── TRIGGER CARDS ─────────────────────────────────────────────────────────────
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
    scol=0 if i<half else 1
    srow=i if i<half else i-half
    tx=LX+8+scol*(TRIG_W+4)
    ty=Y_TRIG+srow*(TRIG_H+TRIG_G)
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(tx,ty,TRIG_W,TRIG_H,bg,bd,r=5))
    svg.append(T(tx+TRIG_W/2,ty+16,tm[:8],10,fg))
    svg.append(T(tx+TRIG_W/2,ty+34,name[:12],11,fg,True))
    svg.append(f'<circle cx="{tx+14}" cy="{ty+12}" r="5" fill="{C.get(st,"#94a3b8")}"/>')

bot_ty=Y_TRIG+half*(TRIG_H+TRIG_G)-TRIG_G
svg.append(L(LX+LW/2,bot_ty+TRIG_H,LX+LW/2,Y_PIPE-12,'#6366f1',2,True))

# ── PIPELINE STEP CARD ───────────────────────────────────────────────────────
def step_card(col_x,cw_,row,icon,name,sub,cat):
    x=col_x+10
    y=Y_PIPE+row*(STEP_H+STEP_G)
    w=cw_-20
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    svg.append(R(x,y,w,STEP_H,bg,bd,r=6))
    svg.append(T(x+22,y+21,icon,14,fg))
    svg.append(T(x+50,y+22,name,11.5,fg,True))
    svg.append(T(x+50,y+42,sub,9.5,C['muted']))
    if row<6:
        svg.append(L(x+w/2,y+STEP_H,x+w/2,y+STEP_H+STEP_G,C['market_fg'],sw=1.8))

B=[('①','download_twse_tdcc.py','TWSE 日成交 + TDCC','market'),
   ('②','download_institutional.py','FinMind 法人日報告','market'),
   ('③','download_margin.py','融資融券（49檔）','market'),
   ('④','twse_whale_analysis.py','大戶 + 法人流向','agent'),
   ('⑤','stock_picker.py','Growth 選股','growth'),
   ('⑥','supply_chain_scanner.py','供應鏈異動偵測','growth'),
   ('⑦','enhanced_backtest.py','產業輪動回測','backup')]
for i,(ic,n,s,cat) in enumerate(B):
    step_card(P1X,P1W,i,ic,n,s,cat)

C2=[('①','download_twse_tdcc.py','TWSE 日成交（收盤）','market'),
    ('②','download_institutional.py','FinMind 法人（收盤）','market'),
    ('③','twse_whale_analysis.py','大戶 + 法人流向','agent'),
    ('④','regime_aware_backtest.py','體制感知回測','backup'),
    ('⑤','build_industry_signals.py','產業信號更新','industry'),
    ('⑥','compute_daily_composite.py','Composite 指標','industry'),
    ('⑦','twse_eps_screener.py','EPS 價值篩選','growth')]
for i,(ic,n,s,cat) in enumerate(C2):
    step_card(P2X,P2W,i,ic,n,s,cat)

svg.append(L(P1X+P1W+20,Y_PIPE,P1X+P1W+20,H-Y_FOOT-10,C['border'],sw=1.5))

# ── GROWTH BOX ───────────────────────────────────────────────────────────────
gx=LX+10; gy=Y_GS
svg.append(R(gx,gy,LW-20,GROWTH_H,C['growth_bg'],C['growth_bd'],r=7))
svg.append(T(LX+LW/2,gy+20,'🌱 GROWTH',13,C['growth_fg'],True))
gsteps=[('stock_picker.py','→ 推薦結果 JSON'),
        ('analyze_recommended_stocks.py','→ 分析 → Telegram'),
        ('record_recommendations.py','→ 寫入日誌'),
        ('evaluate_recommendations.py','→ 30天績效評估')]
for j,(n,s) in enumerate(gsteps):
    gy2=gy+38+j*42
    svg.append(T(gx+18,gy2+10,'• '+n[:22],11,C['growth_fg']))
    svg.append(T(gx+18,gy2+26,s,10,C['muted']))
svg.append(A(f'M{gx+LW-20-14},{gy+GROWTH_H-14} C{gx+LW-20+30},{gy+GROWTH_H-14} {gx+LW-20+30},{gy+14} {LX+LW/2},{gy+14}',
    C['growth_fg'],2,True))
svg.append(T(gx+LW-20+32,gy+GROWTH_H/2,'⟳30d',11,C['growth_bd']))

# ── STANDALONE BOX ───────────────────────────────────────────────────────────
sa_y=Y_GS+GROWTH_H+12
svg.append(R(gx,sa_y,LW-20,SA_H,C['standalone_bg'],C['standalone_bd'],r=7))
svg.append(T(LX+LW/2,sa_y+20,'🔧 STANDALONE',13,C['standalone_fg'],True))
sasteps=[('forex_report.py','14:30外匯報告'),
         ('full_backup.py','週日 22:00 備份'),
         ('monthly_watchlist_rebalance.py','月重測 WatchList'),
         ('recalibrate_industry_weights.py','月底產業權重'),
         ('daily_email_check.py','09:00邮件检查'),
         ('check_github_issues.py','GitHub Issues'),
         ('weekday_us_stock_news_scan','20:00美股新聞'),
         ('download_tw_holidays.py','每年7月 假日表')]
for j,(n,s) in enumerate(sasteps):
    sy=sa_y+38+j*18
    svg.append(T(gx+18,sy+8,'• '+n[:24],10.5,C['standalone_fg']))

# ── DATA STORES 2×2 ─────────────────────────────────────────────────────────
ds_data=[
    ('📦市場','market',['TWSE_MI_INDEX/*.csv','TDCC_OD_1-5/*.csv','TDCC_Prev/','Margin/*.json','FinMind_Inst/*.json','StockIndustry.json']),
    ('📋名單','list',['StockList.csv','WatchList.csv','inst_full_history.json','indicators_history.csv','backtest_results.csv']),
    ('🏭產業','industry',['industry_signals.json','industry_flow_*.txt','WhaleReport/*.txt','indicators_*.csv']),
    ('📝報告','report',['stock_picker_recommend.json','recommendations_log.jsonl','supply_chain_alerts.json','reports/whale.txt']),
]
ITEM_H=19
for k,(gname,cat,items) in enumerate(ds_data):
    (gx2,gy2)=(DS[k][0],DS[k][1])
    bg=C.get(f'{cat}_bg',C['card']); fg=C.get(f'{cat}_fg',C['text']); bd=C.get(f'{cat}_bd',C['border'])
    gh=28+len(items)*ITEM_H+10
    svg.append(R(gx2,gy2,DS_GW,gh,bg,bd,r=5))
    svg.append(T(gx2+DS_GW/2,gy2+18,gname,12,fg,True))
    for m,item in enumerate(items):
        svg.append(T(gx2+14,gy2+32+m*ITEM_H,item[:32],10.5,fg))

# ── FOOTER ──────────────────────────────────────────────────────────────────
svg.append(R(0,Y_FOOT,W,H_FOOT,C['card'],C['border'],r=0))
svg.append(T(W/2,Y_FOOT+24,'Hermes Cron  ×  Scripts  ×  Data Files  ×  自循環成長機制    |    17 Cron Jobs  •  31 Scripts  •  20+ Data Stores',11,C['muted']))

svg_el='\n'.join(svg)

# ── SVG with pan-zoom JS ────────────────────────────────────────────────────
svg_with_js = f'''<svg xmlns="http://www.w3.org/2000/svg" id="main-svg" viewBox="0 0 {W} {H}"
  style="display:block;width:100%;height:100%;cursor:grab"
  font-family="Arial">
{svg_el}
<script type="text/javascript"><![CDATA[
var svg=document.getElementById('main-svg');
var isPanning=false, startX=0, startY=0, viewBox=[0,0,{W},{H}];
var scale=1, minScale=0.25, maxScale=5;

function applyViewBox(){{
  svg.setAttribute('viewBox',viewBox[0]+' '+viewBox[1]+' '+viewBox[2]+' '+viewBox[3]);
}}

svg.addEventListener('mousedown',function(e){{
  if(e.button!==0)return;
  isPanning=true; startX=e.clientX; startY=e.clientY;
  svg.style.cursor='grabbing';
  e.preventDefault();
}});
svg.addEventListener('mousemove',function(e){{
  if(!isPanning)return;
  var dx=(e.clientX-startX)*(viewBox[2]/svg.clientWidth);
  var dy=(e.clientY-startY)*(viewBox[3]/svg.clientHeight);
  viewBox[0]-=dx; viewBox[1]-=dy;
  startX=e.clientX; startY=e.clientY;
  applyViewBox();
}});
svg.addEventListener('mouseup',function(){{isPanning=false; svg.style.cursor='grab';}});
svg.addEventListener('mouseleave',function(){{isPanning=false; svg.style.cursor='grab';}});
svg.addEventListener('wheel',function(e){{
  e.preventDefault();
  var rect=svg.getBoundingClientRect();
  var mouseX=e.clientX-rect.left;
  var mouseY=e.clientY-rect.top;
  var svgX=viewBox[0]+(mouseX/rect.width)*viewBox[2];
  var svgY=viewBox[1]+(mouseY/rect.height)*viewBox[3];
  var factor=e.deltaY<0?0.85:1.15;
  var newScale=Math.max(minScale,Math.min(maxScale,scale*factor));
  if(newScale===scale)return;
  var ratio=newScale/scale; scale=newScale;
  viewBox[2]=viewBox[2]*ratio; viewBox[3]=viewBox[3]*ratio;
  viewBox[0]=svgX-(mouseX/rect.width)*viewBox[2];
  viewBox[1]=svgY-(mouseY/rect.height)*viewBox[3];
  applyViewBox();
}},{{passive:false}});
// Touch support
var lastTouchDist=0, lastTouchX=0, lastTouchY=0;
svg.addEventListener('touchstart',function(e){{
  if(e.touches.length===1){{
    isPanning=true; startX=e.touches[0].clientX; startY=e.touches[0].clientY;
    lastTouchX=startX; lastTouchY=startY;
  }}else if(e.touches.length===2){{
    isPanning=false;
    lastTouchDist=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);
    lastTouchX=(e.touches[0].clientX+e.touches[1].clientX)/2;
    lastTouchY=(e.touches[0].clientY+e.touches[1].clientY)/2;
  }}
  e.preventDefault();
}},{{passive:false}});
svg.addEventListener('touchmove',function(e){{
  e.preventDefault();
  if(e.touches.length===1&&isPanning){{
    var dx=(e.touches[0].clientX-startX)*(viewBox[2]/svg.clientWidth);
    var dy=(e.touches[0].clientY-startY)*(viewBox[3]/svg.clientHeight);
    viewBox[0]-=dx; viewBox[1]-=dy;
    startX=e.touches[0].clientX; startY=e.touches[0].clientY;
    applyViewBox();
  }}else if(e.touches.length===2){{
    var dist=Math.hypot(e.touches[0].clientX-e.touches[1].clientX,e.touches[0].clientY-e.touches[1].clientY);
    var midX=(e.touches[0].clientX+e.touches[1].clientX)/2;
    var midY=(e.touches[0].clientY+e.touches[1].clientY)/2;
    var rect=svg.getBoundingClientRect();
    var svgX=viewBox[0]+(midX/rect.width)*viewBox[2];
    var svgY=viewBox[1]+(midY/rect.height)*viewBox[3];
    var factor=dist/lastTouchDist;
    var newScale=Math.max(minScale,Math.min(maxScale,scale*factor));
    if(newScale!==scale){{
      var ratio=newScale/scale; scale=newScale;
      viewBox[2]=viewBox[2]*ratio; viewBox[3]=viewBox[3]*ratio;
      viewBox[0]=svgX-(midX/rect.width)*viewBox[2];
      viewBox[1]=svgY-(midY/rect.height)*viewBox[3];
      applyViewBox();
    }}
    lastTouchDist=dist;
  }}
}},{{passive:false}});
svg.addEventListener('touchend',function(){{isPanning=false;}});
// Double-click to reset
svg.addEventListener('dblclick',function(){{
  scale=1; viewBox=[0,0,{W},{H}]; applyViewBox();
}});
]]></script>
</svg>'''

html=f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>台股排程系統全景地圖 v7</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#0f172a;min-height:100vh;display:flex;flex-direction:column;align-items:center;padding:12px}}
.header{{text-align:center;margin-bottom:10px}}
.header h1{{color:#f8fafc;font-size:22px;font-family:Arial;font-weight:700}}
.header p{{color:#64748b;font-size:12px;font-family:Arial;margin-top:4px}}
.hint{{color:#475569;font-size:11px;font-family:Arial;text-align:center;margin-bottom:10px}}
.hint span{{background:#1e293b;border:1px solid #334155;border-radius:4px;padding:2px 8px;margin:0 4px;white-space:nowrap}}
.wrap{{background:#0f172a;border-radius:12px;overflow:hidden;box-shadow:0 6px 32px rgba(0,0,0,0.6);width:100%;height:calc(100vh-160px)}}
.wrap svg{{display:block;width:100%;height:100%}}
.footer{{color:#475569;font-size:11px;font-family:Arial;text-align:center;margin-top:10px}}
</style>
</head>
<body>
<div class="header">
  <h1>📊 台股排程系統全景地圖（v7 互動版）</h1>
  <p>Cron Jobs × Scripts × Data Files × 自循環成長機制</p>
</div>
<div class="hint">
  <span>🖱 拖曳移動</span>
  <span>🔍 滾輪放大縮小</span>
  <span>👆 雙擊重置</span>
  <span>📱 雙指縮放</span>
</div>
<div class="wrap">
{svg_with_js}
</div>
<div class="footer">Hermes Agent 小秘書  •  17 Cron Jobs  •  31 Scripts  •  20+ Data Stores</div>
</body>
</html>'''

OUT.write_text(html,encoding='utf-8')
print(f"Saved: {OUT}  ({len(html):,} bytes)")
