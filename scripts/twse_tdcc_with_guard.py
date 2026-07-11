#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
twse_tdcc_with_guard.py

台股 TDCC 持股資料下載排程包裝脚本（17:00 weekday）。

用途：
    - 在執行台股 TDCC 下載任務前，先以 is_tw_holiday 守衛檢查今天是否為國定假日。
    - 是國定假日 → 印出訊息後 exit 0（scheduler 視為成功，不發 alert）。
    - 非假日 → 呼叫原 run_daily_twse_analysis.py 繼續執行。

設計哲學：
    - 找不到資料或國定假日 = 預設不阻擋任務，寧可多跑一次也不要誤跳。

用法：
    python twse_tdcc_with_guard.py

環境變數：
    MOCK_TODAY=YYYY-MM-DD   # 測試模式：指定「今天」的日期
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
TARGET_SCRIPT = SCRIPTS_DIR / "run_daily_twse_analysis.py"

from is_tw_holiday import is_tw_holiday

# 測試模式：環境變數 MOCK_TODAY=YYYY-MM-DD 可指定「今天」（給測試用）
mock_today = os.environ.get("MOCK_TODAY")
if mock_today:
    test_date = datetime.strptime(mock_today, "%Y-%m-%d")
    is_holiday, name = is_tw_holiday(test_date)
else:
    is_holiday, name = is_tw_holiday()

if is_holiday:
    print(f"⏸️  今日為國定假日「{name}」，略過台股 TDCC 下載任務")
    sys.exit(0)

# 不是假日 → 執行原腳本
if not TARGET_SCRIPT.exists():
    print(f"[ERROR] 找不到目標腳本: {TARGET_SCRIPT}", file=sys.stderr)
    sys.exit(1)

print(f"▶️  今日非假日，執行 {TARGET_SCRIPT.name}")
result = subprocess.run([sys.executable, str(TARGET_SCRIPT)], check=False)
sys.exit(result.returncode)
