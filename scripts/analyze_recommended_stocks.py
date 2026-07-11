"""
個股深度分析報告產生器。

使用場景：
  - 由 09:00 cron job (台股推薦個股深度分析) 執行
  - 讀取 StockInfos/backtest/screen_results.json（由 screen_stocks.py 產生）
  - 對每檔入選股票進行深度分析
  - 直接發送 Telegram 訊息到 chat_id 8098495225

分析維度：
  1. 法人資金流向（CSV 逐筆，解讀外资/投信/自營商方向）
  2. TDCC 持股結構（主力/散戶比、董監事持股）
  3. Composite 快取（inst_streak、inst_agree 等）
  4. 技術面黃金交叉細節
  5. IC 權重解讀（來自 backtest_engine_v2 IC 分析結果）

限制：
  - TPEx API 偶爾 hang，法人資料以 TWSE CSV 為主
  - 若股票不在 indicators_history（32檔名單），composite 相關維度顯示「無IC資料」

相關檔案：
  - 輸入：/tmp/stock_picker_result.json（由 stock_picker.py 產生，_paths.STOCK_PICKER_JSON）
  - 輸出：/tmp/recommended_analysis.json（本地快取，_paths.RECOMMENDED_JSON）
  - 依賴：TWSE/TPEx 三大法人 CSV、TDCC 持股 JSON、indicators_history.csv

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    stock_picker_result.json → STOCK_PICKER_JSON（由 08:30 盤前 job 產生）
    indicators_history.csv   → BACKTEST_DIR
    TWSE_3INSTI.*.csv      → STOCK_DIR / 三大法人買賣超日報
  輸出：
    recommended_analysis.json → RECOMMENDED_JSON（本地快取）
    直接發送 Telegram → send_markdown_report（由 telegram_sender.py 統一處理）

限制/注意事項：
  - TPEx API 偶爾 hang，法人資料以 TWSE CSV 為主
  - 若股票不在 indicators_history（32檔名單），composite 相關維度顯示「無IC資料」
  - send_markdown_report 失敗不回拋例外，只 log 錯誤
"""

import csv, io, json, sys, glob, re, urllib.request
from pathlib import Path
from datetime import datetime, date

from config import (
    STOCK_DIR, BACKTEST_DIR, HISTORY_DIR,
    STOCK_PICKER_JSON, RECOMMENDED_JSON, INDICATORS_CSV,
    RECOMMENDED_TELEGRAM_TXT, SCREEN_RESULTS_JSON,
)
from config import ensure_tmp_exists
from tg_utils.telegram_sender import send_markdown_report

INST_DIR     = STOCK_DIR / "三大法人買賣超日報"  # TWSE + TPEx 法人 CSV
HERMES_ROOT  = Path.home() / "AppData" / "Local" / "hermes"


# ── 工具 ──────────────────────────────────────────────

def parse_number(s: str) -> int:
    """把 '1,234,567' → 1234567"""
    if not s or not isinstance(s, str):
        return 0
    return int(s.replace(",", "").strip())

def latest_csv(prefix: str, ext: str = "csv") -> Path | None:
    """抓最新日期的 CSV"""
    pattern = INST_DIR / f"{prefix}.*{ext}"
    files = sorted(glob.glob(str(pattern)), reverse=True)
    return Path(files[0]) if files else None

# ── 股票名稱/價格查詢 ─────────────────────────────────────────────────
import glob, json as _json

_NAME_MAP: dict = {}

def _build_name_map():
    """延遲建立股票代碼→名稱對照表（TWSE MI_INDEX CSV）"""
    if _NAME_MAP:
        return
    files = sorted(glob.glob(str(STOCK_DIR / "TWSE_MI_INDEX.2026*.csv")), reverse=True)
    for fpath in files:
        try:
            import csv as _csv
            with open(fpath, encoding="utf-8-sig") as f:
                reader = _csv.reader(f)
                for row in reader:
                    if len(row) > 10:
                        code = row[0].strip()
                        try:
                            int(code)
                            _NAME_MAP[code] = row[1].strip()
                        except ValueError:
                            pass
            if _NAME_MAP:
                break
        except Exception:
            pass

_stock_info_cache: dict = {}

def enrich_stock_info(code: str) -> tuple[str, float, float]:
    """
    查股票名稱、現價、漲跌%。
    名稱：TWSE MI_INDEX CSV（本地）或 current_signal 裡的 price。
    價格：優先用 current_signal 的 price，否則從 history JSON 讀取。
    回傳 (name, close, change_pct)。
    """
    if code in _stock_info_cache:
        return _stock_info_cache[code]

    _build_name_map()
    name = _NAME_MAP.get(code, code)

    # 從 history JSON 拿現價（前一天收盤）
    hist_files = sorted(glob.glob(str(HISTORY_DIR / f"{code}.json")), reverse=True)
    close = 0.0
    chg_pct = 0.0
    if hist_files:
        try:
            with open(hist_files[0], encoding="utf-8") as f:
                hist = _json.load(f)
            if hist and len(hist) >= 2:
                cur = float(hist[-1].get("close", 0) or 0)
                prev = float(hist[-2].get("close", 0) or 0)
                close = cur
                chg_pct = (cur - prev) / prev * 100 if prev else 0.0
            elif hist:
                close = float(hist[-1].get("close", 0) or 0)
        except Exception:
            pass

    _stock_info_cache[code] = (name, close, chg_pct)
    return name, close, chg_pct

