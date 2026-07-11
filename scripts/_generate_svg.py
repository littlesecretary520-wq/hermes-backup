#!/usr/bin/env python3
"""Generate SVG dependency map of all cron jobs → scripts → data files."""
import json
from pathlib import Path

OUT = Path('C:/Users/Claw/AppData/Local/hermes/scripts/_cron_deps_map.svg')

# ── Data ─────────────────────────────────────────────────────────────────────

JOBS = [
    # (job_id, name, schedule, script, skills, deliver, status, enabled)
    ('ff9e3d6f0d69','台股晨報整合管線（08:00）','0 8 * * 1-5','run_0800_pipeline.py',['terminal'],'origin,telegram:8098495225','error',True),
    ('75e912e2e59b','台股盤前推薦（08:30）','30 8 * * 1-5',None,['terminal'],'origin,telegram:8098495225,line:C82a...','ok',True),
    ('6a4947cc5223','台股17:00分析管線','0 17 * * 1-5','run_1700_analysis_pipeline.py',[],'origin','ok',True),
    ('f329965c9e28','台股大戶動向（08:15）','15 8 * * 1-5',None,['twse-smart-whale'],'telegram:8098495225','ok',True),
    ('870865612531','台股推薦個股深度分析（09:00）','0 9 * * 1-5','analyze_recommended_stocks.py',[],'local','ok',True),
    ('1bb94e613cd7','記錄每日推薦（成長機制）','0 9 * * 1-5','record_recommendations.py',[],'local','ok',True),
    ('47e5644e4a6c','評估30天前推薦績效（成長機制）','0 21 * * *','evaluate_recommendations.py',[],'local','ok',True),
    ('3950efb62407','主要貨幣匯率下午報（14:30）','30 14 * * 1-5','forex_report.py',[],'telegram:8098495225','ok',True),
    ('585e25f97055','每週備份（週日22:00）','0 22 * * 0','full_backup.py',[],'origin','ok',True),
    ('a50554d4882a','FinMind三大法人下載（21:00）','0 21 * * 1-5','download_institutional.py',[],'local','ok',True),
    ('bceb819ddc5d','WatchList每月重測（月底）','0 18 25-31 * *','monthly_watchlist_rebalance.py',[],'origin','ok',True),
    ('6a7a42ddc495','月底產業權重校準','0 17 25-31 * *','recalibrate_industry_weights.py',[],'origin','ok',True),
    ('17693dc7785e','每日邮件检查（09:00）','0 9 * * 1-5','daily_email_check.py',[],'origin','ok',True),
    ('fbb5e0b1d118','GitHub Issues 追蹤','every 720m',None,['hermes-runtime-config'],'origin','ok',True),
    ('66a05dc54596','美股重點新聞（20:00）','0 20 * * 1-5',None,['bx-search','yahoo-finance-stock','taiwan-stock-screener'],'origin','ok',True),
    ('9b3377629e70','下載台灣假日表','0 9 1 7 *','download_tw_holidays.py --retry --retry-delay 60',[],'local',None,True),
    ('bc559f796369','台股晨報新聞掃描（08:00）','0 8 * * 1-5',None,['bx-search','yahoo-finance-stock','taiwan-stock-screener','terminal'],'origin','ok',False),
    ('293b966b1a9a','台股盤前LINE（08:30）','30 8 * * 1-5',None,['bx-search'],'origin,telegram:8098495225,line:C82a...','ok',False),
    ('bdd2e392821d','Morning Report（公司）','0 7 * * 1-5','morning_report.py',[],'telegram:8760030469','ok',False),
]

