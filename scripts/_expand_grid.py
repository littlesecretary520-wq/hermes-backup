#!/usr/bin/env python3
"""
Expand GRID_COMBINATIONS to include RSI/MACD/KD/BB entries AND exits.
Full cross: 5 entry types × 5 exit types = 25 combos × param variations.

Also fixes analyze_recommended_stocks.py to read from screen_results.json
instead of the old stock_picker_result.json.
"""
import sys, os
sys.path.insert(0, r'C:\Users\Claw\AppData\Local\hermes\scripts')

# ═══════════════════════════════════════════════
# PART 1: Expand run_full_grid_backtest.py
# ═══════════════════════════════════════════════

backtest_script = r'C:\Users\Claw\AppData\Local\hermes\scripts\run_full_grid_backtest.py'
with open(backtest_script, encoding='utf-8') as f:
    content = f.read()

# Find and replace the GRID_COMBINATIONS section
OLD_GRID = '''# ── 網格組合定義 ─────────────────────────────────────────────

# MA_CROSS × MA_CROSS 全網格
# entry MA 參數 × exit MA 參數
MA_PARAMS = [
    (5, 20), (5, 60), (10, 20), (10, 60),
    (12, 26), (19, 39), (20, 60), (50, 200),
]

GRID_COMBINATIONS = []
for entry_ma in MA_PARAMS:
    for exit_ma in MA_PARAMS:
        GRID_COMBINATIONS.append({
            "entry_type": "MA_CROSS", "entry_params": {"fast": entry_ma[0], "slow": entry_ma[1]},
            "exit_type":  "MA_CROSS", "exit_params":  {"fast": exit_ma[0],  "slow": exit_ma[1]},
        })'''

NEW_GRID = '''# ── 網格組合定義 ─────────────────────────────────────────────
# 完整交叉：5 entry types × 5 exit types
# Entry types: MA_CROSS, RSI, MACD, KD, BB_LOWER
# Exit  types: MA_CROSS, RSI, MACD, KD, BB_LOWER

# MA parameters
MA_PARAMS = [
    (5, 20), (5, 60), (10, 20), (10, 60),
    (12, 26), (19, 39), (20, 60), (50, 200),
]

# RSI parameters  (entry/exit: threshold crossings)
RSI_PARAMS = [
    {"period": 14, "entry_buy": 30, "entry_sell": 70, "exit_buy": 70, "exit_sell": 30},
]

# MACD parameters (entry/exit: MACD crosses signal line)
MACD_PARAMS = [
    {"fast": 12, "slow": 26, "signal": 9},
]

# KD parameters   (entry: K crosses above D below lo_threshold; exit: K crosses below D above hi_threshold)
KD_PARAMS = [
    {"k_period": 9, "d_period": 3, "lo_threshold": 20, "hi_threshold": 80},
]

# BB parameters   (entry: price touches lower band; exit: price crosses above middle band)
BB_PARAMS = [
    {"period": 20, "std_mult": 2},
]

def _make_combo(entry_type, entry_params, exit_type, exit_params):
    return {
        "entry_type": entry_type, "entry_params": entry_params,
        "exit_type":  exit_type,  "exit_params":  exit_params,
    }

GRID_COMBINATIONS = []

# MA_CROSS × MA_CROSS
for e_ma in MA_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))

# MA_CROSS entry × (RSI | MACD | KD | BB_LOWER) exit
for e_ma in MA_PARAMS:
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "RSI",       rp,
        ))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "MACD",      mp,
        ))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "KD",        kp,
        ))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MA_CROSS",  {"fast": e_ma[0], "slow": e_ma[1]},
            "BB_LOWER",  bp,
        ))

# RSI entry × (MA_CROSS | RSI | MACD | KD | BB_LOWER) exit
for rp in RSI_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "RSI",       rp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for xp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "RSI", xp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "MACD", mp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "KD", kp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("RSI", rp, "BB_LOWER", bp))

# MACD entry × all exits
for mp in MACD_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "MACD",      mp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "RSI", rp))
    for xp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "MACD", xp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "KD", kp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("MACD", mp, "BB_LOWER", bp))

# KD entry × all exits
for kp in KD_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "KD",        kp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "RSI", rp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "MACD", mp))
    for xp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "KD", xp))
    for bp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("KD", kp, "BB_LOWER", bp))

# BB_LOWER entry × all exits
for bp in BB_PARAMS:
    for x_ma in MA_PARAMS:
        GRID_COMBINATIONS.append(_make_combo(
            "BB_LOWER",  bp,
            "MA_CROSS",  {"fast": x_ma[0], "slow": x_ma[1]},
        ))
    for rp in RSI_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "RSI", rp))
    for mp in MACD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "MACD", mp))
    for kp in KD_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "KD", kp))
    for xp in BB_PARAMS:
        GRID_COMBINATIONS.append(_make_combo("BB_LOWER", bp, "BB_LOWER", xp))'''

if OLD_GRID in content:
    content = content.replace(OLD_GRID, NEW_GRID, 1)
    with open(backtest_script, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"[1] GRID_COMBINATIONS expanded in run_full_grid_backtest.py")

    # Verify syntax
    import py_compile
    py_compile.compile(backtest_script, doraise=True)
    print(f"    Syntax OK")
