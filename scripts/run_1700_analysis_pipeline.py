"""
台股 17:00 完整分析管線（no_agent 模式）。

使用場景：每週一至五 17:00 自動執行，Cron job_id：6a4947cc5223
  Phase 1（前置下載，任一步失敗即停止）
   1. download_twse_tdcc.py      下載 TDCC + TWSE 日線
   2. twse_to_history.py         個股日線寫入 history/
   3. download_institutional.py   FinMind 三大法人（盤後 21:00 更新）

  Phase 2（分析，任一步失敗仍繼續）
   4. ma_trend_scan.py            MA 均線趨勢掃描（MA5>MA20>MA60≥10日）
   5. assemble_1700_report.py     組裝摘要報告

設計原則：
- Phase 1 失敗 → 整個管線停止
- Phase 2 / 3 失敗 → 繼續執行其餘步驟
- 各分析腳本自己 print() 報告內容，no_agent 模式自動發送 Telegram
- 管線只顯示執行進度，不摻報告內容

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    證交所/TDCC 網站（step 1 下載）
    FinMind API（step 3 下載）
  輸出：
    各分析腳本輸出至 SYNC_DIR / STOCK_DIR（詳見各腳本 docstring）
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent

sys.path.insert(0, str(SCRIPTS_DIR))
from is_tw_holiday import is_tw_holiday

# ==== 步驟設定 ====
SKIP_STEPS = set()  # 全都不跳過（vol_stable_scan.py 實測只需 ~19s）

PIPELINE = [
    ("1",  "download_twse_tdcc.py",       "下載 TDCC + TWSE",                    180),
    ("2",  "twse_to_history.py",           "TWSE 個股日線轉入 history",            120),
    ("3",  "download_institutional.py",     "FinMind 三大法人（盤後21:00更新）",     120),
    ("4",  "ma_trend_scan.py",            "MA 均線趨勢掃描（MA5>MA20>MA60≥10日）",300),
    ("5",  "assemble_1700_report.py",       "組裝摘要報告",                        120),
]

# 實際要執行的步驟（不含跳過的）
ACTIVE_STEPS = [s for s in PIPELINE if s[0] not in SKIP_STEPS]
TOTAL_ACTIVE = len(ACTIVE_STEPS)


def run_script(tag, filename, description, timeout):
    """執行單一腳本，回傳 (success: bool, result: CompletedProcess|None)"""
    script_path = SCRIPTS_DIR / filename

    if not script_path.exists():
        print(f"  ⚠️  找不到：{script_path}，跳過", file=sys.stderr)
        return False, None

    try:
        result = subprocess.run(
            [sys.executable, str(script_path), "--quiet"],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(SCRIPTS_DIR),
        )
    except subprocess.TimeoutExpired:
        return False, None

    if result.stderr and result.stderr.strip():
        stderr_lines = result.stderr.strip().splitlines()
        key_warnings = [l for l in stderr_lines if any(
            k in l for k in ("⚠️", "Error", "失敗", "警告")
        )]
        for line in key_warnings[-3:]:
            print(f"  ⚠️ {line}", file=sys.stderr)

    if result.returncode != 0:
        return False, result
    return True, result


def main():
    # 假日守衛
    is_holiday, holiday_name = is_tw_holiday()
    if is_holiday:
        print(f"⏸️  今日為國定假日「{holiday_name}」，管線不執行")
        sys.exit(0)

    now_str = datetime.now().strftime("%Y/%m/%d %H:%M")

    # 抬頭
    print("")
    print(f"  台股 17:00 分析管線  {now_str}")
    print(f"  {'─'*48}")

    results = []

    for step in ACTIVE_STEPS:
        tag         = step[0]
        filename    = step[1]
        description = step[2]
        timeout     = step[3]

        if tag in SKIP_STEPS:
            results.append((tag, description, "⏸️"))
            print(f"  {tag:>2}. {description}  ⏸️  已暫停")
            continue

        print(f"  {tag:>2}. {description}  執行中...", flush=True)

        ok, proc_result = run_script(tag, filename, description, timeout)

        if ok:
            results.append((tag, description, "✅"))
            print(f"  {tag:>2}. {description}  ✅ 完成")
            # ── 最後一步的 stdout 即為報告，直接印出讓 no_agent 捕捉並發送 ──
            last_tag = ACTIVE_STEPS[-1][0]
            if tag == last_tag and proc_result and proc_result.stdout:
                print(proc_result.stdout, end="", flush=True)
        else:
            results.append((tag, description, "❌"))
            print(f"  {tag:>2}. {description}  ❌ 失敗")
            print(f"  ⚠️  [{tag}] {description} 失敗，繼續下一步...", file=sys.stderr)

    # 統計
    print(f"  {'─'*48}")
    completed = sum(1 for _, _, icon in results if icon == "✅")
    failed    = sum(1 for _, _, icon in results if icon == "❌")
    skipped   = sum(1 for _, _, icon in results if icon == "⏸️")
    print(f"  ✅ {completed}  ⏸️ {skipped}  ❌ {failed}  共 {TOTAL_ACTIVE} 步")
    print("")


if __name__ == "__main__":
    main()
