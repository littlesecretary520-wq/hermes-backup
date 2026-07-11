"""
台股每日完整分析流程
直接呼叫各 Python 腳本，保留未來擴充空間。
"""
import subprocess
import sys
import os
from datetime import datetime

SCRIPTS_DIR = r"C:\Users\Claw\AppData\Local\hermes\scripts"

# ==== 在這裡增減腳本 ====
# 格式：(序號前輟, 腳本檔名)
# 所有腳本會依序執行，任一失敗就停止。
SCRIPTS = [
    ("1", "download_twse_tdcc.py",    "下載 TDCC + TWSE"),
    ("2", "twse_to_history.py",       "TWSE 個股日線轉入 history"),
    ("3", "twse_value_screener.py",   "低本益比價值股篩選"),
    ("4", "twse_eps_screener.py",      "EPS 排名分析"),
    ("5", "vol_stable_scan.py",       "低價潛力股掃描"),
    ("6", "twse_limitup_pattern.py",  "漲停埋伏策略"),
]

def run_script(tag, filename, description, failed, timeout=120):
    script_path = os.path.join(SCRIPTS_DIR, filename)
    print(f"[{tag}/6] {description}...")
    sys.stdout.flush()

    result = subprocess.run(
        [sys.executable, script_path],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=SCRIPTS_DIR
    )

    if result.stdout:
        print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)

    if result.returncode != 0:
        print(f"⚠️  [{tag}] {description} 失敗（exit {result.returncode}）", file=sys.stderr)
        if result.stderr:
            for line in result.stderr.strip().splitlines()[-5:]:
                print(f"   {line}", file=sys.stderr)
        failed.append((tag, description))
    else:
        print(f"✅ [{tag}] {description} 完成")
    return True

def main():
    failed = []
    print(f"=== 台股每日分析 {datetime.now().strftime('%Y/%m/%d %H:%M')} ===")
    for tag, filename, description in SCRIPTS:
        run_script(tag, filename, description, failed)

    if failed:
        print(f"\n=== ⚠️ 完成，但 {len(failed)} 項失敗 ===")
        for tag, desc in failed:
            print(f"   [{tag}] {desc}")
    else:
        print("=== ✅ 今日分析流程完成 ===")

if __name__ == "__main__":
    main()
