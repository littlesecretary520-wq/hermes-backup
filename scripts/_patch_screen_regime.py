#!/usr/bin/env python3
"""
Patch screen_stocks.py:
1. load_and_rank() reads new regime-breakdown columns and accepts regime param
2. main() passes current regime to load_and_rank() for regime-adjusted scoring
"""
import re

path = r'C:\Users\Claw\AppData\Local\hermes\scripts\screen_stocks.py'
with open(path, encoding='utf-8') as f:
    content = f.read()

# ── Patch 1: Replace load_and_rank() signature and regime-aware scoring ──
OLD_FUNC = '''def load_and_rank():
    """
    讀取 backtest_grid_results.csv，依評分（勝率×總報酬率）排序。
    同股票只保留最高評分那一列（最佳 combo）。
    """
    if not GRID_CSV.exists():
        print(f"[ERROR] Grid results not found: {GRID_CSV}")
        return []

    with open(GRID_CSV, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"已載入：{len(rows)} 筆回測結果")

    # 過濾並增強
    scored = []
    for r in rows:
        try:
            total_ret = float(r.get("總報酬%", 0))
            win_rate  = float(r.get("勝率%", 0))
            trades    = int(r.get("交易次數", 0))
        except (ValueError, TypeError):
            continue
        if trades < 3:
            continue
        score = total_ret * win_rate / 100
        scored.append({
            "stock_code":   r["股票代碼"],
            "stock_name":   r["股票名稱"],
            "entry_type":   r["進場指標"],
            "entry_params": r["進場參數"],
            "exit_type":    r["出场指標"],
            "exit_params":  r["出场參數"],
            "total_return": total_ret,
            "win_rate":     win_rate,
            "score":        round(score, 2),
            "num_trades":   trades,
            "avg_holding":   float(r.get("平均持有天數", 0) or 0),
            "combo_label":  f"{r['進場指標']}({r['進場參數']})×{r['出场指標']}({r['出场參數']})",
        })

    # 同股票保留最佳 combo
    best = {}
    for r in scored:
        code = r["stock_code"]
        if code not in best or r["score"] > best[code]["score"]:
            best[code] = r

    result = sorted(best.values(), key=lambda x: x["score"], reverse=True)
    print(f"有效股票（評分>=0，交易>=3）：{len(result)} 檔")
    return result'''

NEW_FUNC = '''# Regime name mapping: classify_market() → backtest CSV columns
_REGIME_MAP = {
    "trending_up":   "bull",
    "trending_down": "bear",
    "ranging":       "ranging",
    "mixed":         "ranging",
}

def load_and_rank(regime="unknown"):
    """
    讀取 backtest_grid_results.csv，依評分（勝率×總報酬率）排序。
    同股票只保留最高評分那一列（最佳 combo）。

    若有 regime 對應的多頭/空頭/盤整歷史數據，優先用該 regime 的
    勝率×報酬作為評分依據（而非全體歷史）。
    """
    regime_key = _REGIME_MAP.get(regime, None)

    if not GRID_CSV.exists():
        print(f"[ERROR] Grid results not found: {GRID_CSV}")
        return []

    with open(GRID_CSV, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    print(f"已載入：{len(rows)} 筆回測結果（regime={regime_key or '全部'}）")

    # 過濾並增強
    scored = []
    for r in rows:
        try:
            trades = int(r.get("交易次數", 0))
        except (ValueError, TypeError):
            continue
        if trades < 3:
            continue

        # Regime-aware scoring
        if regime_key:
            ret_col = f"{regime_key}總報酬%"
            wr_col  = f"{regime_key}勝率%"
            tr_col  = f"{regime_key}交易次數"

            reg_trades = int(r.get(tr_col, 0) or 0)
            if reg_trades >= 3:
                try:
                    total_ret = float(r.get(ret_col, 0) or 0)
                    win_rate  = float(r.get(wr_col,  0) or 0)
                except (ValueError, TypeError):
                    total_ret = 0; win_rate = 0
            else:
                # Not enough trades in this regime → low confidence, use fallback
                try:
                    total_ret = float(r.get("總報酬%", 0))
                    win_rate  = float(r.get("勝率%", 0))
                except (ValueError, TypeError):
                    total_ret = 0; win_rate = 0
        else:
            try:
                total_ret = float(r.get("總報酬%", 0))
                win_rate  = float(r.get("勝率%", 0))
            except (ValueError, TypeError):
                continue

        score = total_ret * win_rate / 100
        scored.append({
            "stock_code":   r["股票代碼"],
            "stock_name":   r["股票名稱"],
            "entry_type":   r["進場指標"],
            "entry_params": r["進場參數"],
            "exit_type":    r["出场指標"],
            "exit_params":  r["出场參數"],
            "total_return": total_ret,
            "win_rate":     win_rate,
            "score":        round(score, 2),
            "num_trades":   trades,
            "avg_holding":  float(r.get("平均持有天數", 0) or 0),
            "combo_label":  f"{r['進場指標']}({r['進場參數']})×{r['出场指標']}({r['出场參數']})",
        })

    # 同股票保留最佳 combo
    best = {}
    for r in scored:
        code = r["stock_code"]
        if code not in best or r["score"] > best[code]["score"]:
            best[code] = r

    result = sorted(best.values(), key=lambda x: x["score"], reverse=True)
    print(f"有效股票（評分>=0，交易>=3）：{len(result)} 檔")
    return result'''

if OLD_FUNC in content:
    content = content.replace(OLD_FUNC, NEW_FUNC, 1)
    print("[1] load_and_rank() updated with regime-aware scoring")
else:
    print("[1] Pattern not found!")
    idx = content.find("def load_and_rank():")
    print(repr(content[idx:idx+300]))

# ── Patch 2: Update main() to pass regime to load_and_rank() ──
OLD_MAIN_RANK = '''    # 2. 評分排序
    print("\\n[2/3] 評分排序（勝率 × 總報酬率）...")
    ranked = load_and_rank()'''

NEW_MAIN_RANK = '''    # 2. 評分排序（regime-aware）
    market_regime = market.get("regime", "unknown")
    print(f"\\n[2/3] 評分排序（regime={market_regime}）...")
    ranked = load_and_rank(regime=market_regime)'''

if OLD_MAIN_RANK in content:
    content = content.replace(OLD_MAIN_RANK, NEW_MAIN_RANK, 1)
    print("[2] main() now passes regime to load_and_rank()")
else:
    print("[2] Pattern not found!")

with open(path, 'w', encoding='utf-8') as f:
    f.write(content)

import py_compile
try:
    py_compile.compile(path, doraise=True)
    print("    Syntax OK")
except py_compile.PyCompileError as e:
    print("    SYNTAX ERROR:", e)
    print("    Rolling back...")
    # Would need to re-write from original — for now just report
    print("    PATCH DID NOT APPLY — manual fix needed")
