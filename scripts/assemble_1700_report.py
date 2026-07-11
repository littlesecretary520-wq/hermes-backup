"""
台股 17:00 分析管線 — 報告組裝腳本

使用場景：17:00 pipeline 最後一步（step 5），
         讀取所有分析腳本的產出（CSV + 報告檔），
         組裝成結構化報告並直接印出（stdout）。

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    vol_stable_alert.csv        → SYNC_DIR（低價潛力股）
    ma_trend_alert.csv          → SYNC_DIR（MA 趨勢掃描）
    indicators_history.csv       → BACKTEST_DIR
    analyze_financial_report.txt → SYNC_DIR（FIN_RPT）
  輸出：
    assemble_1700_summary.txt → SYNC_DIR（ASSEMBLE_SUMMARY）
"""

import csv
import sys
import os
from datetime import datetime
from pathlib import Path

# ── 路徑（統一從 config 讀）────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from config import SYNC_DIR, HERMES_ROOT, STOCK_DIR, BACKTEST_DIR, ASSEMBLE_SUMMARY, MA_TREND_CSV
from tg_utils.telegram_sender import send_markdown_report

VOL_CSV     = SYNC_DIR  / "vol_stable_alert.csv"
MA_CSV      = MA_TREND_CSV
FIN_RPT     = SYNC_DIR  / "analyze_financial_report.txt"
INDIC_CSV   = BACKTEST_DIR / "indicators_history.csv"

# ── 全市場股票名稱對照（TWSE CSV，覆蓋 1000+ 檔）────────────────────────────
# 快取：整個 script 生命週期內只解析一次
_TWSE_NAME_CACHE: dict | None = None


