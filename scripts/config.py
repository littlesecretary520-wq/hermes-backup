"""
config.py — 全域設定集中管理

所有 scripts 共用。
重要原則：
  - 路徑決策只在此檔案，修改後所有腳本自動同步。
  - HERMES_ROOT（AppData\\Local\\hermes）是 Hermes 本體，只讀。
  - 所有腳本產出放在 SYNC_DIR，不受 Hermes 更版影響。
"""

import os
from pathlib import Path
from datetime import datetime, date
from dotenv import load_dotenv

# ═══════════════════════════════════════════════════════
# 根目錄
# ═══════════════════════════════════════════════════════

# Hermes 本體根目錄（AppData\\Local\\hermes）
# 用途：存放 Hermes 執行檔、.env、profiles、scripts 等本體檔案。
# 命名：固定為 AppData\\Local\\hermes，不應更動。
HERMES_ROOT = Path.home() / "AppData" / "Local" / "hermes"

# 所有腳本與 Cron Job 產出檔的根目錄（Documents\\HermesSync）
# 用途：存放所有腳本分析報告、選股結果、警示檔等產出。
# 命名：固定為 Documents\\HermesSync，所有腳本產出路徑皆以此為根。
# 子目錄：
#   ├── stock_picker_result.json        每日選股結果
#   ├── premarket_for_llm.txt           晨報摘要（供 LLM 閱讀）
#   ├── recommended_analysis.json       推薦個股分析報告
#   ├── analyze_financial_report.txt    財務體質分析報告
#   ├── assemble_1700_summary.txt       1700 總成績效彙總
#   ├── vol_stable_alert.csv            量穩警示候選名單
#   ├── vol_stable_alert_report.txt     量穩警示報告
#   ├── TWSE_LimitUp_Pattern.csv       漲停型態 CSV（由 vol_stable_scan.py 產出）
#   ├── limit_up_aftermath_report.txt  漲停後梳理報告
#   └── reports/                        各報告子目錄
SYNC_DIR = Path.home() / "Documents" / "HermesSync"
SYNC_DIR.mkdir(parents=True, exist_ok=True)

# scripts 目錄（hermes/scripts）
# 用途：所有 Python 腳本源檔所在。
# 命名：自動對齊 __file__ 的父目錄，不應硬編輯。
SCRIPTS_DIR = Path(__file__).parent

# ═══════════════════════════════════════════════════════
# 股票資料目錄（stock 系統）
# ═══════════════════════════════════════════════════════

# 股票資料主目錄（Documents\\StockInfos）
# 用途：存放所有與個股相關的原始資料與下載檔。
# 子目錄與檔案：
#   ├── StockList.csv                   股票代碼白名單（代碼 + 名稱）
#   ├── WatchList.csv                   自選股名單（月配 rebalance 用）
#   ├── StockIndustry.json              股票產業分類（代碼→產業）
#   ├── TWSE_MI_INDEX.YYYYMMDD.csv     TWSE 每日收盤行情（59600行，指標+個股）
#   ├── TDCC_OD_1-5.YYYYMMDD.csv       TDCC 持股分級（三大法人持股 1-5% 級距）
#   ├── TDCC_Prev/                      TDCC 上週備份（供週變化計算）
#   │   └── TDCC_OD_1-5.YYYYMMDD.csv   （每週日更新前，自動複製上週版至此）
#   ├── Margin/                         融資融券日資料（FinMind JSON）
#   │   └── TaiwanStockMarginPurchaseShortSale_YYYYMMDD.json
#   ├── Institutional/                  法人日交易統計（FinMind，替代 TWSE_3INSTI）
#   │   └── TaiwanStockInstInvest_YYYYMMDD.csv
#   ├── 三大法人買賣超日報/             三大法人日買賣超（TWSE CSV + TPEx JSON）
#   │   ├── TWSE_3INSTI.YYYYMMDD.csv  TWSE 三大法人分項 CSV
#   │   └── TPEX_3INSTI.YYYYMMDD.json TPEx 三大法人分項 JSON
#   ├── WhaleReport/                    大戶資金流向分析報告
#   │   └── whale_YYYYMMDD.txt
#   ├── IndustryFlow/                   產業資金流向 TXT
#   │   ├── industry_flow_YYYYMMDD.txt  單日產業流向（近三日加總 net）
#   │   └── industry_flow_YYYYMMDD_summary.json
#   └── backtest/                       回測與技術指標相關輸出
#       ├── history/                    個股日線歷史 JSON（由 twse_to_history.py 寫入）
#       │   └── {code}.json            代碼 4 碼，內容為逐日 OHLCV 陣列
#       ├── indicators_history.csv      全市場技術指標日更新（外資/投信/法人/資券）
#       ├── inst_full_history.json     法人歷史完整拼合
#       ├── industry_signals_timeseries.json 產業方向時序訊號
#       ├── industry_signals_daily.json       產業訊號每日快照
#       └── （其他回測報告）
STOCK_DIR = Path.home() / "Documents" / "StockInfos"