# Pipeline steps: (script, label)
PIPELINE_0800 = [
    ('download_twse_tdcc.py',     '① 下載 TWSE 日成交'),
    ('download_institutional.py',  '② 下載 FinMind 法人'),
    ('download_margin.py',         '③ 下載融資融券'),
    ('twse_whale_analysis.py',    '④ 大戶與法人流向'),
    ('stock_picker.py',            '⑤ 選股推薦（Growth）'),
    ('supply_chain_scanner.py',    '⑥ 供應鏈異動掃描'),
    ('daily_scan_analyze.py',      '⑦ 技術面+法人面篩選'),
    ('vol_stable_scan.py',         '⑧ 成交量穩定股'),
    ('twse_eps_screener.py',       '⑨ EPS 成長股'),
    ('twse_value_screener.py',     '⑩ 價值型股票'),
    ('limit_up_aftermath.py',      '⑪ 漲停後分析'),
    ('build_indicator_history.py','⑫ 建構技術指標歷史'),
    ('build_industry_signals.py',  '⑬ 建構產業資金流向'),
    ('industry_flow_analysis.py',  '⑭ 產業資金流向分析'),
    ('compute_daily_composite.py', '⑮ 整合技術+產業指標'),
    ('send_whale_telegram.py',     '⑯ 發送大戶報告'),
]

PIPELINE_1700 = [
    ('download_twse_tdcc.py',      '① 下載 TWSE 日成交（收盤）'),
    ('download_institutional.py',   '② 下載 FinMind 法人（收盤）'),
    ('twse_whale_analysis.py',     '③ 大戶與法人流向（收盤）'),
    ('limit_up_aftermath.py',       '④ 漲停後分析（收盤）'),
    ('enhanced_backtest.py',        '⑤ 產業輪動回測'),
    ('regime_aware_backtest.py',    '⑥ 體制感知回測'),
    ('build_indicator_history.py',  '⑦ 更新技術指標歷史'),
    ('build_industry_signals.py',    '⑧ 更新產業信號'),
    ('industry_flow_analysis.py',   '⑨ 產業資金流向分析'),
    ('compute_daily_composite.py',  '⑩ 整合日 Composite'),
    ('backtest_indicators.py',      '⑪ 回測指標分析'),
    ('assemble_1700_report.py',     '⑫ 彙總 17:00 報告'),
]

# Data stores
DATA_STORES = [
    # (id, label, category)
    ('TWSE_MI_INDEX',    'TWSE_MI_INDEX_*.csv\n(TWSE個股日成交)',    'market'),
    ('TDCC_OD_1-5',      'TDCC_OD_1-5_*.csv\n(TDCC持股分級)',       'market'),
    ('TDCC_Prev',         'TDCC_Prev/\n(TDCC上週備份)',              'market'),
    ('Margin',            'Margin/*.json\n(融資融券)',                  'market'),
    ('FinMind_Inst',      'FinMind_Inst/\n(三大法人日報告)',            'market'),
    ('StockList',         'StockList.csv\n(股票白名單)',               'list'),
    ('WatchList',         'WatchList.csv\n(自選股名單)',               'list'),
    ('StockIndustry',     'StockIndustry.json\n(產業分類)',            'industry'),
    ('inst_full_history', 'inst_full_history.json\n(法人歷史快取)',    'indicator'),
    ('indicators_history','indicators_history.csv\n(技術指標歷史)',    'indicator'),
    ('industry_signals',  'industry_signals.json\n(產業信號時序)',     'industry'),
    ('whale_report',      'WhaleReport_*.txt\n(大戶報告)',             'report'),
    ('whale_csv',         'indicators_*.csv\n(大戶分析結果)',         'report'),
    ('stock_picker_json', 'stock_picker_recommend.json\n(推薦結果)',   'report'),
    ('whale_txt',         'reports/whale.txt\n(彙總whale文字)',      'report'),
    ('premarket_txt',     'PREMARKET_FOR_LLM.txt\n(盤前摘要)',       'report'),
    ('supply_chain',      'supply_chain_alerts.json\n(供應鏈異動)',  'report'),
    ('industry_flow_txt', 'industry_flow_*.txt\n(產業流向報告)',      'report'),
    ('recos_log',         'recommendations_log.jsonl\n(推薦日誌)',    'report'),
    ('vol_stable_csv',    'VOL_STABLE_ALERT.csv\n(穩定量警示)',     'report'),
    ('twse_eps_csv',      'TWSE_EPS_Ranking.csv\n(EPS排名)',         'report'),
    ('twse_value_csv',    'TWSE_Value_Stocks.csv\n(價值股排名)',     'report'),
    ('lu_pattern_csv',    'TWSE_LimitUp_Pattern.csv\n(漲停型態)',     'report'),
    ('lu_pattern_txt',    'TWSE_LimitUp_Pattern_Report.txt\n(漲停報告)', 'report'),
]