def load_twse_institutional(code: str, days: int = 5) -> dict:
    """
    讀取近 N 天 TWSE 法人買賣 CSV，回傳：
    {date_str: {外陸資, 投信, 自營商, 總計}, ...}

    CSV結構（以20260624為例）：
      L0: 標題
      L1: (blank)
      L2: header (證券代號,...)
      L3: (blank)
      L4+: data
    日期從檔名抓：TWSE_3INSTI.20260624.csv → 20260624
    """
    result = {}
    files = sorted(glob.glob(str(INST_DIR / "TWSE_3INSTI.*.csv")), reverse=True)
    for fpath in files[:days]:
        try:
            fname = Path(fpath).name                              # e.g. TWSE_3INSTI.20260624.csv
            date_match = re.search(r"(\d{8})", fname)            # 從檔名抓日期
            if not date_match:
                continue
            d = date_match.group(1)                               # 20260624

            with open(fpath, encoding="utf-8-sig") as f:
                raw = f.read()
            lines = raw.splitlines()
            # header 在 L2（L0=標題, L1=空白），資料從 L4 開始（L3=空白行）
            data_text = "\n".join(lines[2:])
            reader = csv.DictReader(io.StringIO(data_text))

            for row in reader:
                code_field = (row.get("證券代號") or "").strip()
                if code_field != code:
                    continue
                result[d] = {
                    "外陸資": parse_number(row.get("外陸資買賣超股數(不含外資自營商)", "")),
                    "投信":   parse_number(row.get("投信買賣超股數", "")),
                    "自營商": parse_number(row.get("自營商買賣超股數(自行買賣)", "")),
                    "總計":   parse_number(row.get("三大法人買賣超股數", "")),
                    "檔名":   (row.get("證券名稱") or "").strip(),
                }
                break
        except Exception:
            continue
    return result

