#!/usr/bin/env python3
"""Generate a proper flowchart-style SVG map of the cron/script system."""
import json
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_flowchart.html')

# ── Color palette ─────────────────────────────────────────────────────────────
C = {
    'bg':           '#f8fafc',
    'panel':        '#ffffff',
    'border':       '#e2e8f0',
    'title_bg':     '#1e293b',
    'title_text':   '#f8fafc',
    'col_hdr_bg':   '#f1f5f9',
    'col_hdr_text': '#475569',
    'time_bg':      '#dbeafe', 'time_fg': '#1d4ed8', 'time_border': '#93c5fd',
    'growth_bg':    '#d1fae5', 'growth_fg': '#047857', 'growth_border': '#6ee7b7',
    'backup_bg':    '#ede9fe', 'backup_fg': '#7c3aed', 'backup_border': '#c4b5fd',
    'standalone_bg': '#ffedd5', 'standalone_fg': '#c2410c', 'standalone_border': '#fdba74',
    'agent_bg':     '#ccfbf1', 'agent_fg': '#0f766e', 'agent_border': '#5eead4',
    'report_bg':    '#fef3c7', 'report_fg': '#b45309', 'report_border': '#fde68a',
    'market_bg':    '#e2e8f0', 'market_fg': '#475569', 'market_border': '#94a3b8',
    'list_bg':      '#cffafe', 'list_fg': '#0e7490', 'list_border': '#67e8f9',
    'industry_bg':  '#ede9fe', 'industry_fg': '#6d28d9', 'industry_border': '#c4b5fd',
    'indicator_bg': '#ffe4e6', 'indicator_fg': '#be123c', 'indicator_border': '#fda4af',
    'ok':    '#22c55e',
    'error': '#ef4444',
    'paused': '#94a3b8',
    'arrow': '#6366f1',
    'flow_arrow': '#10b981',
}

# ── Layout constants ──────────────────────────────────────────────────────────
W, H = 1400, 3200
PADDING = 20
ROW_H = 38
LANE_W = 440
HEADER_H = 70
FOOTER_H = 40
LEGEND_H = 50

# ── Helper drawing functions ──────────────────────────────────────────────────
def rect(x, y, w, h, bg, fg=None, border_color=None, stroke_w=1.5, rx=6, opacity=1.0):
    bc = border_color or (fg or bg)
    alpha = 1 - opacity
    fg_actual = fg or bg
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
            f'fill="{bg}" fill-opacity="{1-alpha}" stroke="{bc}" stroke-width="{stroke_w}"/>')

def text_c(x, y, s, size=10, color='#1e293b', bold=False):
    weight = 'font-weight="700"' if bold else ''
    return (f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="{size}" fill="{color}" font-family="monospace" {weight}>{s}</text>')

def text_l(x, y, s, size=10, color='#1e293b', bold=False):
    weight = 'font-weight="700"' if bold else ''
    return (f'<text x="{x}" y="{y}" text-anchor="start" dominant-baseline="middle" '
            f'font-size="{size}" fill="{color}" font-family="monospace" {weight}>{s}</text>')

def arrow(x1, y1, x2, y2, color, dashed=False, lw=1.5):
    dash = 'stroke-dasharray="5,3"' if dashed else ''
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="{color}" stroke-width="{lw}" {dash} '
            f'marker-end="url(#arr)"/>')

def arrow_path(points, color, dashed=False, lw=1.8):
    dash = 'stroke-dasharray="5,3"' if dashed else ''
    d = ' '.join(f'{"M" if i==0 else "L"}{x:.0f},{y:.0f}' for i,(x,y) in enumerate(points))
    return f'<path d="{d}" stroke="{color}" stroke-width="{lw}" fill="none" {dash} marker-end="url(#arr)"/>'

def curved_arrow(x1, y1, x2, y2, color, dashed=False, lw=1.8):
    dash = 'stroke-dasharray="5,3"' if dashed else ''
    mx = (x1 + x2) / 2
    return (f'<path d="M{x1:.0f},{y1:.0f} C{mx:.0f},{y1:.0f} {mx:.0f},{y2:.0f} {x2:.0f},{y2:.0f}" '
            f'stroke="{color}" stroke-width="{lw}" fill="none" {dash} marker-end="url(#arr)"/>')

# ── Build SVG content ─────────────────────────────────────────────────────────
svg_parts = []

