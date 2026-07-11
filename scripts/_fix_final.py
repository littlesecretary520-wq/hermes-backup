#!/usr/bin/env python3
"""Final fix: replace the broken get_stock_picks function in run_0830_premarket_pipeline.py"""
import sys

path = r'C:\Users\Claw\AppData\Local\hermes\scripts\run_0830_premarket_pipeline.py'
bak_path = path + '.bak2'

# Read backup
with open(bak_path, 'rb') as f:
    bak_data = f.read()

# Read current
with open(path, 'rb') as f:
    current = f.read()

print(f"Backup size: {len(bak_data)}")
print(f"Current size: {len(current)}")

# Read as text
import codecs
with open(bak_path, 'r', encoding='utf-8') as f:
    bak_text = f.read()

# Find the get_stock_picks function boundaries
func_start = bak_text.find('def get_stock_picks()')
func_end = bak_text.find('\n\n# ── 組合 Markdown 版')
print(f"Function: {func_start} to {func_end}")

# The CORRECT function body (fully fixed)
NEW_FUNCTION = '''def get_stock_picks() -> str:
    """讀取篩選系統 screen_results.json，輸出目前在進場段的股票。"""
    try:
        if not SCREEN_RESULTS_JSON.exists():
            return "選股推薦：篩選系統尚無資料（請先執行 screen_stocks.py）"
        with open(SCREEN_RESULTS_JSON, encoding="utf-8") as f:
            data = json.load(f)

        market = data.get("market", {})
        regime_labels = {
            "trending_up":   "多頭趨勢",
            "trending_down": "空頭趨勢",
            "ranging":       "盤整",
            "mixed":         "混合",
            "unknown":       "未知",
        }
        regime = regime_labels.get(market.get("regime", ""), market.get("regime", "未知"))
        adx_val = market.get("adx")

        # 只取 in_entry=True 且有訊號的股票
        in_entry = [
            r for r in data.get("all", [])
            if r.get("current_signal", {}).get("in_entry") == True
        ]

        if not in_entry:
            msg = (
                "目前無符合進場段的股票\\n"
                "> 大盤環境：" + regime + "（ADX=" + str(adx_val) + "）\\n"
                "> 今日在進場段：0 檔（市場膠著，建議觀望）"
            )
            return msg

        # 取評分最高的當日進場候選（Top 10）
        in_entry.sort(key=lambda x: x.get("score", 0), reverse=True)
        picks = in_entry[:10]

        lines = []
        lines.append("📈 **目前在進場段**（大盤：" + regime + "）")
        lines.append("")
        for i, p in enumerate(picks, 1):
            sig = p.get("current_signal", {})
            detail = sig.get("detail", "")
            price = sig.get("price", "")
            lines.append(
                str(i) + ". **" + p["stock_code"] + "** " +
                p.get("stock_name", "") + " " + str(price) + "｜" + detail
            )
            score_val = p.get("score", 0)
            ret_val = p.get("total_return", 0)
            win_val = p.get("win_rate", 0)
            trades_val = p.get("num_trades", 0)
            lines.append(
                "> 評分：" + str(int(score_val)) +
                "｜報酬：" + str(int(ret_val)) + "%" +
                "｜勝率：" + str(int(win_val)) + "%" +
                "｜" + str(trades_val) + "次交易"
            )
            lines.append("")

        total_count = len(in_entry)
        lines.append("> 共 " + str(total_count) + " 檔在進場段，顯示 Top " + str(len(picks)))
        return "\\n".join(lines)

    except Exception as e:
        return "選股推薦：讀取失敗(" + str(e) + ")"


'''

new_text = bak_text[:func_start] + NEW_FUNCTION + bak_text[func_end:]

# Verify the new text is valid Python
try:
    compile(new_text, path, 'exec')
    print("Compiled OK - new text is valid Python")
except SyntaxError as err:
    print(f"Syntax error in new text: {err}")
    sys.exit(1)

# Write new file
with open(path, 'w', encoding='utf-8') as f:
    f.write(new_text)
print(f"Written {len(new_text)} chars to {path}")

# Verify syntax
import subprocess
result = subprocess.run(['python3', '-m', 'py_compile', path],
                       capture_output=True, text=True)
if result.returncode == 0:
    print("SYNTAX OK - pipeline is ready!")
else:
    print("Still has syntax errors:", result.stderr)