# 回測輸出根目錄（StockInfos\\backtest）
# 用途：存放所有回測相關的中間產出與報告。
BACKTEST_DIR = STOCK_DIR / "backtest"

# 個股日線歷史目錄（StockInfos\\backtest\\history）
# 用途：每一代碼一支 JSON，內容為該股票每日 OHLCV 與還原收盤價。
# 檔名格式：{code}.json（例：2330.json）
# 寫入來源：twse_to_history.py（每日增量更新）
# 讀取來源：backtest_indicators.py、build_indicator_history.py、compute_daily_composite.py 等
HISTORY_DIR = BACKTEST_DIR / "history"

# 大戶資金流向報告目錄（StockInfos\\WhaleReport）
# 用途：存放每週大戶與散戶資金流向分析報告。
# 檔名格式：whale_YYYYMMDD.txt
# 產出來源：twse_whale_analysis.py
WHALE_DIR = STOCK_DIR / "WhaleReport"

# 大戶動向 Telegram 格式化報告 TXT（WhaleReport/whale_telegram.txt）
# 用途：twse_whale_analysis.py 將分析結果格式化後寫入此檔，
#       再由 send_markdown_report 發送至 Telegram。
# 檔名格式：whale_telegram.txt（固定）
# 產出來源：twse_whale_analysis.py（由 send_markdown_report 消費）
WHALE_TELEGRAM_TXT = WHALE_DIR / "whale_telegram.txt"

# 產業資金流向目錄（StockInfos\\IndustryFlow）
# 用途：存放每日與單日產業資金流向分析。
# 檔名格式：
#   - industry_flow_YYYYMMDD.txt      單日產業流向（近三日加總 net）
#   - industry_flow_YYYYMMDD_summary.json 摘要 JSON
# 產出來源：industry_flow_analysis.py
INDUSTRY_FLOW_DIR = STOCK_DIR / "IndustryFlow"

# 法人日交易統計目錄（StockInfos\\Institutional，FinMind）
# 用途：存放每日機構投資人（外资/投信/自營）買賣超統計，替代 TWSE_3INSTI。
# 檔名格式：TaiwanStockInstInvest_YYYYMMDD.csv
# 產出來源：download_institutional.py（FinMind API）
FINMIND_INST_DIR = STOCK_DIR / "Institutional"

# FinMind 個股基本資料快取目錄（TaiwanStockInfo API）
# 用途：存放上櫃個股基本資訊（代號→名稱），由 stock_picker.py 寫入/讀取
# 檔名格式：TaiwanStockInfo.json（all-in-one，快取全市場上櫃個股名稱）
FINMIND_INFO_DIR = STOCK_DIR / "FinMindInfo"

# 融資融券資料目錄（StockInfos\\Margin，FinMind）
# 用途：存放每日融資融券餘額（可作為 G4 資券比資料來源）。
# 檔名格式：TaiwanStockMarginPurchaseShortSale_YYYYMMDD.json
# 產出來源：download_margin.py（FinMind API）
MARGIN_DIR = STOCK_DIR / "Margin"

# TDCC 上週備份目錄（StockInfos\\TDCC_Prev）
# 用途：存放 TDCC 的上週版本，專供週變化（main_retail_change）計算用。
#       每週日 download_twse_tdcc.py 執行前，會自動將上週檔複製至此。
# 檔名格式：TDCC_OD_1-5.YYYYMMDD.csv（與 TDCC 本尊相同）
# 讀取來源：stock_picker.py（load_tdcc_change()）
TDCC_PREV_DIR = STOCK_DIR / "TDCC_Prev"