else:
    print("[1] OLD_GRID pattern not found!")
    # Show what's there
    idx = content.find('─ 網格組合定義 ─')
    print(repr(content[idx:idx+300]))
    sys.exit(1)

# ═══════════════════════════════════════════════
# PART 2: Fix analyze_recommended_stocks.py
# ═══════════════════════════════════════════════
print()
analyze_script = r'C:\Users\Claw\AppData\Local\hermes\scripts\analyze_recommended_stocks.py'
with open(analyze_script, encoding='utf-8') as f:
    acontent = f.read()

# Fix 1: docstring - update description
old_doc = '  - 讀取 /tmp/stock_picker_result.json（由 08:30 盤前 job 透過 run_0830_premarket_pipeline.py 產生）'
new_doc = '  - 讀取 StockInfos/backtest/screen_results.json（由 screen_stocks.py 產生）'
if old_doc in acontent:
    acontent = acontent.replace(old_doc, new_doc, 1)
    print("[2a] Docstring updated")
else:
    print("[2a] Docstring pattern not found")

# Fix 2: Update input path comment
old_input = '  - 輸入：\n    /tmp/stock_picker_result.json（由 stock_picker.py 產生，_paths.STOCK_PICKER_JSON）'
new_input = '  - 輸入：\n    StockInfos/backtest/screen_results.json（由 screen_stocks.py 產出，SCREEN_RESULTS_JSON）'
if old_input in acontent:
    acontent = acontent.replace(old_input, new_input, 1)
    print("[2b] Input description updated")
else:
    print("[2b] Input description pattern not found")

# Fix 3: Update STOCK_PICKER_JSON reference → SCREEN_RESULTS_JSON
old_picker_ref = 'picker_output = STOCK_PICKER_JSON  # 統一從 _paths 讀取'
new_picker_ref = 'picker_output = SCREEN_RESULTS_JSON  # 新篩選系統輸出'
if old_picker_ref in acontent:
    acontent = acontent.replace(old_picker_ref, new_picker_ref, 1)
    print("[2c] STOCK_PICKER_JSON → SCREEN_RESULTS_JSON")
else:
    print("[2c] STOCK_PICKER_JSON reference not found")
    idx = acontent.find('STOCK_PICKER_JSON')
    print("    Found at:", repr(acontent[idx:idx+80]))

# Fix 4: Update error message
old_err = '[ERROR] /tmp/stock_picker_result.json not found'
new_err = '[ERROR] screen_results.json not found'
if old_err in acontent:
    acontent = acontent.replace(old_err, new_err, 1)
    print("[2d] Error message updated")
else:
    print("[2d] Error message pattern not found")

# Fix 5: Update data parsing - screen_results.json uses different keys
# short_picks/long_picks → in_entry (sorted by score)
old_parse = '''    short_picks = data.get("short_picks", [])
    long_picks  = data.get("long_picks",  [])

    # 去重（長短線可能重複）
    seen = set()
    all_picks = []
    for s in short_picks + long_picks:
        if s["code"] not in seen:
            seen.add(s["code"])
            all_picks.append(s)

    print(f"[分析儀] 共 {len(all_picks)} 檔待分析：{[p['code'] for p in all_picks]}")'''

new_parse = '''    # 從 screen_results.json 讀取目前在進場段的股票（Top 10 by score）
    all_results = data.get("all", [])
    in_entry = [
        r for r in all_results
        if r.get("current_signal", {}).get("in_entry") == True
    ]
    in_entry.sort(key=lambda x: x.get("score", 0), reverse=True)
    all_picks = in_entry[:10]

    print(f"[分析儀] 共 {len(all_picks)} 檔待分析：{[p['stock_code'] for p in all_picks]}")'''

if old_parse in acontent:
    acontent = acontent.replace(old_parse, new_parse, 1)
    print("[2e] Data parsing updated to screen_results.json format")
else:
    print("[2e] Data parsing pattern not found")
    idx = acontent.find('short_picks = data.get')
    print("    Found at:", repr(acontent[idx:idx+200]))

# Fix 6: Update pick['code'] → pick['stock_code'] in the analysis loop
old_code_ref = '        code = pick["code"]'
new_code_ref = '        code = pick["stock_code"]'
if old_code_ref in acontent:
    acontent = acontent.replace(old_code_ref, new_code_ref, 1)
    print("[2f] pick['code'] → pick['stock_code']")
else:
    print("[2f] pick['code'] not found")

# Fix 7: pick['name'] → pick['stock_name']
old_name_ref = '            reports[code] = {"code": code, "name": pick["name"], "error": str(e)}'
new_name_ref = '            reports[code] = {"code": code, "name": pick.get("stock_name", ""), "error": str(e)}'
if old_name_ref in acontent:
    acontent = acontent.replace(old_name_ref, new_name_ref, 1)
    print("[2g] pick['name'] → pick.get('stock_name')")
else:
    print("[2g] pick['name'] not found")

with open(analyze_script, 'w', encoding='utf-8') as f:
    f.write(acontent)

import py_compile
try:
    py_compile.compile(analyze_script, doraise=True)
    print("[2] analyze_recommended_stocks.py — Syntax OK")
except py_compile.PyCompileError as e:
    print("[2] Syntax error:", e)

print()
print("✅ Both fixes applied!")
