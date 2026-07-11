@echo off
REM ============================================================
REM  台股每日完整分析流程：下載 → 分析
REM  執行順序：TDCC + TWSE 下載 → 各項分析腳本
REM ============================================================
cd /d "C:\Users\Claw"

echo [1/4] 下載 TDCC + TWSE...
python "C:\Users\Claw\AppData\Local\hermes\scripts\download_twse_tdcc.py"
if errorlevel 1 (
    echo ❌ 下載失敗，任務中止
    exit /b 1
)

echo.
echo [2/4] 低本益比價值股篩選...
python "C:\Users\Claw\AppData\Local\hermes\scripts\twse_value_screener.py"

echo.
echo [3/4] EPS 排名分析...
python "C:\Users\Claw\AppData\Local\hermes\scripts\twse_eps_screener.py"

echo.
echo [4/4] 低價潛力股掃描...
python "C:\Users\Claw\AppData\Local\hermes\scripts\vol_stable_scan.py"

echo.
echo [5/5] 漲停埋伏策略...
python "C:\Users\Claw\AppData\Local\hermes\scripts\twse_limitup_pattern.py"

echo.
echo ✅ 今日分析流程完成！