# 股票代碼白名單（StockInfos\\StockList.csv）
# 用途：記載所有已纳入系統的股票代碼與名稱，供各腳本過濾白名單用。
# 檔名格式：固定為 StockList.csv
# 內容範例：code,name（無 header）
# 讀取來源：幾乎所有需要代碼清單的腳本
STOCK_LIST_CSV = STOCK_DIR / "StockList.csv"

# 自選股名單（StockInfos\\WatchList.csv）
# 用途：記載用戶自選股清單，monthly_watchlist_rebalance.py 每月重新平衡時使用。
# 檔名格式：固定為 WatchList.csv
# 讀取來源：monthly_watchlist_rebalance.py、build_indicator_history.py、compute_daily_composite.py
WATCH_LIST_CSV = STOCK_DIR / "WatchList.csv"

# 股票產業分類（StockInfos\\StockIndustry.json）
# 用途：記載個股所屬產業分類（代碼→產業名），用於產業資金流向分析。
# 檔名格式：固定為 StockIndustry.json
# 內容：{code: industry_name, ...}
# 讀取來源：regime_aware_backtest.py、enhanced_backtest.py 等
SI_JSON = STOCK_DIR / "StockIndustry.json"

# ── 內部產出（各腳本局部使用，統一命名）──────────────────────────────────
# 法人歷史快取（backtest/inst_full_history.json）
# 用途：每日法人買賣超（foreign/inv/dealer_net）完整歷史拼合快取，
#       由 build_indicator_history.py/build_industry_signals.py 寫入，
#       供 twse_whale_analysis.py、compute_daily_composite.py、industry_flow_analysis.py 等讀取。
# 檔名格式：inst_full_history.json（固定）
INST_HISTORY = BACKTEST_DIR / "inst_full_history.json"

# 回測結果 CSV（backtest/backtest_results.csv）
# 用途：backtest_indicators.py 輸出的策略回測結果。
# 檔名格式：backtest_results.csv（固定）
BACKTEST_RESULTS_CSV = BACKTEST_DIR / "backtest_results.csv"

# EPS 排名 CSV（StockInfos/TWSE_EPS_Ranking.csv）
# 用途：twse_eps_screener.py 輸出的 EPS 排名。
# 檔名格式：TWSE_EPS_Ranking.csv（固定）
EPS_RANKING_CSV = STOCK_DIR / "TWSE_EPS_Ranking.csv"

# 價值股排名 CSV（StockInfos/TWSE_Value_Stocks.csv）
# 用途：twse_value_screener.py 輸出的價值股排名。
# 檔名格式：TWSE_Value_Stocks.csv（固定）
VALUE_STOCKS_CSV = STOCK_DIR / "TWSE_Value_Stocks.csv"

# 篩選系統產出（StockInfos/backtest/screen_results.json）
# 用途：場景分類 × 複合指標選股系統的評分排序結果。
# 檔名格式：screen_results.json（固定）
# 產出來源：screen_stocks.py
# 讀取來源：run_0830_premarket_pipeline.py
SCREEN_RESULTS_JSON = BACKTEST_DIR / "screen_results.json"

# ── 產出路徑（常用，直接定義）──────────────────────────────────────────────
# 以下為各腳本固定輸出的檔案路徑，格式與來源對照：

# 技術指標歷史 CSV（backtest/indicators_history.csv）
# 用途：每日更新全市場技術指標（外資 N 日淨買、資券比、法人連續買進日數等）。
# 檔名格式：indicators_history.csv（固定）
# 產出來源：build_indicator_history.py、compute_daily_composite.py
INDICATORS_CSV = BACKTEST_DIR / "indicators_history.csv"

# 產業方向時序訊號 JSON（backtest/industry_signals_timeseries.json）
# 用途：每日產業資金流向的時序資料，用於判断資金輪動。
# 檔名格式：industry_signals_timeseries.json（固定）
# 產出來源：industry_flow_analysis.py
INDUSTRY_SIGNALS_JSON = BACKTEST_DIR / "industry_signals_timeseries.json"

# 產業訊號每日快快照 JSON（backtest/industry_signals_daily.json）
# 用途：當日產業訊號快照，用於 daily_report 快速查詢。
# 檔名格式：industry_signals_daily.json（固定）
# 產出來源：industry_flow_analysis.py
INDUSTRY_SIGNALS_DAILY_JSON = BACKTEST_DIR / "industry_signals_daily.json"

