#!/usr/bin/env python3
"""Generate SVG dependency map of all cron jobs → scripts → files."""
import json, re
from pathlib import Path
from datetime import datetime

SCRIPTS = Path('C:/Users/Claw/AppData/Local/hermes/scripts')
OUT = SCRIPTS / '_cron_deps_map.svg'

# ── 1. Cron jobs ─────────────────────────────────────────────────────────────
JOBS_JSON = Path('C:/Users/Claw/AppData/Local/hermes/cron/jobs.json')
with open(JOBS_JSON) as f:
    jobs = json.load(f)['jobs']

CRON_JOBS = []
for j in jobs:
    sched = j.get('schedule', {})
    expr = sched.get('expr', sched) if isinstance(sched, dict) else sched
    CRON_JOBS.append({
        'id': j.get('id',''),
        'name': j.get('name',''),
        'schedule': expr,
        'script': j.get('script'),
        'skills': j.get('skills', []),
        'enabled': j.get('enabled', False),
        'status': j.get('last_status'),
        'deliver': j.get('deliver',''),
    })

# ── 2. Pipeline step maps ────────────────────────────────────────────────────
PIPELINE_0800 = [
    ('download_twse_tdcc.py',  '下載TWSE日成交'),
    ('download_institutional.py','下載FinMind法人'),
    ('download_margin.py',    '下載融資融券'),
    ('twse_whale_analysis.py','大戶與法人流向分析'),
    ('stock_picker.py',       '選股推薦'),
    ('daily_scan_analyze.py',  '技術面+法人面篩選'),
    ('vol_stable_scan.py',    '成交量穩定股掃描'),
    ('twse_eps_screener.py',  'EPS成長股篩選'),
    ('twse_value_screener.py','價值型股票篩選'),
    ('limit_up_aftermath.py', '漲停後分析'),
    ('supply_chain_scanner.py','供應鏈異動掃描'),
    ('build_indicator_history.py','建構技術指標歷史'),
    ('build_industry_signals.py','建構產業資金流向'),
    ('industry_flow_analysis.py','產業資金流向分析'),
    ('compute_daily_composite.py','整合技術+產業指標'),
    ('send_whale_telegram.py','發送大戶報告'),
]

PIPELINE_1700 = [
    ('download_twse_tdcc.py',  '下載TWSE日成交（收盤）'),
    ('download_institutional.py','下載FinMind法人（收盤）'),
    ('twse_whale_analysis.py', '大戶與法人流向分析'),
    ('limit_up_aftermath.py',  '漲停後分析'),
    ('enhanced_backtest.py',   '產業輪動回測'),
    ('regime_aware_backtest.py','體制感知回測'),
    ('build_indicator_history.py', '更新技術指標歷史'),
    ('build_industry_signals.py',  '更新產業信號'),
    ('industry_flow_analysis.py',   '產業資金流向分析'),
    ('compute_daily_composite.py',  '整合日 Composite'),
    ('backtest_indicators.py',     '回測指標分析'),
    ('assemble_1700_report.py',     '彙總17:00報告'),
]

# ── 3. 產出檔案 → 消費者腳本 ──────────────────────────────────────────────────
FILE_CONSUMERS = {
    'StockList.csv':         ['twse_whale_analysis.py', 'daily_scan_analyze.py', 'vol_stable_scan.py'],
    'WatchList.csv':         ['daily_scan_analyze.py'],
    'TDCC_OD_1-5':           ['stock_picker.py', 'build_indicator_history.py', 'compute_daily_composite.py'],
    'TWSE_MI_INDEX':         ['twse_whale_analysis.py', 'vol_stable_scan.py', 'stock_picker.py'],
    'TaiwanStockMargin':     ['stock_picker.py'],
    'StockIndustry.json':    ['twse_value_screener.py', 'industry_flow_analysis.py'],
    'inst_full_history.json': ['build_indicator_history.py', 'enhanced_backtest.py', 'twse_whale_analysis.py', 'industry_flow_analysis.py'],
    'indicators_history.csv':['stock_picker.py', 'enhanced_backtest.py', 'compute_daily_composite.py', 'backtest_indicators.py'],
    'stock_picker_recommend.json': ['run_0800_pipeline.py', 'analyze_recommended_stocks.py'],
    'whale_report.json':     ['assemble_1700_report.py'],
    'whale.txt':             ['run_0830_premarket_pipeline.py'],
    'PREMARKET_FOR_LLM.txt': ['run_0830_premarket_pipeline.py'],
    'industry_flow_*.txt':   ['stock_picker.py'],
    'VOL_STABLE_ALERT.csv':  [],
    'TWSE_EPS_Ranking.csv':   ['vol_stable_scan.py'],
    'TWSE_Value_Stocks.csv': [],
    'StockListUS.csv':        ['us_stock_close.py'],
    'forex_report.txt':      [],
}