# ── Defs: arrow markers ──────────────────────────────────────────────────────
svg_parts.append("""<defs>
<marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
  <path d="M0,0 L0,6 L8,3 z" fill="#94a3b8"/>
</marker>
<marker id="arr2" markerWidth="10" markerHeight="10" refX="9" refY="4" orient="auto">
  <path d="M0,0 L0,8 L9,4 z" fill="#6366f1"/>
</marker>
<marker id="arr3" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
  <path d="M0,0 L0,6 L8,3 z" fill="#10b981"/>
</marker>
<marker id="dot" markerWidth="6" markerHeight="6" refX="3" refY="3">
  <circle cx="3" cy="3" r="3" fill="#6366f1"/>
</marker>
</defs>""")

# ── Background ─────────────────────────────────────────────────────────────────
svg_parts.append(rect(0, 0, W, H, C['bg']))

# ── Title bar ─────────────────────────────────────────────────────────────────
svg_parts.append(rect(0, 0, W, HEADER_H, C['title_bg']))
svg_parts.append(text_c(W/2, 28, '📊 台股排程系統 — 生產者與消費者 Flow Map', 17, C['title_text'], True))
svg_parts.append(text_c(W/2, 52, 'Hermes Cron Jobs  ▶  Scripts  ▶  Data Files', 11, '#94a3b8'))

# ── Legend ─────────────────────────────────────────────────────────────────────
ly = HEADER_H + 5
svg_parts.append(rect(PADDING, ly, W - 2*PADDING, 36, '#f1f5f9', C['border'], rx=6, stroke_w=1))
items = [
    ('time_bg',     '日排程 Cron'),
    ('growth_bg',   '成長機制'),
    ('backup_bg',   '系統/備份'),
    ('agent_bg',    'Agent/Skills'),
    ('standalone_bg','Standalone'),
    ('market_bg',   '市場數據'),
    ('list_bg',     '名單'),
    ('industry_bg', '產業數據'),
    ('indicator_bg','技術指標'),
    ('report_bg',   '報告'),
]
for i, (bg, label) in enumerate(items):
    bx = PADDING + 15 + i * 133
    svg_parts.append(rect(bx, ly+8, 14, 14, C[bg], C[bg.replace('_bg','_fg')], rx=3, stroke_w=1))
    svg_parts.append(text_l(bx+18, ly+15, label, 9, '#334155'))

# ── Flowchart lanes ─────────────────────────────────────────────────────────────
ly += 46
lane_y = ly

# Lane labels (left strip)
LANE_L = PADDING
LANE_W_L = 40
LANE_C = LANE_L + LANE_W_L  # content starts here
LANE_W_C = 1340

# Column headers
svg_parts.append(rect(LANE_L, lane_y, W - 2*PADDING, 30, C['col_hdr_bg'], C['col_hdr_text'], rx=4, stroke_w=1))

# Sub-headers
sub_cols = [
    (LANE_C,                              '⏰ TIME TRIGGERS',        'time_fg'),
    (LANE_C + LANE_W_C*0.22,             '📦 DATA DOWNLOAD',        'market_fg'),
    (LANE_C + LANE_W_C*0.44,             '🧠 ANALYSIS / FILTER',    'growth_fg'),
    (LANE_C + LANE_W_C*0.66,             '📈 BACKTEST / RESEARCH',  'backup_fg'),
    (LANE_C + LANE_W_C*0.82,             '📤 OUTPUT / REPORTS',     'report_fg'),
]
for sx, label, color_key in sub_cols:
    svg_parts.append(text_c(sx + LANE_W_C*0.11, lane_y + 16, label, 9.5, C[color_key], True))

lane_y += 34

# ─────────────────────────────────────────────────────────────────────────────
# FLOW NODES - organized as swimlane flowchart
# ─────────────────────────────────────────────────────────────────────────────

def node(x, y, w, h, bg, fg, lines, border_color=None, rx=6):
    bc = border_color or fg
    svg_parts.append(rect(x, y, w, h, bg, bc, rx=rx, stroke_w=1.5))
    total = len(lines)
    if total == 1:
        svg_parts.append(text_c(x + w/2, y + h/2, lines[0], 9, fg, True))
    else:
        line_h = min(14, h / total)
        start_y = y + (h - total * line_h) / 2 + line_h * 0.7
        for i, line in enumerate(lines):
            svg_parts.append(text_c(x + w/2, start_y + i * line_h, line, 9, fg))