# 量穩警示 CSV（HermesSync/vol_stable_alert.csv）
# 用途：vol_stable_scan.py 掃描後輸出的警示候選名單。
# 檔名格式：vol_stable_alert.csv（固定）
# 產出來源：vol_stable_scan.py
VOL_STABLE_CSV = SYNC_DIR / "vol_stable_alert.csv"

# MA 趨勢掃描 CSV（HermesSync/ma_trend_alert.csv）
MA_TREND_CSV = SYNC_DIR / "ma_trend_alert.csv"

# 漲停型態 CSV（HermesSync/TWSE_LimitUp_Pattern.csv）
# 用途：vol_stable_scan.py 偵測到的漲停型態個股名單。
# 檔名格式：TWSE_LimitUp_Pattern.csv（固定）
# 產出來源：vol_stable_scan.py
LU_LIMITUP_CSV = SYNC_DIR / "TWSE_LimitUp_Pattern.csv"

# 漲停型態報告 TXT（StockInfos/TWSE_LimitUp_Pattern_Report.txt）
# 用途：漲停後梳理的人工可讀報告。
# 檔名格式：TWSE_LimitUp_Pattern_Report.txt（固定）
# 產出來源：limit_up_aftermath.py
LU_LIMITUP_TXT = STOCK_DIR / "TWSE_LimitUp_Pattern_Report.txt"

# 漲停後續警示報告 TXT（HermesSync/limit_up_aftermath_report.txt）
# 用途：漲停後 N 日走勢追蹤與分析摘要。
# 檔名格式：limit_up_aftermath_report.txt（固定）
# 產出來源：limit_up_aftermath.py
LU_AFTM_RPT = SYNC_DIR / "limit_up_aftermath_report.txt"

# 每日選股結果 JSON（HermesSync/stock_picker_result.json）
# 用途：stock_picker.py 每交易日 08:35 輸出的選股清單。
# 檔名格式：stock_picker_result.json（固定）
# 產出來源：stock_picker.py
# 讀取來源：run_0830_premarket_pipeline.py、analyze_recommended_stocks.py
STOCK_PICKER_JSON = SYNC_DIR / "stock_picker_result.json"

# 推薦個股分析報告 JSON（HermesSync/recommended_analysis.json）
# 用途：analyze_recommended_stocks.py 對推薦個股進行的基本面/技術面分析結果。
# 檔名格式：recommended_analysis.json（固定）
# 產出來源：analyze_recommended_stocks.py
RECOMMENDED_JSON = SYNC_DIR / "recommended_analysis.json"

# 推薦個股 Telegram 格式化報告 TXT（HermesSync/recommended_telegram.txt）
# 用途：analyze_recommended_stocks.py 將分析結果格式化後寫入此檔，
#       再由 send_markdown_report 發送至 Telegram。
# 檔名格式：recommended_telegram.txt（固定）
# 產出來源：analyze_recommended_stocks.py（由 send_markdown_report 消費）
RECOMMENDED_TELEGRAM_TXT = SYNC_DIR / "recommended_telegram.txt"

# 晨報摘要 TXT（HermesSync/premarket_for_llm.txt）
# 用途：每日 08:30 晨報，供 LLM 快速掌握今日市場概況。
# 檔名格式：premarket_for_llm.txt（固定）
# 盤前報告格式化 TXT（SYNC_DIR / "premarket_telegram.txt"）
# 用途：LLM agent job 讀取 PREMARKET_TXT 產生格式化報告後，
#       寫入此檔，再由 send_0830_report.py 發送 Telegram。
# 檔名格式：premarket_telegram.txt（固定）
# 產出來源：08:30 LLM agent job（job_id: 75e912e2e59b）
# 消費者：send_0830_report.py
PREMARKET_TELEGRAM_TXT = SYNC_DIR / "premarket_telegram.txt"

# 盤前報告格式化 TXT（SYNC_DIR / "premarket_for_llm.txt"）
# 用途：run_0830_premarket_pipeline.py 蒐集資料後寫入此檔，
#       供 LLM agent job 讀取產生格式化報告。
# 檔名格式：premarket_for_llm.txt（固定）
# 產出來源：run_0830_premarket_pipeline.py
# 消費者：08:30 LLM agent job（job_id: 75e912e2e59b）
PREMARKET_TXT = SYNC_DIR / "premarket_for_llm.txt"

