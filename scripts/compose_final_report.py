"""
台股晨報最終整合者（純 Python，無需 AI）。

使用場景：
  - 讀取所有分析腳本的固定檔名產出（Markdown 格式）
  - 若某檔案不存在，該區塊顯示「（本區塊無資料）」
  - 輸出為 Markdown 格式，供 Telegram 發送

輸入檔（固定檔名）：
  HERMES/reports/whale.txt              — 大戶動向（twse_whale_analysis.py）
  HERMES/limit_up_aftermath_report.txt  — 漲停後續（limit_up_aftermath.py）
  HERMES/analyze_financial_report.txt   — 財報摘要（analyze_financial.py）
  STOCK/IndustryFlow/industry_flow_*.txt — 產業資金流向（industry_flow_analysis.py）
  STOCK/supply_chain_summary.txt        — 上下游供應鏈（supply_chain_scanner.py）
  HERMES/vol_stable_alert.csv           — 低價潛力股（vol_stable_scan.py）
  STOCK/TWSE_LimitUp_Pattern.csv       — 漲停埋伏（twse_limitup_pattern.py）
  STOCK/TWSE_LimitUp_Pattern_Report.txt — 漲停埋伏摘要（twse_limitup_pattern.py，附加說明）
  STOCK/evaluation_report.txt          — 昨日推薦績效回顧（evaluate_recommendations.py，Section 0）

輸出：
  ~/AppData/Local/hermes/reports/final_report_YYYYMMDD.txt（Markdown）
  ~/AppData/Local/hermes/reports/daily_report.txt（Markdown 最新一份）

限制/注意事項：
  - 輸出格式為 Markdown（# 標題、## 子標題、- 列表、| 表格）
  - Telegram 發送不使用 parse_mode，直接純文字但攜帶 Markdown 格式

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    HERMES/reports/whale.txt                          → REPORTS_DIR（whale.txt）
    HERMES/limit_up_aftermath_report.txt              → SYNC_DIR
    HERMES/analyze_financial_report.txt               → SYNC_DIR（FIN_RPT）
    STOCK_DIR/IndustryFlow/industry_flow_*.txt       → INDUSTRY_FLOW_DIR
    STOCK_DIR/supply_chain_summary.txt                → STOCK_DIR
    HERMES/vol_stable_alert.csv                      → SYNC_DIR（VOL_STABLE_CSV）
    STOCK_DIR/TWSE_LimitUp_Pattern.csv               → STOCK_DIR
    STOCK_DIR/TWSE_LimitUp_Pattern_Report.txt       → STOCK_DIR
    STOCK_DIR/evaluation_report.txt                   → STOCK_DIR（由 evaluate_recommendations.py 產出）
  輸出：
    final_report_YYYYMMDD.txt → REPORTS_DIR
    daily_report.txt          → REPORTS_DIR
"""

from pathlib import Path
from datetime import datetime
import csv as _csv
import json
import sys

# ── 路徑設定 ──────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from config import SYNC_DIR, HERMES_ROOT, STOCK_DIR, SCREEN_RESULTS_JSON
REPORTS_DIR = SYNC_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

TODAY = datetime.now().strftime("%Y%m%d")
TODAY_DISPLAY = datetime.now().strftime("%Y/%m/%d")

# ── 讀取輔助 ────────────────────────────────────────────────
BLANK_MSG = "（本區塊無資料）"

def read(path: Path, default: str = BLANK_MSG) -> str:
    if path.exists() and path.stat().st_size > 0:
        return path.read_text(encoding="utf-8-sig").strip()
    return default

# ── 讀取各區塊 ──────────────────────────────────────────────
whale     = read(REPORTS_DIR / "whale.txt")
lu_afterm = read(SYNC_DIR / "limit_up_aftermath_report.txt")
fin       = read(SYNC_DIR / "analyze_financial_report.txt")
ind_flow  = read(STOCK_DIR / "IndustryFlow" / f"industry_flow_{TODAY}.txt")
sc        = read(STOCK_DIR / "supply_chain_summary.txt")

# ── 讀取推薦績效回顧（eval_report → 新 Section 0）──────────
# evaluate_recommendations.py 每天 21:00 執行，記錄 30 天前推薦的績效
# 格式：🌟/👍/⚠️/❌ 狀態標記 + 摘要行
# 整合進晨報頂部，讓帥哥每天能看到上周推薦的實際表現
eval_report = read(STOCK_DIR / "evaluation_report.txt", default=None)

# 漲停埋伏人類可讀摘要（twse_limitup_pattern.py 產出，比 CSV 包含更多分析文字）
lu_txt = read(STOCK_DIR / "TWSE_LimitUp_Pattern_Report.txt", default=None)