# ── SVG Layout Constants ──────────────────────────────────────────────────────
W, H = 1600, 2600
COL1_X, COL1_W = 20, 280      # Cron Jobs
COL2_X, COL2_W = 320, 460     # Scripts / Pipelines
COL3_X, COL3_W = 820, 260     # Data Stores
ARROW_COLOR = '#94a3b8'

# ── Color Palette ─────────────────────────────────────────────────────────────
PALETTE = {
    'daily':     ('#1d4ed8','#dbeafe'),  # blue  - 日排程
    'growth':    ('#047857','#d1fae5'),  # green - 成長機制
    'backup':    ('#7c3aed','#ede9fe'),  # purple- 系統/備份
    'standalone':('#c2410c','#ffedd5'),  # orange- Standalone腳本
    'agent':     ('#0f766e','#ccfbf1'),  # teal  - Agent/Skills
    'report':    ('#b45309','#fef3c7'),  # amber - 報告
    'market':    ('#475569','#e2e8f0'),  # slate - 市場數據
    'list':      ('#0e7490','#cffafe'),  # cyan  - 名單
    'industry':  ('#6d28d9','#ede9fe'),  # violet- 產業數據
    'indicator': ('#be123c','#ffe4e6'),  # rose  - 技術指標
}

STATUS_COLOR = {'ok': '#22c55e', 'error': '#ef4444', None: '#94a3b8'}

# ── Build SVG ────────────────────────────────────────────────────────────────
lines = []
def rect(x, y, w, h, fill, stroke='#e2e8f0', stroke_w=1, rx=6, opacity=1.0):
    a = 1 - opacity
    lines.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{stroke_w}" '
                 f'fill-opacity="{1-a}"/>')

def text(x, y, s, size=10, color='#1e293b', align='left', bold=False, valign='middle'):
    anchor = {'left':'start','center':'middle','right':'end'}.get(align,'start')
    weight = 'font-weight="700"' if bold else ''
    lines.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                 f'text-anchor="{anchor}" dominant-baseline="{valign}" '
                 f'font-family="monospace" {weight}>{s}</text>')

def arrow(x1, y1, x2, y2, color=ARROW_COLOR, dashed=False):
    dash = 'stroke-dasharray="4,3"' if dashed else ''
    # Simple direct arrow
    lines.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                 f'stroke="{color}" stroke-width="1.2" {dash} marker-end="url(#arr)"/>')

# Header
rect(0, 0, W, 70, '#1e293b')
text(W/2, 36, '📊 台股排程系統 — 生產者與消費者全景地圖', 18, '#f8fafc', 'center', True)
text(W/2, 58, 'Hermes Cron Jobs  ×  Scripts  ×  Data Files', 11, '#94a3b8', 'center')

# Legend
lx, ly = 20, 85
legends = [
    ('daily',     '日排程 Cron'),
    ('growth',    '成長機制'),
    ('backup',    '系統/備份'),
    ('agent',     'Agent/Skills'),
    ('standalone','Standalone'),
    ('report',    '報告'),
    ('market',    '市場數據'),
    ('list',      '名單'),
    ('industry',  '產業數據'),
    ('indicator', '技術指標'),
]
rect(lx, ly, W-40, 36, '#f8fafc', '#e2e8f0', 1, 4)
text(lx+10, ly+14, '圖例：', 10, '#64748b', bold=True)
for i, (k, label) in enumerate(legends):
    fg, bg = PALETTE[k]
    bx = lx + 80 + i*142
    rect(bx, ly+5, 12, 12, bg, fg, 1, 3)
    text(bx+16, ly+12, label, 9, '#334155')

# ── Column Headers ────────────────────────────────────────────────────────────
y_col = 130
rect(COL1_X, y_col, COL1_W, 32, '#f1f5f9', '#e2e8f0', 1, 4)
text(COL1_X+COL1_W/2, y_col+18, '⏰ CRON JOBS', 11, '#475569', 'center', True)

rect(COL2_X, y_col, COL2_W, 32, '#f1f5f9', '#e2e8f0', 1, 4)
text(COL2_X+COL2_W/2, y_col+18, '🐍 SCRIPTS / PIPELINES', 11, '#475569', 'center', True)

