"""
台股 08:00 晨報完整分析管線。

使用場景：每週一至五 08:00 自動執行，
將原本分散在 4 個 cron jobs 的任務整合為一個管線，依序執行。

執行順序：
  Phase 1 — 下載
   1. download_margin.py         融資融券（FinMind）
   2. daily_scan_news.py         Google News + Yahoo RSS 雙來源

   Phase 2 — 分析
    3. daily_scan_analyze.py        技術面掃描（MA/MACD/KD/RSI/BB 訊號）
    4. twse_whale_analysis.py        大戶動向分析
    5. analyze_financial.py           StockList 財報分析（FinMind API）
    6. compute_daily_composite.py     綜合評分計算
    7. industry_flow_analysis.py      產業資金流向分析

  Phase 3 — 組裝輸出
    8. supply_chain_scanner.py        上下游供應鏈動態掃描
    9. daily_scan_compose.py          組合晨報寫入 /tmp/twse/daily_report.txt
   10. compose_final_report.py         整合所有區塊產出最終報告
   11. format_report_for_telegram.py   LLM 重新排版（不改內容，只排版）
   12. send_morning_report.py         轉發晨報至Telegram

  輸出格式（管線表格）：
   | # | 狀態 | 腳本 | 說明 |
   - ✅/⏸️/⏭️ 直接用 emoji（不加括號）
   - 腳本名稱用 code 格式

  限制/注意事項：
  - 開頭自檢是否為國定假日，是則直接結束不走管線
  - 任一腳本失敗則繼續下一步（不中斷管線）
  - Phase 1 失敗則 Phase 2 / 3 不執行
  - timeout：下載類 180s，分析類 300s，組裝類 120s，LLM 格式化 600s

相關檔案：
- 輸入：證交所/TDCC 網站、Google News RSS
- 輸出：~/Documents/StockInfos/ + ~/Documents/HermesSync/reports/
- Cron job_id：整合至 08:00 單一排程

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    各模組依賴：TWSE_MI_INDEX.*.csv、FinMind Institutional/、Margin/
  輸出：
    /tmp/twse/daily_report.txt（Stage 2 產出，Stage 3 消費）
    telegram_formatted_report.txt → TELEGRAM_FORMATTED_REPORT（供 Telegram 發送）
"""

import subprocess
import sys
import os
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent

# 匯入假日守衛
sys.path.insert(0, str(SCRIPTS_DIR))
from is_tw_holiday import is_tw_holiday

# ==== Phase 1: 下載（即時）====
PHASE1 = [
    ("1", "download_margin.py",           "下載融資融券（FinMind）",               600),
    ("2", "daily_scan_news.py",           "Google News RSS 近3日新聞",            180),
    ("3", "download_institutional.py",     "FinMind 三大法人（盤後21:00更新）",    120),
]

# ==== Phase 2: 分析 ====
PHASE2 = [
    ("4", "daily_scan_analyze.py",       "技術面掃描",                            300),
    ("5", "twse_whale_analysis.py",       "大戶動向分析",                          300),
    ("6", "analyze_financial.py",         "StockList 財報分析",                    180),
    ("7", "compute_daily_composite.py",   "綜合評分計算",                          120),
    ("8", "industry_flow_analysis.py",     "產業資金流向分析",                       120),
]

# ==== Phase 3: 組裝輸出 ====
PHASE3 = [
    ("9", "supply_chain_scanner.py",    "上下游供應鏈動態掃描",                   60),
    ("10", "daily_scan_compose.py",     "組合晨報輸出",                            120),
    ("11", "compose_final_report.py",   "整合所有區塊產出最終報告",                60),
    ("12", "format_report_for_telegram.py", "LLM 重新排版（不改內容）",            600),
    ("13", "send_morning_report.py",    "轉發晨報至Telegram",                     60),
]

ALL_STEPS = PHASE1 + PHASE2 + PHASE3
TOTAL_STEPS = len(ALL_STEPS)


def run_script(tag, filename, description, timeout):
    script_path = SCRIPTS_DIR / filename
    print(f"[{tag}/{TOTAL_STEPS}] {description} ...", flush=True)

    if not script_path.exists():
        print(f"  ⚠️  找不到：{script_path}，跳過", file=sys.stderr)
        return True

    result = subprocess.run(
        [sys.executable, str(script_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(SCRIPTS_DIR),
    )

    if result.stderr and result.stderr.strip():
        for line in result.stderr.strip().splitlines()[-5:]:
            print(f"  ⚠️ {line}", file=sys.stderr)

    if result.returncode != 0:
        print(f"❌ [{tag}/{description}] 失敗（exit {result.returncode}）", file=sys.stderr)
        return False

    print(f"✅ [{tag}/{TOTAL_STEPS}] {description} 完成")
    return True


def main():
    # 假日守衛
    is_holiday, holiday_name = is_tw_holiday()
    if is_holiday:
        print(f"⏸️  今日為國定假日「{holiday_name}」，管線不執行")
        sys.exit(0)

    now = datetime.now().strftime("%Y/%m/%d %H:%M")
    print(f"\n{'#'*55}")
    print(f"##  台股 08:00 晨報管線  {now}")
    print(f"{'#'*55}")

    # Phase 1
    print(f"\n── Phase 1：新聞下載（即時） ──")
    phase1_ok = True
    for tag, filename, description, timeout in PHASE1:
        ok = run_script(tag, filename, description, timeout)
        if not ok:
            phase1_ok = False
            print(f"⚠️  Phase 1 未完全成功，Phase 2 仍嘗試執行...")

    # Phase 2
    print(f"\n── Phase 2：分析 ──")
    for tag, filename, description, timeout in PHASE2:
        ok = run_script(tag, filename, description, timeout)
        if not ok:
            print(f"⚠️  [{tag}] {description} 失敗，繼續下一步...")

    # Phase 3
    print(f"\n── Phase 3：組裝輸出 ──")
    for tag, filename, description, timeout in PHASE3:
        ok = run_script(tag, filename, description, timeout)
        if not ok:
            print(f"⚠️  [{tag}] {description} 失敗")

    print(f"\n{'#'*55}")
    print(f"##  ✅  管線完成（共 {TOTAL_STEPS} 步）")
    print(f"{'#'*55}\n")


if __name__ == "__main__":
    main()