# 低價潛力股（CSV → Markdown 表格）
vol_rows = []
vol_csv = SYNC_DIR / "vol_stable_alert.csv"
if vol_csv.exists():
    with open(vol_csv, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(_csv.DictReader(f)):
            if i >= 10:
                break
            code  = row.get("代碼", "").strip()
            name  = row.get("名稱", "").strip()
            price = row.get("現價", "").strip()
            chg   = row.get("漲跌%", "").strip()
            score = row.get("評分", "").strip()
            sig   = row.get("訊號", "").strip()
            if code:
                vol_rows.append((code, name, price, chg, score, sig))

# 漲停埋伏（CSV → Markdown 表格）
lu_rows = []
lu_csv = STOCK_DIR / "TWSE_LimitUp_Pattern.csv"
if lu_csv.exists():
    with open(lu_csv, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(_csv.DictReader(f)):
            if i >= 10:
                break
            code  = row.get("代碼", "").strip()
            name  = row.get("名稱", "").strip()
            price = row.get("收盤", "").strip()
            chg   = row.get("漲跌%", "").strip()
            vol_r = row.get("量比", "").strip()
            if code:
                lu_rows.append((code, name, price, chg, vol_r))

# ── 讀取 regime 進場/出場資料（screen_results.json）────────────
# 格式：{market:{regime, adx, above_ma200}, all:[{stock_code, stock_name, score,
#         current_signal:{in_entry, detail, price}, ...}]}
regime_data = None
if SCREEN_RESULTS_JSON.exists():
    try:
        with open(SCREEN_RESULTS_JSON, encoding="utf-8") as f:
            raw = json.load(f)
        if raw and isinstance(raw, dict):
            regime_data = raw
    except Exception:
        pass

# 讀 StockMarketInfo 補足股票名稱
stock_names_map = {}
smi_path = STOCK_DIR / "StockMarketInfo.csv"
if smi_path.exists():
    with open(smi_path, encoding="utf-8-sig") as f:
        for row in _csv.DictReader(f):
            code = row.get("stock_id", "").strip()
            name = row.get("stock_name", "").strip()
            if code:
                stock_names_map[code] = name

def get_name(code, fallback):
    return stock_names_map.get(str(code), fallback)

# ── 組裝 Markdown 報告 ─────────────────────────────────────
lines = []
lines.append(f"# 📊 台股晨報（{TODAY_DISPLAY}）")
lines.append("")
lines.append("> 依訊號強度排序：🟢進場 > 🔴出金 > 觀望")
lines.append("")

# ── Section 0：推薦績效回顧（evaluate_recommendations.py 21:00 產出）────────
if eval_report:
    eval_lines = eval_report.strip().splitlines()
    if eval_lines:
        # 只取摘要（包含 🌟/👍/⚠️/❌ 狀態行）與總結行
        summary_block = []
        for ln in eval_lines:
            if ln.strip().startswith("──"):
                if summary_block:
                    lines.append("## 📋 昨日推薦績效回顧")
                    lines.append("")
                summary_block.append(ln)
            elif any(s in ln for s in ["🌟", "👍", "⚠️", "❌", "➖", "總推薦", "🌟", "excellent", "ok", "marginal", "fail"]):
                summary_block.append(ln)
        if summary_block:
            lines.append("## 📋 昨日推薦績效回顧")
            lines.append("")
            for ln in summary_block[:8]:  # 最多8行，避免太長
                if ln.strip():
                    lines.append(ln.strip())
        lines.append("")

# ── Regime 進場/出局訊號（screen_results.json）────────────────────────────
if regime_data:
    market_info = regime_data.get("market", {})
    regime = market_info.get("regime", "unknown")
    adx    = market_info.get("adx", 0)
    above_ma200 = market_info.get("above_ma200", False)
    ma200  = market_info.get("ma200_value", 0)

    regime_icon = {"trending_up": "📈", "trending_down": "📉", "ranging": "📊", "mixed": "⚖️"}.get(regime, "⚖️")
    regime_label = {"trending_up": "多頭", "trending_down": "空頭", "ranging": "盤整", "mixed": "混合"}.get(regime, regime)

    # 解析進場/出局
    in_entry_list  = []   # in_entry=True
    out_entry_list = []   # in_entry=False（含死亡/膠著）
    for r in regime_data.get("all", []):
        if not isinstance(r, dict):
            continue
        cs = r.get("current_signal") or {}
        if cs.get("in_entry") is True:
            in_entry_list.append(r)
        else:
            out_entry_list.append(r)

    in_entry_list.sort(key=lambda x: x.get("score", 0), reverse=True)
    out_entry_list.sort(key=lambda x: x.get("score", 0), reverse=True)

    # 大盤標題行
    ma200_str = f"MA200={ma200:,.0f}" if ma200 else ""
    lines.append(f"## {regime_icon} 大盤局勢（{regime_label} {ma200_str} ADX={adx:.1f}）")
    lines.append("")
    lines.append(f"> 趨勢方向：{'↑ 多頭' if regime in ('trending_up',) else '↓ 空頭' if regime == 'trending_down' else '→ 盤整'}｜均線：{'✅ 站上MA200' if above_ma200 else '❌ 跌破MA200'}")
    lines.append("")

    # 進場候選（Top 8）
    if in_entry_list:
        lines.append(f"🟢 **進場訊號**（{len(in_entry_list)} 檔潛力股，顯示 Top 8）")
        lines.append("")
        for i, r in enumerate(in_entry_list[:8], 1):
            code   = r.get("stock_code", "")
            name   = get_name(code, r.get("stock_name", code))
            sig    = r.get("current_signal", {})
            detail = (sig.get("detail") or "").replace("觸", " 觸").replace(" 黃金", "｜黃金").replace(" 下軌", "｜下軌").replace(" 上軌", "｜上軌")
            score  = r.get("score", 0)
            wr     = r.get("win_rate", 0)
            ret    = r.get("total_return", 0)
            trades = r.get("num_trades", 0)
            label  = r.get("growth_value_label", "")
            label_str = f"[{label}] " if label else ""
            lines.append(f"  {i}. **{code}** {name}｜{label_str}{detail}")
            lines.append(f"     評分={score:,.0f}｜報酬={ret:.0f}%｜勝率={wr:.0f}%｜{trades}次交易")
        lines.append("")

    # 出局/觀望候選（Top 5，分數最高但目前不在進場段）
    if out_entry_list:
        lines.append(f"🔴 **出局/觀望訊號**（顯示 Top 5 歷史高分但目前膠著）")
        lines.append("")
        for i, r in enumerate(out_entry_list[:5], 1):
            code   = r.get("stock_code", "")
            name   = get_name(code, r.get("stock_name", code))
            sig    = r.get("current_signal", {})
            detail = (sig.get("detail") or "膠著").replace("觸", " 觸")
            score  = r.get("score", 0)
            wr     = r.get("win_rate", 0)
            ret    = r.get("total_return", 0)
            trades = r.get("num_trades", 0)
            label  = r.get("growth_value_label", "")
            label_str = f"[{label}] " if label else ""
            lines.append(f"  {i}. **{code}** {name}｜{label_str}{detail}")
            lines.append(f"     評分={score:,.0f}｜報酬={ret:.0f}%｜勝率={wr:.0f}%｜{trades}次交易")
        lines.append("")

# ① 大戶動向
if whale and whale != BLANK_MSG:
    lines.append("## 🐋 大戶動向")
    lines.append("")
    for ln in whale.splitlines():
        if ln.strip():
            lines.append(ln.strip())
    lines.append("")

# ② 漲停後續
if lu_afterm and lu_afterm != BLANK_MSG:
    lines.append("## 💥 漲停後續評估")
    lines.append("")
    for ln in lu_afterm.splitlines():
        if ln.strip():
            lines.append(ln.strip())
    lines.append("")

# ③ 產業資金流向
if ind_flow and ind_flow != BLANK_MSG:
    lines.append("## 📊 產業資金流向（近5交易日）")
    lines.append("")
    for ln in ind_flow.splitlines():
        if ln.strip() and not ln.strip().startswith("==="):
            lines.append(ln.strip())
    lines.append("")

# ④ 低價潛力股
if vol_rows:
    lines.append("## 🟢 低價潛力股（評分 Top 10）")
    lines.append("")
    lines.append("| 代碼 | 名稱 | 價格 | 漲跌 | 評分 | 訊號 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for code, name, price, chg, score, sig in vol_rows:
        lines.append(f"| {code} | {name} | ${price} | {chg} | {score} | {sig} |")
    lines.append("")

# ⑤ 漲停埋伏
if lu_rows:
    lines.append("## 🔴 漲停埋伏")
    lines.append("")
    # 先輸出人類可讀摘要（有的話）
    if lu_txt and lu_txt.strip():
        for ln in lu_txt.strip().splitlines()[:6]:
            stripped = ln.strip()
            if stripped and not stripped.startswith("="):
                lines.append(stripped)
        lines.append("")
    lines.append("| 代碼 | 名稱 | 價格 | 漲跌 | 量比 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for code, name, price, chg, vol_r in lu_rows:
        lines.append(f"| {code} | {name} | ${price} | {chg} | {vol_r}x |")
    lines.append("")

# ⑥ 上下游供應鏈
if sc and sc != BLANK_MSG:
    lines.append("## 🔗 上下游供應鏈動態")
    lines.append("")
    for ln in sc.splitlines():
        stripped = ln.strip()
        if stripped:
            lines.append(stripped)
    lines.append("")

# ⑦ 財報摘要
if fin and fin != BLANK_MSG:
    lines.append("## 📈 財報精華")
    lines.append("")
    for ln in fin.splitlines():
        if ln.strip():
            lines.append(ln.strip())
    lines.append("")

lines.append("---")
lines.append(f"*報告生成時間：{datetime.now().strftime('%Y/%m/%d %H:%M')} | 僅供參考，不構成投資建議*")

report_text = "\n".join(lines)

# ── 寫出檔案（先刪除舊檔，確保新檔） ────────────────────────
final_out = REPORTS_DIR / f"final_report_{TODAY}.txt"
daily_out = REPORTS_DIR / "daily_report.txt"

for p in [final_out, daily_out]:
    if p.exists():
        p.unlink()

final_out.write_text(report_text, encoding="utf-8")
daily_out.write_text(report_text, encoding="utf-8")

print(report_text)
print(f"\n✅ 報告已寫入：{final_out}")