rect(COL3_X, y_col, COL3_W, 32, '#f1f5f9', '#e2e8f0', 1, 4)
text(COL3_X+COL3_W/2, y_col+18, '💾 DATA / REPORTS', 11, '#475569', 'center', True)

# ── Arrow marker ─────────────────────────────────────────────────────────────
lines.insert(0, '''<defs>
<marker id="arr" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
  <path d="M0,0 L0,6 L8,3 z" fill="#94a3b8"/>
</marker>
<marker id="arr2" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto">
  <path d="M0,0 L0,6 L8,3 z" fill="#6366f1"/>
</marker>
</defs>''')

# ── Cron Jobs (left column) ─────────────────────────────────────────────────
y = 175
job_map = {}  # job_name -> (x, y, h) for arrow reference

for (jid, name, schedule, script, skills, deliver, status, enabled) in JOBS:
    cat = 'agent' if skills and len(skills) > 0 else \
          'growth' if '成長' in name or '推薦' in name or '記錄' in name or '評估' in name else \
          'backup' if '備份' in name or 'GitHub' in name else \
          'standalone'
    fg, bg = PALETTE[cat]

    h = 38 if len(name) > 20 else 32
    rect(COL1_X, y, COL1_W, h, bg, fg, 1.5, 5)

    # Status dot
    sc = STATUS_COLOR.get(status, '#94a3b8')
    lines.append(f'<circle cx="{COL1_X+12}" cy="{y+h/2}" r="4" fill="{sc}"/>')

    # Name
    text(COL1_X+20, y+h/2-4, name[:22], 9, '#1e293b', bold=True)
    # Schedule
    text(COL1_X+20, y+h/2+8, schedule[:28], 8, '#64748b')
    # Script name if any
    if script:
        text(COL1_X+COL1_W-6, y+10, script[:28], 7.5, '#94a3b8', 'right')
    # Paused overlay
    if not enabled:
        rect(COL1_X, y, COL1_W, h, '#f1f5f9', '#e2e8f0', 1, 5)
        text(COL1_X+COL1_W/2, y+h/2, '⏸ PAUSED', 9, '#94a3b8', 'center')

    job_map[name] = (COL1_X+COL1_W, y+h/2)
    y += h + 5

# ── Scripts column (middle) ─────────────────────────────────────────────────
# Group: Pipeline 08:00
y = 175
rect(COL2_X, y, COL2_W, 24, '#dbeafe', '#1d4ed8', 1, 4)
text(COL2_X+COL2_W/2, y+15, '🌅 晨報管線 run_0800_pipeline.py', 10, '#1d4ed8', 'center', True)

y += 30
pipe_y_map = {}  # script -> (x, y)

for (script, label) in PIPELINE_0800:
    h = 24
    rect(COL2_X, y, COL2_W, h, '#eff6ff', '#bfdbfe', 1, 4)
    text(COL2_X+8, y+h/2, label, 9, '#1e40af')
    if script:
        text(COL2_X+COL2_W-6, y+4, script[:40], 7.5, '#64748b', 'right')
    pipe_y_map[script] = (COL2_X, y+h/2)
    y += h + 3

# Pipeline 17:00
y += 6
rect(COL2_X, y, COL2_W, 24, '#fef3c7', '#b45309', 1, 4)
text(COL2_X+COL2_W/2, y+15, '🌆 17:00管線 run_1700_analysis_pipeline.py', 10, '#b45309', 'center', True)
y += 30

for (script, label) in PIPELINE_1700:
    h = 22
    rect(COL2_X, y, COL2_W, h, '#fffbeb', '#fde68a', 1, 4)
    text(COL2_X+8, y+h/2, label, 9, '#92400e')
    if script:
        text(COL2_X+COL2_W-6, y+4, script[:40], 7.5, '#92400e', 'right')
    pipe_y_map[script] = (COL2_X, y+h/2)
    y += h + 3

# Standalone scripts group
y += 8
rect(COL2_X, y, COL2_W, 24, '#ede9fe', '#7c3aed', 1, 4)
text(COL2_X+COL2_W/2, y+15, '🔧 Standalone Scripts', 10, '#7c3aed', 'center', True)
y += 30