def load_tpex_institutional(code: str, days: int = 5) -> dict:
    """讀取近 N 天 TPEx 法人 CSV（結構同 TWSE）"""
    result = {}
    files = sorted(glob.glob(str(INST_DIR / "TPEX_3INSTI.*.json")), reverse=True)
    for fpath in files[:days]:
        try:
            with open(fpath, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                item = data.get(code, {})
                d = fpath.stem.split(".")[-1]
                result[d] = {
                    "外陸資": 0,  # TPEx 不區分外资
                    "投信":   item.get("5d_trust", 0),
                    "自營商": item.get("5d_dealer", 0),
                    "總計":   item.get("5d_total", 0),
                    "檔名":   item.get("name", code),
                }
        except Exception:
            continue
    return result

def load_tdcc(code: str) -> dict:
    """讀取 TDCC 持股"""
    files = sorted(glob.glob(str(STOCK_DIR / f"TDCC_5_{code}.json")))
    if files:
        with open(files[-1], encoding="utf-8") as f:
            d = json.load(f)
            return d.get(code, d) if isinstance(d, dict) else {}
    return {}

def load_composite(code: str) -> dict:
    """讀取 indicators_history 中該檔的最新一筆（若有）"""
    ih = BACKTEST_DIR / "indicators_history.csv"
    if not ih.exists():
        return {}
    try:
        rows = list(csv.DictReader(open(ih, encoding="utf-8-sig")))
        matches = [r for r in rows if r.get("code", "").strip() == code]
        if matches:
            # 取最新日期
            latest = sorted(matches, key=lambda x: x.get("date", ""))[-1]
            return {k: v for k, v in latest.items() if v and v not in ("", "0", "0.0")}
        return {}
    except Exception:
        return {}

def interpret_inst_streak(streak: int | float) -> str:
    """法人連買天數的語意化解讀"""
    try:
        v = int(streak)
    except (TypeError, ValueError):
        return "無資料"
    if v >= 5:
        return f"✅✅ 連續{v}日買超（很強）"
    elif v >= 3:
        return f"✅ 連續{v}日買超（中等）"
    elif v >= 1:
        return f"⚠️ 連續{v}日買超（偏弱）"
    elif v == 0:
        return "⚠️ 法人無明顯連續買超"
    else:
        return f"❌ 連續{-v}日賣超"

def tech_verdict(note: str, days_5d_net: int, today_total: int) -> str:
    """技術面 + 法人流向的綜合判斷"""
    if "黃金交叉" in note:
        base = "MA10 黃金交叉 → 短線技術轉多"
    elif "死亡交叉" in note:
        base = "MA10 死亡交叉 → 短線技術轉空"
    elif "在 MA" in note:
        base = note
    else:
        base = note if note else "技術面無明確訊號"

    if today_total > 5000000:
        flow = "｜✅ 今日三大法人買超助攻"
    elif today_total < -5000000:
        flow = "｜❌ 今日三大法人賣超壓制"
    else:
        flow = "｜⚠️ 今日法人中性"

    return base + flow

def build_analysis(code: str, info: dict) -> dict:
    """對單一股票建立完整分析報告"""

    market = info.get("market", "TWSE")

    # ── 整理关键数据 ─────────────────────────────────
    # 法人流向：直接從 CSV 近5日資料計算（乾淨，不依賴快取）
    if market == "TWSE":
        inst_history = load_twse_institutional(code, days=5)
    else:
        inst_history = load_tpex_institutional(code, days=5)

    # TDCC
    tdcc_data = info.get("tdcc") or {}
    mr        = float(tdcc_data.get("main_retail", 0) or 0)
    mr_chg    = float(tdcc_data.get("main_retail_change", 0) or 0)
    director   = float(tdcc_data.get("director_pct", 0) or 0)

    # Composite（來自 indicators_history，若在32檔名單內才有資料）
    comp_data  = info.get("composite") or {}
    inst_streak = comp_data.get("inst_streak")
    inst_agree  = comp_data.get("inst_agree")
    composite_v = comp_data.get("composite")

    # 從 CSV 近5日資料計算法人流向
    if inst_history:
        sorted_dates = sorted(inst_history.keys(), reverse=True)
        net_5d     = sum(inst_history[d].get("外陸資",0) + inst_history[d].get("投信",0) + inst_history[d].get("自營商",0) for d in sorted_dates)
        foreign_5d = sum(inst_history[d].get("外陸資", 0) for d in sorted_dates)
        dealer_5d  = sum(inst_history[d].get("自營商", 0) for d in sorted_dates)
        today      = inst_history.get(sorted_dates[0], {}).get("總計", 0)   # 今日（最新日期）
    else:
        net_5d = foreign_5d = dealer_5d = today = 0
        sorted_dates = []

    # ── 法人流向解讀（近5日逐日明細）──
    inst_lines = []
    if inst_history:
        for d in sorted_dates:
            v = inst_history[d]
            f = v.get("外陸資", 0); t = v.get("投信", 0); dv = v.get("自營商", 0); tot = v.get("總計", 0)
            parts = []
            if f > 0:      parts.append(f"外资+{f/1000:.0f}K")
            elif f < 0:    parts.append(f"外资{f/1000:.0f}K")
            if t > 0:      parts.append(f"投信+{t/1000:.0f}K")
            elif t < 0:    parts.append(f"投信{t/1000:.0f}K")
            if dv > 0:     parts.append(f"自營+{dv/1000:.0f}K")
            elif dv < 0:  parts.append(f"自營{dv/1000:.0f}K")
            date_label = f"{d[:4]}/{d[4:6]}/{d[6:]}" if len(d)==8 else d
            inst_lines.append(f"  {date_label}: {' / '.join(parts)} (總{tot/1000:.0f}K)")
    else:
        inst_lines = ["（法人歷史資料讀取失敗）"]

    # ── 綜合解讀 ────────────────────────────────────
    verdict_parts = []

    # 法人方向
    if net_5d > 10000000:
        verdict_parts.append(f"✅ 法人5日淨買超 {net_5d/1000:.0f}K（動作積極）")
    elif net_5d > 0:
        verdict_parts.append(f"⚠️ 法人5日淨買超 {net_5d/1000:.0f}K（量能溫和）")
    else:
        verdict_parts.append(f"❌ 法人5日淨賣超 {abs(net_5d)/1000:.0f}K")

    # 外資方向（重要）
    if foreign_5d < -5000000:
        verdict_parts.append(f"❌ 外資5日大賣 {abs(foreign_5d)/1000:.0f}K（最大風險）")
    elif foreign_5d < 0:
        verdict_parts.append(f"⚠️ 外資5日賣超 {abs(foreign_5d)/1000:.0f}K")
    elif foreign_5d > 0:
        verdict_parts.append(f"✅ 外資5日買超 {foreign_5d/1000:.0f}K")

    # 自營商（已在上面從CSV計算）
    if dealer_5d > 0:
        verdict_parts.append(f"✅ 自營商5日買超 {dealer_5d/1000:.0f}K（特定主力護盤）")

    # 主力/散戶
    if mr > 1.2:
        verdict_parts.append(f"✅ 主力/散戶比 {mr:.3f}（主力主導）")
    elif mr > 0.8:
        verdict_parts.append(f"⚠️ 主力/散戶比 {mr:.3f}（雙方拉扯）")
    else:
        verdict_parts.append(f"❌ 主力/散戶比 {mr:.3f}（散戶/法人對做）")

    # 董監事
    if director >= 20:
        verdict_parts.append(f"✅ 董監事持股 {director:.1f}%（公司派動機強）")
    elif director >= 10:
        verdict_parts.append(f"⚠️ 董監事持股 {director:.1f}%")
    else:
        verdict_parts.append(f"❌ 董監事持股 {director:.1f}%（偏低）")

    # IC 相關
    if inst_streak is not None:
        verdict_parts.append(f"📊 inst_streak = {inst_streak} ({interpret_inst_streak(inst_streak)})")
    else:
        verdict_parts.append("📊 inst_streak = 無IC資料（不在32檔名單）")

    verdict = "\n".join(verdict_parts)

    # ── 風險與支撐 ───────────────────────────────────
    risks = []
    supports = []

    if foreign_5d < -5000000:
        risks.append("外资持續賣壓（最大風險）")
    if mr < 0.8:
        risks.append("散戶/法人對做格局")
    if mr_chg < -0.2:
        risks.append("主力持股本週下滑")
    if net_5d < 0:
        risks.append("法人總賣超")
    if today < -5000000:
        risks.append("今日法人賣壓沉重")

    if director >= 20:
        supports.append("董監事持股高（公司派不可能坐視不管）")
    if dealer_5d > 0:
        supports.append("自營商連續承接")
    if inst_streak is not None and int(inst_streak) >= 3:
        supports.append(f"法人連續{int(inst_streak)}天買超（慣性正向）")
    if composite_v is not None and float(composite_v) >= 60:
        supports.append(f"Composite分數 {composite_v}（產業相對強）")

    # ── 技術面解讀 ─────────────────────────────────
    tech_note = info.get("tech_note", "")
    tech_verdict_str = tech_verdict(tech_note, net_5d, today)

    # ── Smart Filter 原因 ────────────────────────────
    smart_reasons = info.get("smart_reasons", [])
    smart_note = "、".join(smart_reasons) if smart_reasons else "評分制排序"

    # ── 組裝完整報告 ────────────────────────────────
    short_score = info.get("short_score", 0)
    long_score  = info.get("long_score", 0)

    return {
        "code": code,
        "name": info.get("stock_name") or info.get("name") or "",
        "industry": info.get("industry", ""),
        "market": market,
        "close": info.get("close", 0),
        "change_pct": info.get("change_pct", 0),
        "short_score": short_score,
        "long_score": long_score,
        "tech_note": tech_note,
        "smart_note": smart_note,
        "inst_5d_summary": {
            "net_5d": net_5d,
            "foreign_5d": foreign_5d,
            "dealer_5d": dealer_5d,
            "today": today,
        },
        "inst_history_lines": inst_lines,   # 近5日法人明細（格式化字串列表）
        "tdcc": {
            "main_retail": round(float(mr), 3),
            "main_retail_change": round(float(mr_chg), 4),
            "director_pct": round(float(director), 2),
        },
        "composite": {
            "inst_streak": inst_streak,
            "inst_agree": inst_agree,
            "composite": composite_v,
        },
        "tech_verdict": tech_verdict_str,
        "verdict": verdict,
        "risks": risks,
        "supports": supports,
    }

def format_telegram_message(analysis: dict) -> str:
    """把單檔分析結果格式化成 Telegram 訊息"""
    code = analysis["code"]
    name = analysis["name"]
    close = analysis["close"]
    chg   = analysis["change_pct"]
    arrow = "▲" if chg >= 0 else "▼"

    # 第一行：代碼 名稱（無 Quote）
    first_line = f"🔍 {code} {name} {close} {arrow}{abs(chg):.2f}%"

    # ── 法人5日摘要 ──
    s_raw = analysis.get("inst_5d_summary", {})
    net   = float(s_raw.get("net_5d", 0) or 0)
    f5    = float(s_raw.get("foreign_5d", 0) or 0)
    d5    = float(s_raw.get("dealer_5d", 0) or 0)
    today = float(s_raw.get("today", 0) or 0)
    def k(n): return f"{n/1000:.0f}K"
    inst_lines = [
        f"📊 法人：5日净买={k(net)}",
        f"📊 外资={k(f5)}",
        f"📊 自營={k(d5)}",
        f"📊 今日={k(today)}",
    ]

    # ── 持股結構 ──
    tdcc = analysis.get("tdcc") or {}
    mr = float(tdcc.get("main_retail", 0) or 0)
    dp = float(tdcc.get("director_pct", 0) or 0)
    hold_lines = [
        f"🏦 主散比={mr:.3f}",
        f"🏦 董監={dp:.1f}%",
    ]

    # ── Composite ──
    comp = analysis["composite"]
    streak = comp.get("inst_streak")
    streak_str = str(int(streak)) if streak is not None else "無"
    comp_v = comp.get("composite")
    comp_str = f"{comp_v:.0f}" if comp_v is not None else "無"
    comp_lines = [
        f"📈 Composite={comp_str}",
        f"📈 inst_streak={streak_str}",
    ]

    # ── 技術面 ──
    tech_lines = [f"🔧 技術：{analysis['tech_note']}"]

    # ── 進場原因 ──
    reason_lines = [f"🎯 進場原因：{analysis['smart_note']}"]

    # ── 綜合解讀（每行獨立的 Quote）──
    verdict_lines = analysis["verdict"].split("\n")

    # ── 風險與支撐 ──
    risks    = analysis.get("risks", [])
    supports = analysis.get("supports", [])
    risk_support_lines = []
    if risks:
        risk_support_lines.append("⚠️ 風險：")
        risk_support_lines.extend(f"  · {r}" for r in risks[:3])
    if supports:
        risk_support_lines.append("✅ 支撐：")
        risk_support_lines.extend(f"  · {s}" for s in supports[:3])

    # ── 組合訊息：第一行無 Quote，其餘全部 Blockquote ──
    # Telegram Blockquote 內的 \n 無法斷段落，改用分隔線區分各區塊
    sections = []

    # 法人（每項一行）
    for ln in inst_lines:
        sections.append(ln)

    sections.append("────────")   # 分隔線
    # 持股結構
    for ln in hold_lines:
        sections.append(ln)

    sections.append("────────")
    # Composite
    for ln in comp_lines:
        sections.append(ln)

    sections.append("────────")
    # 技術面
    for ln in tech_lines:
        sections.append(ln)

    sections.append("────────")
    # 進場原因
    for ln in reason_lines:
        sections.append(ln)

    sections.append("────────")   # 分隔線（視覺上最清楚的分段）
    # 綜合解讀（不重複風險/支撐的內容，純信號）
    sections.append("📊 綜合解讀")
    for ln in verdict_lines:
        sections.append(ln)

    sections.append("────────")
    # 風險（3項）
    if risks:
        sections.append("⚠️ 風險")
        for ln in risks:
            sections.append(f"· {ln}")

    # 支撐（3項）
    if supports:
        sections.append("✅ 支撐")
        for ln in supports:
            sections.append(f"· {ln}")

    quoted = "\n".join(f"> {ln}" if ln else "> " for ln in sections)

    return first_line + "\n" + quoted

def main():
    # ── 先刪除舊產出，避免失敗後殘留舊資料 ─────────────────────────
    for old_file in [RECOMMENDED_JSON]:
        if old_file.exists():
            old_file.unlink()
            print(f"[清理] 刪除舊檔：{old_file}")

    # 讀取 stock_picker_result.json（08:30 盤前 job 產生）
    picker_output = STOCK_PICKER_JSON
    if not picker_output.exists():
        print("[ERROR] stock_picker_result.json not found", file=sys.stderr)
        sys.exit(1)

    with open(picker_output, encoding="utf-8") as f:
        data = json.load(f)

    # short_picks (短線 Top 2) + long_picks (長線 Top 5) = 最多 7 檔
    short = data.get("short_picks", [])
    long_ = data.get("long_picks", [])

    # 轉成 build_analysis 相容格式（統一用 stock_code / stock_name / close / change_pct）
    def _make_pick(p, source):
        code = p.get("code", "")
        return {
            "stock_code": code,
            "stock_name": p.get("name", code),
            "close": float(p.get("close") or 0),
            "change_pct": float(p.get("change_pct") or 0),
            "_source": source,
            "_raw": p,
        }

    all_picks = [_make_pick(p, "短線") for p in short] + \
                [_make_pick(p, "長線") for p in long_]

    print(f"[分析儀] 共 {len(all_picks)} 檔待分析：{[(p['stock_code'], p['stock_name']) for p in all_picks]}")

    # 資料已有 name/close/change_pct，直接使用（不再浪費時間 enrich）
    for pick in all_picks:
        print(f"  [pick] {pick['stock_code']} {pick['stock_name']} {pick['close']} {pick['change_pct']:+.2f}%")

    reports = {}
    for pick in all_picks:
        code = pick["stock_code"]
        print(f"  分析中：{code} {pick['stock_name']}...", end=" ", flush=True)
        try:
            analysis = build_analysis(code, pick)
            reports[code] = analysis
            print("OK")
        except Exception as e:
            print(f"FAIL: {e}")
            reports[code] = {"code": code, "name": pick.get("stock_name", ""), "error": str(e)}

    # 輸出格式化訊息
    messages = []
    for code, analysis in reports.items():
        if "error" in analysis:
            continue
        try:
            msg = format_telegram_message(analysis)
            messages.append({"code": code, "message": msg, "verdict": analysis.get("verdict", "")})
        except Exception as e:
            print(f"  格式化失敗 {code}: {e}")

    # 寫出 JSON
    RECOMMENDED_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(RECOMMENDED_JSON, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "reports": reports,
            "messages": messages,
        }, ensure_ascii=False, indent=2, fp=f)

    print(f"\n✅ 分析報告已寫入：{RECOMMENDED_JSON}")
    print(f"   格式化訊息：{len(messages)} 則")
    for m in messages:
        print(f"   ─ {m['code']} {m['message'].split(chr(10))[0]}")

    # ── LLM 重新排版（與 format_report_for_telegram.py 相同）──
    # Blockquote 在 Telegram 內的 \n 無法斷行，直接交給 LLM 排成適合呈現的格式
    from config import MINIMAX_API_KEY
    import urllib.request, urllib.error

    SYSTEM_PROMPT = r"""你是一個 Telegram 格式化助理。你的任務是：
1. 讀取用戶提供的台股個股分析內容
2. **完全不改變任何內容**（數字、股票代碼、名稱、數據全部原樣保留）
3. 只重新安排版面讓它更適合 Telegram 呈現

⚠️ 台股分析訊息格式鐵律（請嚴格遵守）：
- 第一行：🔍 代號 名稱 價格 漲跌%（無任何包裝，直接是這行）
- 其餘全部用 Blockquote（每行開頭加 > ，靠 \n 換行）
- 每個項目獨立一行，不要用 / 或 , 串聯
- 各分類之間用空行分隔，讓讀者一眼可區分「法人數據」「持股結構」「綜合解讀」「風險」「支撐」
- ✅ ❌ ⚠️ 📊 🔍 🏦 📈 🔧 🎯 等 Emoji 用於區分不同類型的資訊
- 禁止：不要用 **粗體**，不要用 HTML 標籤，不要用表格

排版層次（由上到下）：
1. 法人數據（5日净买/外资/自營/今日）
2. 持股結構（主散比/董監）
3. Composite / inst_streak
4. 技術面（黃金交叉等）
5. 進場原因
6. 綜合解讀（❌ ✅ 信號）
7. 風險（⚠️）
8. 支撐（✅）

請直接輸出排版後的 Blockquote 格式內容（第一行無 >，其餘每行開頭 >），不要加任何前置說明，不要加 ```markdown 包裝。"""

    if not MINIMAX_API_KEY:
        print("⚠️ 無 MINIMAX_API_KEY，跳過 LLM 排版，直接寫入原始內容")
        RECOMMENDED_TELEGRAM_TXT.parent.mkdir(parents=True, exist_ok=True)
        report_content = "\n\n".join(m["message"] for m in messages)
        RECOMMENDED_TELEGRAM_TXT.write_text(report_content, encoding="utf-8")
    else:
        print(f"📝 LLM 重新排版中（{len(messages)} 檔）...")
        formatted_messages = []
        for i, m in enumerate(messages, 1):
            print(f"   排版 {i}/{len(messages)}：{m['code']}...", end=" ", flush=True)
            payload = json.dumps({
                "model": "MiniMax-Text-01",
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": f"請重新排版以下台股分析訊息：\n\n{m['message']}"},
                ],
                "temperature": 0.1,
                "max_tokens": 4000,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.minimaxi.chat/v1/chat/completions",
                data=payload,
                headers={"Authorization": f"Bearer {MINIMAX_API_KEY}", "Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    result = json.loads(resp.read().decode("utf-8"))
                    content = result["choices"][0]["message"]["content"].strip()
                    # 去除 LLM 可能加的 ```markdown 包裝
                    if content.startswith("```"):
                        content = content.split("\n", 1)[1]
                    if content.endswith("```"):
                        content = content.rsplit("\n", 1)[0]
                    formatted_messages.append(content.strip())
                    print("✅")
            except Exception as e:
                print(f"⚠️ 失敗，回退原始內容：{e}")
                formatted_messages.append(m["message"])

        report_content = "\n\n".join(formatted_messages)

        # ── 後處理：確保第一行無 >，其餘全部加 Blockquote 前綴 ──
        def add_blockquote(text: str) -> str:
            """剥除第一行可能有的 > 前綴（LLM 輸出常自帶），再統一加 >"""
            lines = text.split("\n")
            # 第一行：移除可能殘留的 > 或空白
            first = lines[0].lstrip("> ").lstrip()
            # 其餘：全部加 > 前綴（若已有 > 不重複加）
            rest_lines = []
            for ln in lines[1:]:
                stripped = ln.lstrip("> ").rstrip()
                rest_lines.append(f"> {stripped}" if stripped else ">")
            return first + ("\n" + "\n".join(rest_lines) if rest_lines else "")

        report_content = "\n\n".join(add_blockquote(fm) for fm in formatted_messages)

        RECOMMENDED_TELEGRAM_TXT.parent.mkdir(parents=True, exist_ok=True)
        RECOMMENDED_TELEGRAM_TXT.write_text(report_content, encoding="utf-8")
        print(f"📝 LLM 排版完成：{RECOMMENDED_TELEGRAM_TXT}")

    print(f"\n✅ 報告已寫入：{RECOMMENDED_TELEGRAM_TXT}")
    ok = send_markdown_report(RECOMMENDED_TELEGRAM_TXT)
    print(f"{'✅ Telegram 文字發送成功' if ok else '⚠️ Telegram 文字發送失敗（已寫入檔案）'}")

    # ── 繪製技術線圖並發送到 Telegram ────────────────────────────────
    try:
        _draw_and_send_charts([pick["_raw"] for pick in all_picks])
    except Exception as e:
        print(f"⚠️ 圖表繪製失敗：{e}")


def _draw_and_send_charts(picks: list):
    """Draw K-line charts from local history JSON and send to Telegram."""
    import pandas as pd
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm
    from pathlib import Path

    fm.fontManager.addfont("C:/Windows/Fonts/msjhbd.ttc")
    plt.rcParams["font.family"] = "Microsoft JhengHei"
    plt.rcParams["axes.unicode_minus"] = False

    # Local history path
    HISTORY_DIR = Path("C:/Users/Claw/Documents/StockInfos/backtest/history")

    # Build code -> name map from TWSE CSV
    import csv as _csv
    _names = {}
    try:
        twse_files = sorted(Path("C:/Users/Claw/Documents/StockInfos").glob("TWSE_MI_INDEX.2026*.csv"))
        if twse_files:
            with open(twse_files[-1], encoding="utf-8-sig") as f:
                for row in _csv.DictReader(f):
                    code = row.get("stock_id", "").strip()
                    if code:
                        _names[code] = row.get("stock_name", "").strip()
    except Exception:
        pass

    # ── Load and cache TWSE official OHLCV data ──────────────────────────
    import csv as _csv
    _twse_cache: dict[str, dict] = {}   # date_str → {code: {open,high,low,close,vol}}

    def _load_twse_official():
        """Load all TWSE CSV files into cache {date: {code: OHLCV}}."""
        if _twse_cache:
            return
        twse_dir = Path("C:/Users/Claw/Documents/StockInfos")
        for twse_f in sorted(twse_dir.glob("TWSE_MI_INDEX.*.csv")):
            date_str = twse_f.stem.split(".")[1]          # "20260204"
            date_yh  = f"{date_str[0:4]}-{date_str[4:6]}-{date_str[6:8]}"  # "2026-02-04"
            day_cache: dict = {}
            with open(twse_f, encoding="utf-8-sig") as f:
                for r in _csv.reader(f):
                    if len(r) >= 9 and r[0].strip('"').isdigit():
                        code = r[0].strip('"')
                        if 1000 <= int(code) <= 9999:
                            try:
                                day_cache[code] = {
                                    "open":  float(r[5].replace(',', '')),
                                    "high":  float(r[6].replace(',', '')),
                                    "low":   float(r[7].replace(',', '')),
                                    "close": float(r[8].replace(',', '')),
                                    "vol":   int(r[2].replace(',', '')),
                                }
                            except Exception:
                                pass
            _twse_cache[date_yh] = day_cache
        print(f"  [TWSE] Loaded {len(_twse_cache)} days from CSV")

    _load_twse_official()

    def _load_history(code: str, days: int = 180) -> tuple[pd.DataFrame | None, list]:
        """
        優先從 TWSE CSV（2025-07 起）讀取乾淨 OHLCV，
        2025-07 之前用 Yahoo JSON 補完（去重後）。
        同時去除 Yahoo JSON 中的重複日期記錄。
        """
        hist_file = HISTORY_DIR / f"{code}.json"
        if not hist_file.exists():
            return None, []
        with open(hist_file) as f:
            raw = _json.load(f)
        if not raw:
            return None, []

        # ── Step 1: 從 TWSE CSV 建立該股票乾淨日線（2025-07 起）────────
        twse_records = {}
        TWSE_START = pd.Timestamp("2025-07-01")
        for date_str, day_data in _twse_cache.items():
            if code in day_data and pd.Timestamp(date_str) >= TWSE_START:
                tw = day_data[code]
                twse_records[date_str] = {
                    "open":   tw["open"],
                    "high":   tw["high"],
                    "low":    tw["low"],
                    "close":  tw["close"],
                    "volume": float(tw["vol"]),
                    "date":   pd.Timestamp(date_str),
                }

        # ── Step 2: Yahoo JSON 去重（同一日期保留最後一筆）────────────
        df_yh = pd.DataFrame(raw)
        df_yh["date"] = pd.to_datetime(df_yh["date"])
        df_yh = df_yh.drop_duplicates(subset=["date"], keep="last").sort_values("date")
        df_yh = df_yh.reset_index(drop=True)
        df_yh = df_yh.astype({"volume": float})

        # ── Step 3: 合併 ─────────────────────────────────────────────
        # Yahoo 覆蓋範圍
        yh_dates = set(df_yh["date"].dt.strftime("%Y-%m-%d"))

    def _load_history(code: str, days: int = 180) -> tuple[pd.DataFrame | None, list]:
        """
        優先從 TWSE CSV（2025-07 起）讀取乾淨 OHLCV，2025-07 之前用 Yahoo JSON 補完。
        同時去除 Yahoo JSON 中的重複記錄，及 Yahoo 填入的台股非交易日假資料。
        """
        hist_file = HISTORY_DIR / f"{code}.json"
        if not hist_file.exists():
            return None, []
        with open(hist_file) as f:
            raw = _json.load(f)
        if not raw:
            return None, []

        # ── Step 1: Yahoo JSON 去重 ───────────────────────────────────
        df_yh = pd.DataFrame(raw)
        df_yh["date"] = pd.to_datetime(df_yh["date"])
        df_yh = df_yh.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
        df_yh = df_yh.astype({"volume": float})

        # ── Step 2: TWSE CSV（2025-07 起）建立該股票乾淨日線 ───────────
        twse_records: dict = {}
        TWSE_START = pd.Timestamp("2025-07-01")
        for date_str, day_data in _twse_cache.items():
            if code in day_data and pd.Timestamp(date_str) >= TWSE_START:
                tw = day_data[code]
                twse_records[date_str] = {
                    "open":   tw["open"],
                    "high":   tw["high"],
                    "low":    tw["low"],
                    "close":  tw["close"],
                    "volume": float(tw["vol"]),
                    "date":   pd.Timestamp(date_str),
                }

        # ── Step 3: 合併：TWSE 優先覆蓋，Yahoo 補其餘 ────────────────
        # 先把 TWSE 覆蓋的範圍內所有 Yahoo 記錄排除（避免假日假資料干擾）
        twse_date_set = set(twse_records.keys())
        merged: list = []
        for date_str, rec in twse_records.items():
            merged.append(rec)
        for _, row in df_yh.iterrows():
            d_str = row["date"].strftime("%Y-%m-%d")
            if d_str not in twse_date_set:
                merged.append({
                    "open":   row["open"],
                    "high":   row["high"],
                    "low":    row["low"],
                    "close":  row["close"],
                    "volume": float(row["volume"]),
                    "date":   row["date"],
                })

        if not merged:
            return None, []

        df = pd.DataFrame(merged).sort_values("date").tail(days).reset_index(drop=True)

        # ── Step 4: 移除 Yahoo 填入的台股非交易日假資料 ────────────────
        # 與前一筆收盤差距 >30% → 幾乎肯定是 Yahoo 在假日填入的假資料
        bad_dates: list = []
        clean_rows: list = []
        prev_close: float | None = None
        for _, row in df.iterrows():
            c = row["close"]
            if prev_close is not None and c > 0 and prev_close > 0:
                jump = abs(c - prev_close) / prev_close
                if jump > 0.30:
                    bad_dates.append(row["date"].strftime("%Y-%m-%d"))
                    continue
            clean_rows.append(row)
            prev_close = c
        df = pd.DataFrame(clean_rows).reset_index(drop=True)

        df["MA5"]  = df["close"].rolling(5).mean()
        df["MA20"] = df["close"].rolling(20).mean()
        df["MA60"] = df["close"].rolling(60).mean()
        return df, bad_dates

    import json as _json

    _data = {}
    for p in picks:
        code = p.get("code", "")
        name = _names.get(code) or p.get("name") or code
        df, bad_dates = _load_history(code, days=180)
        if df is not None and len(df) >= 60:
            _data[code] = (name, df)
            if bad_dates:
                print(f"  [chart] {code} {name} ok ({len(df)} days) | ❌ corrected: {', '.join(bad_dates)}")
            else:
                print(f"  [chart] {code} {name} ok ({len(df)} days)")
        else:
            print(f"  [chart] {code} skipped (insufficient data)")

    if not _data:
        print("No data for charts")
        return

    BG    = "#111111"
    AXBG  = "#1a1a1a"
    GRID  = "#333333"
    TEXT  = "#e0e0e0"
    COLORS = {
        "up":   "#e74c3c",
        "down": "#27ae60",
        "ma5":  "#ff6b6b",
        "ma20": "#4dabf7",
        "ma60": "#69db7c",
    }

    from matplotlib.gridspec import GridSpec

    n = len(_data)
    fig = plt.figure(figsize=(16, 4.0 * n), facecolor=BG)

    # n stocks × 2 rows each (price 3x, vol 1x), share x within each pair
    gs = GridSpec(
        n * 2, 1,
        figure=fig,
        height_ratios=[3, 1] * n,
        hspace=0.00,
    )
    fig.suptitle(
        "個股技術線圖  MA5 / MA20 / MA60（近180日）",
        fontsize=16, fontweight="bold", y=0.97, color=TEXT,
        fontfamily="Microsoft JhengHei",
    )

    for idx, (code, (name, df)) in enumerate(_data.items()):
        ax_price = fig.add_subplot(gs[idx * 2])
        ax_vol   = fig.add_subplot(gs[idx * 2 + 1], sharex=ax_price)

        # ── Volume (drawn first = behind) ────────────────────────────────
        ax_vol.set_facecolor(AXBG)
        for spine in ax_vol.spines.values():
            spine.set_color(GRID)
        ax_vol.tick_params(labelcolor=TEXT, colors=TEXT, labelsize=7)
        ax_vol.set_xlim(-0.6, len(df) - 0.4)
        ax_vol.spines["top"].set_visible(False)
        ax_vol.spines["right"].set_visible(False)
        ax_vol.spines["left"].set_visible(False)
        ax_vol.tick_params(bottom=False, labelbottom=False, left=False, labelleft=False)

        # Volume normalization
        max_vol = df["volume"].max()
        min_vol = df["volume"].min()
        norm_vol = plt.Normalize(min_vol, max_vol)
        vol_colors = [plt.cm.Blues(0.30 + 0.70 * (1 - norm_vol(v))) for v in df["volume"]]
        ax_vol.set_ylim(0, max_vol * 1.05)

        x_pos = np.arange(len(df))
        ax_vol.bar(
            x_pos, df["volume"].values,
            color=vol_colors, width=0.7, linewidth=0,
            align="center", zorder=1,
        )

        # ── Price axis (on top of volume) ────────────────────────────────
        ax_price.set_facecolor(AXBG)
        for spine in ax_price.spines.values():
            spine.set_color(GRID)
        ax_price.tick_params(labelcolor=TEXT, colors=TEXT, labelsize=8)
        ax_price.set_xlim(-1, len(df))
        price_lo = df["low"].min() * 0.95
        price_hi = df["high"].max() * 1.10   # 10% headroom for title label
        ax_price.set_ylim(price_lo, price_hi)
        ax_price.set_xticks(list(range(0, len(df), 20)))
        ax_price.set_xticklabels([])
        ax_price.set_ylabel("")

        lc  = df["close"].iloc[-1]
        l5  = df["MA5"].iloc[-1]
        l20 = df["MA20"].iloc[-1]
        l60 = df["MA60"].iloc[-1]
        # K-candle on top of volume
        for i, row in df.iterrows():
            o, h, l, c = row["open"], row["high"], row["low"], row["close"]
            color = COLORS["up"] if c >= o else COLORS["down"]
            ax_price.plot([i, i], [l, h], color=color, linewidth=0.8, zorder=2)
            bottom = min(o, c)
            height = max(abs(c - o), 0.001)
            ax_price.add_patch(plt.Rectangle(
                (i - 0.35, bottom), 0.7, height,
                facecolor=color, edgecolor=color, linewidth=0.4, zorder=2,
            ))
        ax_price.plot(df.index, df["MA5"],  color=COLORS["ma5"],  linewidth=1.2, label="MA5",  zorder=3)
        ax_price.plot(df.index, df["MA20"], color=COLORS["ma20"], linewidth=1.2, label="MA20", zorder=3)
        ax_price.plot(df.index, df["MA60"], color=COLORS["ma60"], linewidth=1.2, label="MA60", zorder=3)
        # Price axis on the right
        ax_price.yaxis.set_ticks_position("right")
        ax_price.yaxis.set_label_position("right")
        ax_price.legend(loc="upper left", fontsize=8, framealpha=0.6,
                        facecolor=AXBG, labelcolor=TEXT, edgecolor=GRID)
        ax_price.grid(True, alpha=0.25, linestyle="--", color=GRID)

        # ── Stock name label (inside price subplot, top-right, data coords) ──
        # Y: 95% up the price range so it's above candles/lines
        price_top = df["high"].max() * 1.02
        fig.text(1.0, 0.96,           # 1.0=right edge of subplot in Axes-fraction, 0.96=near top
                f"{code} {name}\nClose:{lc:,.0f} MA5:{l5:,.0f} MA20:{l20:,.0f} MA60:{l60:,.0f}",
                fontsize=9, fontweight="bold", color=TEXT,
                fontfamily="Microsoft JhengHei",
                va="top", ha="right", transform=ax_price.transAxes,
                multialignment="right")

    fig.subplots_adjust(left=0.06, right=0.94, top=0.93, bottom=0.03)
    chart_path = Path("C:/Users/Claw/AppData/Local/hermes/profiles/bigdataanalyst/charts_09_stocks_180d.png")
    chart_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(chart_path, dpi=130, facecolor=BG)
    plt.close()
    print(f"  [chart] Saved: {chart_path}")

    # ── Send to Telegram ──────────────────────────────────────────────
    try:
        from config import TELEGRAM_BOT_TOKEN, TELEGRAM_USER_ID
        import urllib.request as _urllib
        import uuid as _uuid

        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
        with open(chart_path, "rb") as img:
            img_data = img.read()

        boundary = _uuid.uuid4().hex
        bp = "--" + boundary
        CRLF = "\r\n"
        parts = (
            f"{bp}{CRLF}"
            f'Content-Disposition: form-data; name="chat_id"{CRLF}{CRLF}'
            f"{TELEGRAM_USER_ID}{CRLF}"
            f"{bp}{CRLF}"
            f'Content-Disposition: form-data; name="photo"; filename="{chart_path.name}"{CRLF}'
            f"Content-Type: image/png{CRLF}{CRLF}"
        ).encode()
        body = parts + img_data + f"{CRLF}{bp}--{CRLF}".encode()

        req = _urllib.Request(
            url, data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with _urllib.urlopen(req, timeout=60) as resp:
            result = _json.loads(resp.read().decode("utf-8"))
            if result.get("ok"):
                print("  [chart] Telegram photo sent ok")
            else:
                print(f"  [chart] Telegram error: {result}")
    except Exception as e:
        print(f"  [chart] Send failed: {e}")

if __name__ == "__main__":
    main()