# ── ROW 1: TIME TRIGGERS (top of flowchart) ──────────────────────────────────
ROW = 52  # node height
GAP = 12  # vertical gap

# Cron Jobs → grouped by time
def draw_trigger(cx, cy, label, times, cat, status='ok'):
    bg = C.get(f'{cat}_bg', '#f1f5f9')
    fg = C.get(f'{cat}_fg', '#475569')
    bc = C.get(f'{cat}_border', '#94a3b8')
    node(cx, cy, 200, ROW, bg, fg, [label, times], bc)
    if status == 'error':
        svg_parts.append(f'<circle cx="{cx+10}" cy="{cy+10}" r="5" fill="{C["error"]}"/>')
    elif status == 'paused':
        svg_parts.append(f'<circle cx="{cx+10}" cy="{cy+10}" r="5" fill="{C["paused"]}"/>')
    return cx + 100, cy + ROW/2  # right-center

def draw_box(cx, cy, w, h, bg, fg, lines, bc=None, rx=6):
    node(cx, cy, w, h, bg, fg, lines, bc or fg, rx)
    return cx + w/2, cy + h/2

# ─── TIME TRIGGERS ────────────────────────────────────────────────────────────
# Left panel: cron job cards stacked vertically
trigger_x = LANE_C + 5
trigger_y = lane_y
trigger_w = 210

jobs = [
    ('🌅', '台股晨報整合管線', '08:00 週一～五', 'time',    'ok'),
    ('🌅', '台股晨報新聞掃描', '08:00 週一～五', 'time',    'paused'),
    ('🌅', '台股大戶動向',     '08:15 週一～五', 'agent',   'ok'),
    ('🌅', '台股盤前LINE',     '08:30 週一～五', 'standalone','ok'),
    ('🌅', '台股盤前推薦',     '08:30 週一～五', 'agent',   'ok'),
    ('🌅', '台股推薦個股分析', '09:00 週一～五', 'growth',  'ok'),
    ('🌅', '記錄每日推薦',     '09:00 週一～五', 'growth',  'ok'),
    ('🌅', '每日邮件检查',     '09:00 週一～五', 'backup',  'ok'),
    ('🟡', '主要貨幣匯率',     '14:30 週一～五', 'standalone','ok'),
    ('🌆', '台股17:00分析',    '17:00 週一～五', 'time',    'ok'),
    ('🌆', 'FinMind法人下載',  '21:00 週一～五', 'market',  'ok'),
    ('📅', 'WatchList月重測',  '每月25-31日',   'growth',  'ok'),
    ('📅', '月底產業權重',     '每月25-31日',   'growth',  'ok'),
    ('📅', '每週備份',         '週日 22:00',    'backup',  'ok'),
    ('🔄', 'GitHub Issues',    '每720分鐘',     'backup',  'ok'),
    ('🌙', '美股重點新聞',     '20:00 週一～五','agent',   'ok'),
    ('📅', '下載台灣假日表',   '每年7月',       'market',  'ok'),
]

# Two-column layout for triggers
col1 = jobs[:9]
col2 = jobs[9:]

x1 = trigger_x
x2 = trigger_x + trigger_w + 10
for i, (ico, name, time, cat, status) in enumerate(col1):
    y = trigger_y + i * (ROW + GAP)
    bg = C.get(f'{cat}_bg', '#f1f5f9')
    fg = C.get(f'{cat}_fg', '#475569')
    bc = C.get(f'{cat}_border', '#94a3b8')
    # Card
    svg_parts.append(rect(x1, y, trigger_w, ROW, bg, bc, rx=5, stroke_w=1.2))
    # Icon
    svg_parts.append(text_c(x1+14, y+ROW/2, ico, 11, fg))
    # Name
    svg_parts.append(text_l(x1+28, y+ROW/2-6, name[:18], 9, fg, True))
    svg_parts.append(text_l(x1+28, y+ROW/2+8, time, 8, '#64748b'))
    # Status dot
    sc = C.get('ok' if status=='ok' else ('error' if status=='error' else 'paused'), '#94a3b8')
    svg_parts.append(f'<circle cx="{x1+trigger_w-10}" cy="{y+10}" r="4" fill="{sc}"/>')

