"""
月底（每月最後一個交易日）重新跑回測 + 更新產業權重。

使用場景：
  - 每月最後一個交易日收盤後自動執行
  - 依賴：indicators_history.csv（由每日 step 9 累積）
  - 先執行 build_indicator_history.py（全量重建）再跑 backtest_engine_v2.py

限制/注意事項：
  - 需要完整一個月的 indicators_history.csv 資料才能有意義的 IC 統計
  - Walk-forward 訓練期 80 天足以涵蓋多個市場狀態

相關檔案：
  - 輸出：bt_industry_weights.json（產業動態權重）
  - Cron：每月最後一個交易日 17:30 執行
"""

import subprocess
import sys
import os
from datetime import datetime

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def run_script(filename, timeout):
    script_path = os.path.join(SCRIPTS_DIR, filename)
    print(f"  ▶ 執行 {filename} ...")
    result = subprocess.run(
        [sys.executable, str(script_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=SCRIPTS_DIR,
    )
    if result.stdout:
        for line in result.stdout.strip().splitlines()[-10:]:
            print(f"    {line}")
    if result.stderr and result.stderr.strip():
        for line in result.stderr.strip().splitlines()[-5:]:
            print(f"    ⚠️ {line}")
    if result.returncode != 0:
        print(f"  ❌ {filename} 失敗（exit {result.returncode}）")
        return False
    print(f"  ✅ {filename} 完成")
    return True


def main():
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    month_name = now.strftime("%Y年%m月")
    print(f"\n{'#'*55}")
    print(f"##  月底產業權重校準  {month_name}  ({today})")
    print(f"{'#'*55}")

    ok1 = run_script("build_indicator_history.py", 600)
    if not ok1:
        print("\n⚠️  build_indicator_history.py 失敗，月校準中止")
        sys.exit(1)

    ok2 = run_script("backtest_engine_v2.py", 600)
    if not ok2:
        print("\n⚠️  backtest_engine_v2.py 失敗，月校準中止")
        sys.exit(1)

    # 產出路徑
    weights_path = os.path.join(
        r"C:\Users\Claw\Documents\StockInfos\backtest",
        "bt_industry_weights.json"
    )
    if os.path.exists(weights_path):
        import json
        with open(weights_path, encoding='utf-8') as f:
            weights = json.load(f)
        industries = list(weights.keys())
        print(f"\n{'#'*55}")
        print(f"##  ✅ 月校準完成！共 {len(industries)} 個產業已更新權重")
        print(f"##  產業：{', '.join(industries)}")
        print(f"##  檔案：{weights_path}")
        print(f"{'#'*55}\n")
    else:
        print(f"\n⚠️  警告：{weights_path} 未生成")


if __name__ == "__main__":
    main()