STANDALONE = [
    ('forex_report.py',              '外匯匯率報告（14:30）'),
    ('full_backup.py',               '系統完整備份（週日22:00）'),
    ('download_institutional.py',    'FinMind三大法人下載（21:00）'),
    ('monthly_watchlist_rebalance.py','WatchList月重測（月底）'),
    ('recalibrate_industry_weights.py','月底產業權重校準'),
    ('daily_email_check.py',        '每日邮件检查（09:00）'),
    ('download_tw_holidays.py',      '下載台灣假日表'),
    ('send_whale_telegram.py',       '發送大戶報告 Telegram'),
    ('twse_whale_analysis.py',      '大戶流向分析（Standalone）'),
    ('stock_picker.py',              '選股推薦（Growth機制）'),
    ('analyze_recommended_stocks.py','個股深度分析（Growth）'),
    ('record_recommendations.py',   '記錄每日推薦（Growth）'),
    ('evaluate_recommendations.py',  '評估30天推薦績效（Growth）'),
    ('check_github_issues.py',       'GitHub Issues 追蹤'),
]

for (script, label) in STANDALONE:
    h = 22
    rect(COL2_X, y, COL2_W, h, '#f5f3ff', '#c4b5fd', 1, 4)
    text(COL2_X+8, y+h/2, label, 9, '#5b21b6')
    text(COL2_X+COL2_W-6, y+4, script[:38], 7.5, '#7c3aed', 'right')
    pipe_y_map[script] = (COL2_X, y+h/2)
    y += h + 3

# ── Data Stores (right column) ───────────────────────────────────────────────
y = 175
categories = {
    'market':    ('📦 市場數據',     '#475569', '#e2e8f0', '#f1f5f9'),
    'list':      ('📋 名單',         '#0e7490', '#cffafe', '#ecfeff'),
    'industry':  ('🏭 產業數據',     '#6d28d9', '#ede9fe', '#f5f3ff'),
    'indicator': ('📊 技術指標',     '#be123c', '#ffe4e6', '#fff1f2'),
    'report':    ('📝 報告',         '#b45309', '#fef3c7', '#fffbeb'),
}

for cat_key, (cat_label, fg, bg_light, bg) in categories.items():
    # Category header
    rect(COL3_X, y, COL3_W, 22, bg_light, fg, 1, 4)
    text(COL3_X+COL3_W/2, y+13, cat_label, 10, fg, 'center', True)
    y += 26

    for (ds_id, ds_label, ds_cat) in DATA_STORES:
        if ds_cat != cat_key:
            continue
        lines_s = ds_label.split('\n')
        h = 34 if len(lines_s) == 2 else 26
        rect(COL3_X, y, COL3_W, h, bg, fg, 1, 4)
        text(COL3_X+8, y+h/2-5, lines_s[0], 9, fg, bold=True)
        if len(lines_s) > 1:
            text(COL3_X+8, y+h/2+8, lines_s[1], 8, '#64748b')
        y += h + 4

    y += 6

# ── Key arrows: Jobs → Scripts ──────────────────────────────────────────────
# Job to script mapping
JOB_TO_SCRIPT = {
    '台股晨報整合管線（08:00）':  'run_0800_pipeline.py',
    '台股17:00分析管線':          'run_1700_analysis_pipeline.py',
    '台股盤前推薦（08:30）':      None,  # Agent job
    '台股大戶動向（08:15）':      None,  # Skills job
    '台股推薦個股深度分析（09:00）':'analyze_recommended_stocks.py',
    '記錄每日推薦（成長機制）':    'record_recommendations.py',
    '評估30天前推薦績效（成長機制）':'evaluate_recommendations.py',
    '主要貨幣匯率下午報（14:30）':'forex_report.py',
    '每週備份（週日22:00）':      'full_backup.py',
    'FinMind三大法人下載（21:00）':'download_institutional.py',
    'WatchList每月重測（月底）':  'monthly_watchlist_rebalance.py',
    '月底產業權重校準':           'recalibrate_industry_weights.py',
    '每日邮件检查（09:00）':      'daily_email_check.py',
    'GitHub Issues 追蹤':         None,  # Skills job
    '美股重點新聞（20:00）':      None,  # Skills job
}