for i, (ico, name, time, cat, status) in enumerate(col2):
    y = trigger_y + i * (ROW + GAP)
    bg = C.get(f'{cat}_bg', '#f1f5f9')
    fg = C.get(f'{cat}_fg', '#475569')
    bc = C.get(f'{cat}_border', '#94a3b8')
    svg_parts.append(rect(x2, y, trigger_w, ROW, bg, bc, rx=5, stroke_w=1.2))
    svg_parts.append(text_c(x2+14, y+ROW/2, ico, 11, fg))
    svg_parts.append(text_l(x2+28, y+ROW/2-6, name[:18], 9, fg, True))
    svg_parts.append(text_l(x2+28, y+ROW/2+8, time, 8, '#64748b'))
    sc = C.get('ok' if status=='ok' else ('error' if status=='error' else 'paused'), '#94a3b8')
    svg_parts.append(f'<circle cx="{x2+trigger_w-10}" cy="{y+10}" r="4" fill="{sc}"/>')

# Vertical divider
div_x = LANE_C + LANE_W_C * 0.21
svg_parts.append(f'<line x1="{div_x}" y1="{lane_y}" x2="{div_x}" y2="{H-FOOTER_H-10}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="4,4"/>')

# Arrow from trigger column → pipeline
arr_start_x = trigger_x + trigger_w
arr_end_x   = div_x + 10
mid_y = trigger_y + 3 * (ROW + GAP) + ROW/2

# Draw "↓ triggers flow into pipeline" annotation
svg_parts.append(text_c(LANE_C + LANE_W_C*0.11, trigger_y - 8, '▼ 生產者', 9, '#64748b'))

# ─── PIPELINE FLOW (middle columns) ──────────────────────────────────────────
pipe_x = div_x + 15
pipe_w = LANE_W_C * 0.78

# Section dividers within pipeline
col_divs = [
    (LANE_C + LANE_W_C * 0.21,  '📦'),
    (LANE_C + LANE_W_C * 0.43,  '🧠'),
    (LANE_C + LANE_W_C * 0.65,  '📈'),
    (LANE_C + LANE_W_C * 0.82,  '📤'),
]

py = lane_y
py += 5

# ── 08:00 Pipeline box ────────────────────────────────────────────────────────
svg_parts.append(rect(pipe_x, py, pipe_w, 18, '#dbeafe', '#1d4ed8', rx=4, stroke_w=1))
svg_parts.append(text_c(pipe_x + pipe_w/2, py+10, '🌅 晨報管線 run_0800_pipeline.py  —  08:00 執行', 9.5, '#1d4ed8', True))
py += 24

# Steps in 4 mini-columns
step_w = (pipe_w - 15) / 4
def mini_node(cx, cy, w, h, bg, fg, line1, line2='', bc=None):
    bc = bc or fg
    svg_parts.append(rect(cx, cy, w, h, bg, bc, rx=4, stroke_w=1))
    if line2:
        svg_parts.append(text_c(cx+w/2, cy+h*0.35, line1, 8.5, fg, True))
        svg_parts.append(text_c(cx+w/2, cy+h*0.7, line2, 7.5, '#64748b'))
    else:
        svg_parts.append(text_c(cx+w/2, cy+h/2, line1, 8.5, fg, True))