def load_twse_name_map() -> dict:
    """
    從最新 TWSE_MI_INDEX CSV 建立【代號→名稱】對照表。
    涵蓋上市普通股 1000+ 檔（StockList.csv 只有 31 檔完全不夠用）。
    """
    global _TWSE_NAME_CACHE
    if _TWSE_NAME_CACHE is not None:
        return _TWSE_NAME_CACHE

    name_map: dict = {}

    # 找最新日期的 TWSE CSV
    twse_files = sorted(STOCK_DIR.glob("TWSE_MI_INDEX.*.csv"), reverse=True)
    if not twse_files:
        # fallback：嘗試 StockList.csv（31 檔）
        sl = STOCK_DIR / "StockList.csv"
        if sl.exists():
            with open(sl, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    c = r.get("股票代號", "").strip()
                    n = r.get("股票名稱", "").strip()
                    if c and n:
                        name_map[c] = n
        _TWSE_NAME_CACHE = name_map
        return name_map

    latest = twse_files[0]
    try:
        with open(latest, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) < 2:
                    continue
                code = row[0].strip().strip('"')
                name = row[1].strip().strip('"')
                # 代號應為純數字或數字+字母，且長度合理（4-6碼）
                if (code.isdigit() and 4 <= len(code) <= 6) or (
                    code[:4].isdigit() and code[4:].isalpha() and len(code) <= 6
                ):
                    if name and name not in ("", "-"):
                        name_map[code] = name
    except Exception as e:
        print(f"⚠️ TWSE CSV 解析失敗 ({latest.name}): {e}", file=sys.stderr)

    _TWSE_NAME_CACHE = name_map
    return name_map


# ── 輔助函式 ─────────────────────────────────────────────────────────────────

def section(title, icon="📋"):
    """格式化區塊標題"""
    return f"\n{icon}  {title}"


def read_text(path):
    """讀取文字檔，失敗回空字串（不中斷）"""
    try:
        return Path(path).read_text(encoding="utf-8-sig").strip()
    except Exception:
        return ""


def read_csv(path):
    """讀取 CSV，回傳 (headers, rows)"""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            return reader.fieldnames or [], list(reader)
    except Exception:
        return [], []


def fmt_composite(val):
    """Composite 分數：70+=📈  40~69=➡  <40=📉"""
    try:
        v = float(val)
        if v >= 70:
            return f"{v:.1f} 📈"
        elif v >= 40:
            return f"{v:.1f} ➡"
        else:
            return f"{v:.1f} 📉"
    except (ValueError, TypeError):
        return str(val)


def name_col(code: str, name_map: dict) -> str:
    """取得股票名稱，查不到時回傳空字串（不用 —）"""
    return name_map.get(code.strip(), "")


# ── 組合報告 ─────────────────────────────────────────────────────────────────

def assemble():
    lines = []
    today = datetime.now().strftime("%Y/%m/%d")
    weekday = ["週一","週二","週三","週四","週五","週六","週日"][datetime.now().weekday()]

    # ── 抬頭 ──
    lines.append(f"📊 台股 17:00 收盤報告｜{today} {weekday}")
    lines.append("")

    # 全市場名稱對照（所有區塊共用）
    name_map = load_twse_name_map()

    # ── ① 低價潛力股（vol_stable_alert.csv） ──
    lines.append(section("① 低價潛力股｜MA5 量增選股", "📈"))
    headers, rows = read_csv(VOL_CSV)
    if rows:
        for r in rows[:5]:
            code = r.get("股票代號", "").strip()
            name = name_map.get(code, "")
            pe = r.get("P/E", "")
            close = r.get("收盤價", "")
            ma5vol = r.get("MA5均量", "")
            vol_gain = r.get("量增幅%", "")
            swing = r.get("波幅比", "")
            chg = r.get("漲跌%", "")
            lines.append(
                f"  {code} {name}\n"
                f"    P/E={pe} 收盤={close} MA5均量={ma5vol} 量增={vol_gain}% "
                f"波幅={swing} 漲跌={chg}"
            )
        if len(rows) > 5:
            lines.append(f"  …還有 {len(rows)-5} 檔（完整列表見 CSV）")
    else:
        lines.append("  今日無符合條件股票")
    lines.append("")

    # ── ② MA 趨勢掃描 ──
    lines.append(section("② 均線多頭排列｜MA5>MA20>MA60 且 MA5 向上", "📊"))
    headers, rows = read_csv(MA_CSV)
    if rows:
        # 表頭
        lines.append("```")
        lines.append(f"{'代號':<6} {'名稱':<8} {'收盤':>8} {'MA5':>8} {'MA20':>8} {'MA60':>8} {'漲跌':>7} {'維持':>4}")
        lines.append("-" * 70)
        for r in rows[:10]:
            code = r.get("股票代號", "").strip()
            name = name_map.get(code, "")
            close = r.get("收盤價", "")
            ma5 = r.get("MA5", "")
            ma20 = r.get("MA20", "")
            ma60 = r.get("MA60", "")
            chg = r.get("漲跌%", "")
            days = r.get("維持天數", "")
            lines.append(
                f"{code:<6} {name:<8} {close:>8} {ma5:>8} {ma20:>8} {ma60:>8} {chg:>7} {days:>4}日"
            )
        lines.append("```")
        if len(rows) > 10:
            lines.append(f"  …還有 {len(rows)-10} 檔（完整列表見 CSV）")
    else:
        lines.append("  今日無符合條件股票")
    lines.append("")

    # ── ③ 複合指標（indicators_history.csv 今日所有股票） ──
    lines.append(section("③ 複合指標｜Phase3 Composite", "🔬"))
    headers, rows = read_csv(INDIC_CSV)
    if rows:
        today_str = datetime.now().strftime("%Y%m%d")
        today_rows = [r for r in rows if r.get("date", "").strip() == today_str]
        if today_rows:
            today_rows.sort(key=lambda r: float(r.get("composite") or 0), reverse=True)
            lines.append(f"  共 {len(today_rows)} 檔｜{today_str}")
            lines.append("```")
            lines.append(
                f"{'代號':<6} {'名稱':<8} {'收盤':>8} {'評分':>5}  "
                f"{'20日報酬':>8} {'大戶比率':>8} {'連漲日':>6} {'法人5日淨買':>12}"
            )
            lines.append("-" * 73)
            for r in today_rows[:20]:
                code    = r.get("code", "").strip()
                name    = name_map.get(code, "")
                close   = r.get("close", "")
                comp    = r.get("composite", "")
                ret20   = r.get("ret_20d", "")
                ratio   = r.get("ratio", "")
                streak  = r.get("inst_streak", "")
                f5d     = r.get("foreign_5d", "")

                close_str  = f"{float(close):,.1f}" if close else "—"
                comp_str   = fmt_composite(comp)
                ret_str    = f"{float(ret20):+.1f}%" if ret20 else "N/A"
                ratio_str  = f"{float(ratio):.2f}x" if ratio else "N/A"
                streak_str = f"{streak}" if streak else "0"
                f5d_str    = f"{float(f5d):+,.0f}" if f5d else "—"

                lines.append(
                    f"{code:<6} {name:<8} {close_str:>8} {comp_str:>7}  "
                    f"{ret_str:>9} {ratio_str:>9} {streak_str:>6} {f5d_str:>13}"
                )
            lines.append("```")
            if len(today_rows) > 20:
                lines.append(f"  …還有 {len(today_rows)-20} 檔評分 70 以上（見 CSV）")
        else:
            lines.append("  無今日資料")
    else:
        lines.append("  無歷史資料")
    lines.append("")

    # ── ④ 財報分析摘要 ──
    lines.append(section("④ 財報分析｜StockList", "📋"))
    fin = read_text(FIN_RPT)
    if fin:
        for line in fin.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            # 跳過多餘分隔線
            if stripped.startswith("=") and len(stripped) > 30:
                continue
            if "財報分析報告" in stripped:
                continue
            lines.append("  " + line)
    else:
        lines.append("  無財報資料")
    lines.append("")

    # ── 結尾 ──
    lines.append("─" * 48)
    lines.append(f"  📅 報告時間：{datetime.now().strftime('%Y/%m/%d %H:%M')}")
    lines.append("  📁 完整資料：~/Documents/StockInfos/ 相關 CSV")
    lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    report = assemble()
    # 寫入摘要檔（供其他腳本讀取）
    ASSEMBLE_SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    ASSEMBLE_SUMMARY.write_text(report, encoding="utf-8-sig")
    print(report)