# Arrow from job to script
for (jid, name, schedule, script, skills, deliver, status, enabled) in JOBS:
    if name not in JOB_TO_SCRIPT:
        continue
    target_script = JOB_TO_SCRIPT[name]
    if not target_script or target_script not in pipe_y_map:
        continue
    jx, jy = job_map[name]
    tx, ty = pipe_y_map[target_script]
    # Arrow: right side of job → right side of script group
    # Draw from job box right edge to script box left edge
    lines.append(f'<path d="M{jx},{jy} C{jx+60},{jy} {tx-60},{ty} {tx},{ty}" '
                  f'stroke="#6366f1" stroke-width="1.5" fill="none" '
                  f'strokedasharray="5,3" marker-end="url(#arr2)"/>')

# ── Key arrows: Scripts → Data ───────────────────────────────────────────────
# Define major flows
SCRIPT_TO_DATA = {
    'download_twse_tdcc.py':     ['TWSE_MI_INDEX', 'TDCC_OD_1-5', 'TDCC_Prev'],
    'download_institutional.py':  ['FinMind_Inst'],
    'download_margin.py':         ['Margin'],
    'twse_whale_analysis.py':     ['whale_report', 'whale_csv'],
    'stock_picker.py':            ['stock_picker_json'],
    'supply_chain_scanner.py':    ['supply_chain'],
    'build_indicator_history.py': ['indicators_history', 'inst_full_history'],
    'build_industry_signals.py':  ['inst_full_history', 'industry_signals'],
    'industry_flow_analysis.py':   ['industry_signals', 'industry_flow_txt'],
    'compute_daily_composite.py': ['indicators_history'],
    'send_whale_telegram.py':     ['whale_report'],
    'vol_stable_scan.py':         ['vol_stable_csv'],
    'twse_eps_screener.py':       ['twse_eps_csv'],
    'twse_value_screener.py':     ['twse_value_csv'],
    'limit_up_aftermath.py':      ['lu_pattern_csv', 'lu_pattern_txt'],
    'enhanced_backtest.py':       ['indicators_history', 'inst_full_history'],
    'regime_aware_backtest.py':   ['inst_full_history', 'industry_signals'],
    'backtest_indicators.py':     ['indicators_history'],
    'assemble_1700_report.py':    ['whale_txt'],
    'record_recommendations.py': ['recos_log'],
    'forex_report.py':            ['report'],
}

# Data store Y positions (approximate)
DS_Y = {}
_y = 201  # start after category headers
for cat_key in ['market', 'list', 'industry', 'indicator', 'report']:
    _y += 26  # category header
    for (ds_id, ds_label, ds_cat) in DATA_STORES:
        if ds_cat != cat_key:
            continue
        h = 34 if '\n' in ds_label else 26
        DS_Y[ds_id] = (_y + _y + h) / 2
        _y += h + 4
    _y += 6

def get_ds_x(ds_id):
    return COL3_X + COL3_W  # right edge of data store

# Draw arrows from script right edge to data left edge
for script, data_ids in SCRIPT_TO_DATA.items():
    if script not in pipe_y_map:
        continue
    sx, sy = pipe_y_map[script]
    sx2 = sx + COL2_W
    for ds_id in data_ids:
        if ds_id not in DS_Y:
            continue
        dy = DS_Y[ds_id]
        lines.append(f'<path d="M{sx2},{sy} C{sx2+40},{sy} {COL3_X-20},{dy} {COL3_X},{dy}" '
                     f'stroke="#10b981" stroke-width="1.2" fill="none" '
                     f'stroke-dasharray="3,3" marker-end="url(#arr)"/>')

# ── Footer ────────────────────────────────────────────────────────────────────
rect(0, H-40, W, 40, '#f8fafc', '#e2e8f0', 1)
text(20, H-18, f'Generated: {Path(__file__).name}  •  Hermes Scripts  •  Stock Analysis System',
     9, '#94a3b8')

# ── Assemble ─────────────────────────────────────────────────────────────────
svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
    f'font-family="monospace" background="#ffffff">\n'
    + '\n'.join(lines)
    + '\n</svg>'
)

OUT.write_text(svg, encoding='utf-8')
print(f'Saved to {OUT}')
print(f'Size: {len(svg):,} bytes')