# 財務體質分析報告 TXT（HermesSync/analyze_financial_report.txt）
# 用途：analyze_financial.py 對推薦個股進行的 EPS/毛利率/ROE 分析。
# 檔名格式：analyze_financial_report.txt（固定）
# 產出來源：analyze_financial.py
FIN_RPT = SYNC_DIR / "analyze_financial_report.txt"

# 財報變動狀態檔（HermesSync/financial_state.json）
# 用途：financial_diff.py 記錄各股票最新財報狀態（季度/EPS/營收等），
#       下次執行時與新抓回的資料比對，有變動才產出報告。
# 檔名格式：financial_state.json（固定）
# 產出來源：financial_diff.py
# 讀取來源：financial_diff.py（自身，比對用）
FIN_STATE_JSON = SYNC_DIR / "financial_state.json"

# 財報變動報告 TXT（HermesSync/financial_diff_report.txt）
# 用途：financial_diff.py 產出的差異報告，發送 Telegram。
# 檔名格式：financial_diff_report.txt（固定）
# 產出來源：financial_diff.py
FIN_DIFF_RPT = SYNC_DIR / "financial_diff_report.txt"

# 1700 總成績效彙總 TXT（HermesSync/assemble_1700_summary.txt）
# 用途：每日 17:00 總成作業後彙總所有分析模組的輸出。
# 檔名格式：assemble_1700_summary.txt（固定）
# 產出來源：assemble_1700_report.py
ASSEMBLE_SUMMARY = SYNC_DIR / "assemble_1700_summary.txt"

# 報告子目錄（HermesSync/reports/）
# 用途：存放所有週報、月報等週期性報告的子目錄。
# 命名：固定為 reports/（其下由各報告腳本自行命名）
REPORTS_DIR = SYNC_DIR / "reports"

# Telegram 格式化後晨報 TXT（HermesSync/reports/telegram_formatted_report.txt）
# 用途：format_report_for_telegram.py 讀取 daily_report.txt 後 LLM 重新排版的輸出
#       優先供 send_morning_report.py 發送至 Telegram（若不存在則降級讀取 daily_report.txt）
# 產出來源：format_report_for_telegram.py
# 消費腳本：send_morning_report.py
TELEGRAM_FORMATTED_REPORT = REPORTS_DIR / "telegram_formatted_report.txt"

# ═══════════════════════════════════════════════════════
# Token（從三層 .env）
# ═══════════════════════════════════════════════════════
load_dotenv(Path(__file__).parent / ".env",                 override=True)   # scripts/ 本地設定，優先
load_dotenv(HERMES_ROOT / ".env",                             override=False)
load_dotenv(Path.home() / ".hermes" / ".env",                override=False)
load_dotenv(HERMES_ROOT / "profiles" / "default" / ".env",    override=False)

# ── Dotenv 檔案路徑（供 utils.py 等模組使用）──────────────────────────────
DOTENV_MAIN    = HERMES_ROOT / ".env"
DOTENV_PROFILE = Path.home() / ".hermes" / ".env"

FINMIND_TOKEN            = os.environ.get("FINMIND_TOKEN", "")
LINE_CHANNEL_ACCESS_TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "")
# LINE 格式化報告 TXT（SYNC_DIR / "premarket_line.txt"）
# 用途：format_report_for_line.py 將報告格式化後寫入此檔，
#       再由 send_line_report.py 發送至 LINE group。
LINE_FORMATTED_REPORT = SYNC_DIR / "premarket_line.txt"
TELEGRAM_BOT_TOKEN       = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_HOME_CHANNEL    = os.environ.get("TELEGRAM_HOME_CHANNEL", "")
TELEGRAM_USER_ID         = os.environ.get("TELEGRAM_USER_ID", "8098495225")  # 帥哥的 Telegram ID
MINIMAX_API_KEY          = os.environ.get("MINIMAX_API_KEY", "")

# ═══════════════════════════════════════════════════════
# Mock 模式
# ═══════════════════════════════════════════════════════
_moc = os.environ.get("MOCK_TODAY", "")
mock_date = datetime.strptime(_moc, "%Y-%m-%d").date() if _moc and _moc.lower() not in ("false", "0", "") else None

ensure_tmp_exists = lambda: SYNC_DIR.mkdir(parents=True, exist_ok=True)  # noqa