# ── 4. 主要產出報告 ──────────────────────────────────────────────────────────
REPORTS = [
    ('run_0800_pipeline.py',     '台股晨報整合管線',    '08:00 週一至五',  'whale.txt / supply_chain.json / stock_picker.json', 'origin,telegram:8098495225'),
    ('run_0830_premarket_pipeline.py', '台股盤前推薦',  '08:30 週一至五',  'PREMARKET_FOR_LLM.txt',                              'origin,telegram:8098495225,line:*'),
    ('run_1700_analysis_pipeline.py','台股17:00分析',  '17:00 週一至五',  'assemble_1700_report 輸出',                          'origin,telegram:8098495225'),
    ('forex_report.py',          '外匯報告',           '14:30 週一至五',  'forex_report.txt',                                   'telegram:8098495225'),
    ('stock_picker.py',          '選股推薦（growth）', 'Growth機制',      'stock_picker_recommend.json',                        'local'),
    ('analyze_recommended_stocks.py','個股深度分析',   'Growth機制',      'Telegram 直接發送',                                  'local'),
    ('record_recommendations.py','記錄推薦',           'Growth機制',      'recommendations_log.jsonl',                          'local'),
    ('evaluate_recommendations.py','評估推薦績效',    'Growth機制',      'Telegram 直接發送',                                  'local'),
    ('full_backup.py',           '每週備份',           '週日 22:00',      'HermesFullBackup_YYYY-MM-DD.zip',                    'origin'),
    ('twse_whale_analysis.py',   '大戶流向（Standalone）','Standalone',   'WhaleReport/WhaleReport_YYYYMMDD.txt',               'telegram:8098495225'),
    ('download_institutional.py', '法人下載（Standalone）','Standalone',  '三大法人日報告（FinMind）',                          'local'),
    ('download_twse_tdcc.py',    'TWSE+TDCC下載（Standalone）','Standalone','TWSE_MI_INDEX + TDCC_OD_1-5 CSV',                  'local'),
    ('download_margin.py',       '融資融券下載（Standalone）','Standalone','TaiwanStockMargin/*.json',                           'local'),
    ('monthly_watchlist_rebalance.py','WatchList月重測','每月 25-31日 18:00','WatchList.csv 更新',                               'origin'),
    ('recalibrate_industry_weights.py','月底產業權重','每月 25-31日 17:00','industry_weights.json',                            'origin'),
    ('daily_email_check.py',     '每日邮件检查',       '09:00 週一至五',  'Telegram 摘要',                                      'origin'),
    ('download_tw_holidays.py',  '下載台灣假日表',     '每年7月+重試',    'Holidays/YYYY-holidays.json',                        'local'),
    ('check_github_issues.py',   'GitHub Issues追蹤',  '每720分鐘',       'Telegram 狀態摘要',                                  'origin'),
    ('weekday_us_stock_news_scan','美股重點新聞',     '20:00 週一至五',  '美股晨報',                                          'origin'),
]

print("Data collected OK")
print(f"Jobs: {len(CRON_JOBS)}")
print(f"PIPELINE_0800 steps: {len(PIPELINE_0800)}")
print(f"PIPELINE_1700 steps: {len(PIPELINE_1700)}")
print(f"Reports: {len(REPORTS)}")