steps_row1 = [
    ('time_border', 'time_bg', 'time_fg',
     '① download_twse_tdcc.py', 'TWSE日成交+TDCC'),
    ('market_border', 'market_bg', 'market_fg',
     '② download_institutional.py', 'FinMind法人日報告'),
    ('market_border', 'market_bg', 'market_fg',
     '③ download_margin.py', '融資融券(49檔)'),
    ('growth_border', 'growth_bg', 'growth_fg',
     '④ twse_whale_analysis.py', '大戶+法人流向'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_row1):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42

# Arrows down
for i in range(4):
    sx = pipe_x + i * (step_w + 3) + step_w/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

steps_row2 = [
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑤ stock_picker.py', 'Growth選股'),
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑥ supply_chain_scanner.py', '供應鏈異動'),
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑦ daily_scan_analyze.py', '技術面+法人面'),
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑧ vol_stable_scan.py', '成交量穩定股'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_row2):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (step_w + 3) + step_w/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

steps_row3 = [
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑨ twse_eps_screener.py', 'EPS成長股'),
    ('growth_border', 'growth_bg', 'growth_fg',
     '⑩ twse_value_screener.py', '價值型股票'),
    ('backup_border', 'backup_bg', 'backup_fg',
     '⑪ limit_up_aftermath.py', '漲停後分析'),
    ('industry_border', 'industry_bg', 'industry_fg',
     '⑫ build_indicator_history.py', '技術指標歷史'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_row3):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (step_w + 3) + step_w/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

steps_row4 = [
    ('industry_border', 'industry_bg', 'industry_fg',
     '⑬ build_industry_signals.py', '產業資金流向'),
    ('industry_border', 'industry_bg', 'industry_fg',
     '⑭ industry_flow_analysis.py', '產業流向分析'),
    ('industry_border', 'industry_bg', 'industry_fg',
     '⑮ compute_daily_composite.py', '整合技術+產業'),
    ('report_border', 'report_bg', 'report_fg',
     '⑯ send_whale_telegram.py', '發送Telegram'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_row4):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 50

# ── 17:00 Pipeline box ────────────────────────────────────────────────────────
svg_parts.append(rect(pipe_x, py, pipe_w, 18, '#fef3c7', '#b45309', rx=4, stroke_w=1))
svg_parts.append(text_c(pipe_x + pipe_w/2, py+10, '🌆 17:00分析管線 run_1700_analysis_pipeline.py  —  17:00 執行', 9.5, '#b45309', True))
py += 24

steps_1700_row1 = [
    ('market_border', 'market_bg', 'market_fg', '① download_twse_tdcc.py', 'TWSE日成交(收盤)'),
    ('market_border', 'market_bg', 'market_fg', '② download_institutional.py', 'FinMind法人(收盤)'),
    ('growth_border', 'growth_bg', 'growth_fg', '③ twse_whale_analysis.py', '大戶+法人流向'),
    ('backup_border', 'backup_bg', 'backup_fg', '④ limit_up_aftermath.py', '漲停後分析'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_1700_row1):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (step_w + 3) + step_w/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

steps_1700_row2 = [
    ('backup_border', 'backup_bg', 'backup_fg', '⑤ enhanced_backtest.py', '產業輪動回測'),
    ('backup_border', 'backup_bg', 'backup_fg', '⑥ regime_aware_backtest.py', '體制感知回測'),
    ('industry_border', 'industry_bg', 'industry_fg', '⑦ build_indicator_history.py', '更新技術指標'),
    ('industry_border', 'industry_bg', 'industry_fg', '⑧ build_industry_signals.py', '更新產業信號'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_1700_row2):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (step_w + 3) + step_w/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

steps_1700_row3 = [
    ('industry_border', 'industry_bg', 'industry_fg', '⑨ industry_flow_analysis.py', '產業流向'),
    ('industry_border', 'industry_bg', 'industry_fg', '⑩ compute_daily_composite.py', '整合Composite'),
    ('backup_border', 'backup_bg', 'backup_fg', '⑪ backtest_indicators.py', '回測指標'),
    ('report_border', 'report_bg', 'report_fg', '⑫ assemble_1700_report.py', '彙總報告→Telegram'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(steps_1700_row3):
    sx = pipe_x + i * (step_w + 3)
    mini_node(sx, py, step_w, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 50

# ── Growth Mechanism box ───────────────────────────────────────────────────────
svg_parts.append(rect(pipe_x, py, pipe_w, 18, '#d1fae5', '#047857', rx=4, stroke_w=1))
svg_parts.append(text_c(pipe_x + pipe_w/2, py+10, '🌱 Growth 成長機制  —  自循環反饋系統', 9.5, '#047857', True))
py += 24

growth_steps = [
    ('growth_border', 'growth_bg', 'growth_fg', 'stock_picker.py', '產出 stock_picker_recommend.json'),
    ('growth_border', 'growth_bg', 'growth_fg', 'analyze_recommended_stocks.py', '個股深度分析→Telegram'),
    ('growth_border', 'growth_bg', 'growth_fg', 'record_recommendations.py', '寫入 recommendations_log.jsonl'),
    ('growth_border', 'growth_bg', 'growth_fg', 'evaluate_recommendations.py', '30天後評估績效→Telegram'),
]
gw = (pipe_w - 15) / 4
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(growth_steps):
    sx = pipe_x + i * (gw + 3)
    mini_node(sx, py, gw, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (gw + 3) + gw/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['flow_arrow'], dashed=True))

# Circular feedback arrow (curved back from evaluate → picker)
circ_x1 = pipe_x + 3*(gw+3) + gw
circ_y1 = py
circ_x2 = pipe_x
circ_y2 = py - 42 - 50
svg_parts.append(curved_arrow(circ_x1, circ_y1, circ_x2 + gw/2, circ_y2 + 36, C['flow_arrow'], dashed=True, lw=1.5))
svg_parts.append(text_c((circ_x1+circ_x2)/2, (circ_y1+circ_y2)/2, '🔄 30天反饋', 8, '#10b981'))

py += 50

# ── Standalone Scripts ────────────────────────────────────────────────────────
svg_parts.append(rect(pipe_x, py, pipe_w, 18, '#ede9fe', '#7c3aed', rx=4, stroke_w=1))
svg_parts.append(text_c(pipe_x + pipe_w/2, py+10, '🔧 Standalone Scripts  —  獨立執行腳本', 9.5, '#7c3aed', True))
py += 24

standalone_steps = [
    ('standalone_border','standalone_bg','standalone_fg','forex_report.py','外匯匯率報告→14:30'),
    ('backup_border',   'backup_bg',    'backup_fg',    'full_backup.py',   '完整備份→週日22:00'),
    ('market_border',   'market_bg',    'market_fg',    'download_tw_holidays.py','台灣假日表→每年7月'),
    ('growth_border',   'growth_bg',    'growth_fg',    'monthly_watchlist_rebalance.py','WatchList月重測'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(standalone_steps):
    sx = pipe_x + i * (gw + 3)
    mini_node(sx, py, gw, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 42
for i in range(4):
    sx = pipe_x + i * (gw + 3) + gw/2
    svg_parts.append(arrow(sx, py-6, sx, py, C['arrow']))

standalone_steps2 = [
    ('growth_border',   'growth_bg',    'growth_fg',    'recalibrate_industry_weights.py','月底產業權重'),
    ('backup_border',   'backup_bg',    'backup_fg',    'daily_email_check.py',       '每日邮件检查→09:00'),
    ('backup_border',   'backup_bg',    'backup_fg',    'check_github_issues.py',     'GitHub追蹤→每720m'),
    ('agent_border',    'agent_bg',     'agent_fg',     'weekday_us_stock_news_scan', '美股新聞→20:00'),
]
for i, (bc_key, bg_key, fg_key, s1, s2) in enumerate(standalone_steps2):
    sx = pipe_x + i * (gw + 3)
    mini_node(sx, py, gw, 36, C[bg_key], C[fg_key], s1, s2, C[bc_key])

py += 50

# ── Data Stores (bottom section) ────────────────────────────────────────────────
svg_parts.append(rect(pipe_x, py, pipe_w, 18, '#f1f5f9', '#475569', rx=4, stroke_w=1))
svg_parts.append(text_c(pipe_x + pipe_w/2, py+10, '💾 DATA STORES  —  生產者 → 消費者', 9.5, '#475569', True))
py += 24

# Data stores in 4 columns
ds_col_w = (pipe_w - 15) / 4

def ds_box(cx, cy, w, items, cat):
    bg   = C.get(f'{cat}_bg',   '#f1f5f9')
    fg   = C.get(f'{cat}_fg',   '#475569')
    bc   = C.get(f'{cat}_border','#94a3b8')
    h = 18 + len(items) * 16
    svg_parts.append(rect(cx, cy, w, h, bg, bc, rx=4, stroke_w=1.2))
    svg_parts.append(text_c(cx+w/2, cy+12, cat.upper() if cat else 'DATA', 8, fg, True))
    for j, (label, consumers) in enumerate(items):
        iy = cy + 22 + j * 16
        svg_parts.append(text_l(cx+6, iy, label, 8, fg))
        if consumers:
            svg_parts.append(text_l(cx+6, iy+9, '→ '+consumers, 7, '#94a3b8'))
    return h

ds_col1_items = [
    ('TWSE_MI_INDEX/*.csv', '市場日成交原始檔'),
    ('TDCC_OD_1-5/*.csv', '持股分級1-5'),
    ('TDCC_Prev/', '上週TDCC備份'),
    ('Margin/*.json', '融資融券(FinMind)'),
    ('FinMind_Inst/*.json', '三大法人日報告'),
]
ds_col2_items = [
    ('StockList.csv', '股票白名單'),
    ('WatchList.csv', '自選股名單'),
    ('StockIndustry.json', '產業分類'),
    ('inst_full_history.json', '法人歷史快取'),
    ('indicators_history.csv', '技術指標歷史'),
]
ds_col3_items = [
    ('industry_signals.json', '產業信號時序'),
    ('stock_picker_recommend.json', '推薦結果'),
    ('recommendations_log.jsonl', '推薦日誌'),
    ('supply_chain_alerts.json', '供應鏈異動'),
    ('VOL_STABLE_ALERT.csv', '穩定量警示'),
]
ds_col4_items = [
    ('WhaleReport_*.txt', '大戶報告文字'),
    ('indicators_*.csv', '大戶分析CSV'),
    ('reports/whale.txt', '彙總whale文字'),
    ('PREMARKET_FOR_LLM.txt', '盤前摘要'),
    ('industry_flow_*.txt', '產業流向報告'),
]

for i, items in enumerate([ds_col1_items, ds_col2_items, ds_col3_items, ds_col4_items]):
    sx = pipe_x + i * (ds_col_w + 3)
    ds_box(sx, py, ds_col_w, items, [None,'list','industry','report'][i])

py += ds_box(pipe_x, py, ds_col_w, ds_col1_items, 'market') or 100

# ── Vertical column dividers ───────────────────────────────────────────────────
for pct in [0.21, 0.43, 0.65, 0.82]:
    dx = LANE_C + LANE_W_C * pct
    svg_parts.append(f'<line x1="{dx}" y1="{lane_y}" x2="{dx}" y2="{H-FOOTER_H-10}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="3,3"/>')

# ── Main horizontal flow arrows (trigger → pipeline) ───────────────────────────
# From col1 triggers down to pipeline
# Simple: dashed arrow from right side of trigger panel to pipeline start
arrow_y_start = trigger_y + 2 * (ROW + GAP) + ROW
arrow_y_end   = lane_y + 18
svg_parts.append(curved_arrow(
    trigger_x + trigger_w + 5, arrow_y_start,
    div_x + 8, arrow_y_end,
    C['arrow'], dashed=True, lw=2
))

# ── Footer ─────────────────────────────────────────────────────────────────────
fy = H - FOOTER_H
svg_parts.append(rect(0, fy, W, FOOTER_H, '#f8fafc', '#e2e8f0', stroke_w=1))
svg_parts.append(text_l(PADDING, fy+22, '📊 台股排程系統全景地圖  |  Hermes Cron × Scripts × Data Files  |  20 Cron Jobs  •  31 Scripts  •  20+ Data Stores  •  自循環成長機制', 9, '#94a3b8'))

# ── Assemble SVG ───────────────────────────────────────────────────────────────
svg_content = (
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
    f'font-family="monospace" background="#f8fafc">\n'
    + '\n'.join(svg_parts)
    + '\n</svg>'
)

# ── Build HTML ─────────────────────────────────────────────────────────────────
html = f"""<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>台股排程系統全景地圖｜Hermes Cron Flow Map</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #0f172a; min-height: 100vh; display: flex; flex-direction: column; align-items: center; padding: 20px; }}
  .container {{ max-width: 1500px; width: 100%; }}
  .header {{ text-align: center; margin-bottom: 16px; }}
  .header h1 {{ color: #f8fafc; font-size: 22px; font-family: monospace; font-weight: 700; margin-bottom: 6px; }}
  .header p {{ color: #94a3b8; font-size: 13px; font-family: monospace; }}
  .svg-wrapper {{ background: #f8fafc; border-radius: 12px; overflow: auto; max-height: 90vh; box-shadow: 0 4px 24px rgba(0,0,0,0.4); }}
  .svg-wrapper svg {{ display: block; width: 100%; height: auto; }}
  .footer {{ color: #64748b; font-size: 12px; font-family: monospace; text-align: center; margin-top: 12px; }}
  .footer span {{ color: #94a3b8; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>📊 台股排程系統全景地圖</h1>
    <p>Cron Jobs × Scripts × Data Files × Growth 自循環反饋系統</p>
  </div>
  <div class="svg-wrapper">
{svg_content}
  </div>
  <div class="footer">
    <span>Hermes Agent 小秘書</span>  •  Stock Analysis System  •  20 Cron Jobs  •  31 Scripts  •  20+ Data Stores
  </div>
</div>
</body>
</html>"""

OUT.write_text(html, encoding='utf-8')
print(f"✅ Saved: {OUT}")
print(f"   HTML size: {len(html):,} bytes")
print(f"   SVG elements: {svg_content.count('<rect')+svg_content.count('<path')+svg_content.count('<text')} shapes")
