"""
股票新聞格式化模組。

使用場景：
  - 輸入：stock_news_fetcher.py 輸出的 JSON 字串（乾淨結構化資料）
  - 輸出：可直接貼給用戶的格式化 Telegram 字串
  - 職責：只負責呈現邏輯，不問去哪裡拿資料

限制/注意事項：
  - 只做呈現，任何過濾/抓取邏輯都不在這裡
  - 格式化時依據 market 欄位區分 TW/US 格式
  - 無新聞時顯示「近 N 天無重大新聞」而非空白

相關檔案：
  - 輸入：stock_news_fetcher.py 的 JSON 輸出
  - 輸出：Telegram Markdown 格式化字串
  - Caller：weekday_stock_news_scan、weekday_us_stock_news_scan 等 AI prompt

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：無（被 import 作為工具函式庫）
  輸出：stdout（作為函式庫，無直接檔案輸出）

Formatter 介面定義（每個方法即是一種輸出格式）：
  format_tw_news(stocks_json: str) -> str   # 台股新聞格式
  format_us_news(stocks_json: str) -> str   # 美股新聞格式
  format_tw_compact(stocks_json: str) -> str  # 台股精簡格式（for LINE）
  format_us_report(json_str: str) -> str     # 美股完整報告（for weekday_us_stock_news_scan）

格式化語法選擇规则（重要）：
  - >>> Telegram HTML mode（deliver=telegram + send_message）→ 使用 > Markdown blockquote
  - >>> no_agent script 純文字輸出 → 使用 > Markdown blockquote（Telegram 原生支援）
  - >>> AI prompt 輸出 / 三層式格式（帥哥偏好）→ 使用 ↳ 縮排（format_scan_entry 等）
  - >>> 絕對禁止：AI prompt 內摻 > blockquote + sendMessage HTML parse 混用，會產生 literal > 外漏

CLI 用法（weekday_us_stock_news_scan cron 直接 pipe JSON）：
  python stock_news_formatter.py US  < input.json
  python stock_news_formatter.py TW  < input.json
  python stock_news_formatter.py US_COMPACT  < input.json
"""


import json
from datetime import datetime
from typing import Any, Dict, List, Optional


# =============================================================================
# 符號對照
# =============================================================================

def _arrow(pct: Optional[float]) -> str:
    """根據漲跌百分比回傳對應箭頭符號。"""
    if pct is None:
        return ""
    if pct > 0:
        return "▲"
    elif pct < 0:
        return "▼"
    return "—"  # 平盤


def _us_arrow(pct: Optional[float]) -> str:
    """美股格式：+ / - / ="""
    if pct is None:
        return ""
    if pct > 0:
        return "+"
    elif pct < 0:
        return ""
    return "="


def fmt_composite(val) -> str:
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


def _pct_str(pct: Optional[float], sign: bool = True) -> str:
    """格式化百分比為字串。"""
    if pct is None:
        return "N/A"
    if sign and pct > 0:
        return f"+{pct:.2f}%"
    return f"{pct:.2f}%"


# =============================================================================
# 核心格式化
# =============================================================================

def _format_single_tw(stock: Dict[str, Any], days: int = 3) -> str:
    """
    格式化單一檔台股為標準格式。

    台股格式：
    [代碼] [名稱] 價格 ▲/▼% （第一行）
    > 新聞摘要（第二行，> 後空一格）
    📊技術策略：進場訊號｜績效：報酬% 勝率% 交易次數
    """
    code = stock.get("code", "")
    name = stock.get("name", "")
    price = stock.get("price")
    change_pct = stock.get("change_pct")
    news = stock.get("news", [])
    has_event = stock.get("has_event", False)
    event_desc = stock.get("event_desc", "")

    # 第一行：代碼 名稱 價格 漲跌%（不包 Quote）
    price_str = f"${price:.0f}" if price is not None else "N/A"
    arrow = _arrow(change_pct)
    pct_str = _pct_str(change_pct)
    line1 = f"{code} {name} {price_str} {arrow}{pct_str}"

    # 第二行：新聞摘要 or 事件 or 無新聞（用 >  包起來）
    if has_event and event_desc:
        summary = event_desc
    elif news:
        summary = news[0].get("summary", "無摘要")
        if len(summary) > 150:
            summary = summary[:150] + "…"
    else:
        summary = f"近 {days} 天無重大新聞"

    line2 = f"> {summary}"

    # 第三行：技術訊號（用 >  包起來）
    # 由 caller 的 prompt 決定內容，這裡預留格式
    signal = stock.get("technical_signal", "")
    signal_type = stock.get("signal_type", "")
    strategy = stock.get("strategy", "")
    bt = stock.get("backtest", {})
    ret = bt.get("報酬")
    win = bt.get("勝率")
    trades = bt.get("交易次數")

    if signal and signal_type:
        ret_str = f"{ret:.1f}%" if ret is not None else "—"
        win_str = f"{win:.1f}%" if win is not None else "—"
        trades_str = str(trades) if trades is not None else "—"
        line3 = f"> 📊技術策略：〔{signal}〕{signal_type}｜績效：報酬 {ret_str} 勝率 {win_str} 交易 {trades_str} "
    elif strategy:
        line3 = f"> 🎯 策略：{strategy} "
    else:
        line3 = ""

    return "\n".join(filter(None, [line1, line2, line3]))


def _format_single_us(stock: Dict[str, Any], days: int = 3) -> str:
    """
    格式化單一檔美股為標準格式。

    美股格式：
    ## [代碼] [名稱] — $XXX (±X.XX%)
    > 新聞摘要與重點
    """
    code = stock.get("code", "")
    name = stock.get("name", "")
    price = stock.get("price")
    change_pct = stock.get("change_pct")
    news = stock.get("news", [])
    has_event = stock.get("has_event", False)
    event_desc = stock.get("event_desc", "")

    # 第一行（不包 Quote）
    price_str = f"${price:.2f}" if price is not None else "N/A"
    arrow = _us_arrow(change_pct)
    pct_str = _pct_str(change_pct, sign=True)
    line1 = f"## [{code}] [{name}] — {price_str} ({arrow}{pct_str})"

    # 第二行（用 >  包起來）
    if has_event and event_desc:
        summary = event_desc
    elif news:
        summary = news[0].get("summary", "無摘要")
        if len(summary) > 150:
            summary = summary[:150] + "…"
    else:
        summary = f"近 {days} 天無重大新聞"

    line2 = f"> {summary}"

    return "\n".join([line1, line2])


def _format_news_block(news: List[Dict], max_items: int = 3, days: int = 3) -> str:
    """
    格式化多則新聞為一區塊。

    只取最新的 max_items 則新聞。
    """
    if not news:
        return f"> 近 {days} 天無重大新聞 "

    lines = []
    for i, item in enumerate(news[:max_items], 1):
        title = item.get("title", "")
        date = item.get("date", "")
        source = item.get("source", "")
        summary = item.get("summary", "")

        if len(summary) > 120:
            summary = summary[:120] + "…"

        header = f"{i}. {title}（{date}）"
        lines.append(f"> {header} ")
        lines.append(f"  {summary}")

    return "\n".join(lines)


# =============================================================================
# 公開 API
# =============================================================================

def format_tw_news(json_str: str, days: int = 3) -> str:
    """
    台股新聞格式化——標準版本（for weekday_stock_news_scan）。

    輸入：stock_news_fetcher.py 的 JSON 輸出
    輸出：可直接發送的 Telegram Markdown 字串

    格式：
    [代碼] [名稱] 價格 ▲/▼%
    > 新聞摘要
    """
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return f"> [格式化錯誤] 無法解析 JSON：{json_str[:100]}"

    stocks = data.get("stocks", [])
    if not stocks:
        return "> 今日無股票資料"

    fetch_date = data.get("fetch_date", datetime.now().strftime("%Y-%m-%d"))
    lines = [f"📅 台股重點報告（{fetch_date}）\n"]

    for stock in stocks:
        lines.append(_format_single_tw(stock, days))
        lines.append("")  # 空行分隔

    return "\n".join(lines).strip()


def format_us_news(json_str: str, days: int = 3) -> str:
    """
    美股新聞格式化——標準版本（for weekday_us_stock_news_scan）。

    輸入：stock_news_fetcher.py 的 JSON 輸出
    輸出：可直接發送的 Telegram Markdown 字串

    格式：
    ## [代碼] [名稱] — $XXX (±X.XX%)
    > 新聞摘要與重點
    """
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return f"> [格式化錯誤] 無法解析 JSON：{json_str[:100]}"

    stocks = data.get("stocks", [])
    if not stocks:
        return "> 今日無美股資料"

    fetch_date = data.get("fetch_date", datetime.now().strftime("%Y-%m-%d"))
    lines = [f"📅 美股重點報告（{fetch_date}）\n"]

    for stock in stocks:
        lines.append(_format_single_us(stock, days))
        lines.append("")

    return "\n".join(lines).strip()


def format_tw_compact(json_str: str, days: int = 3) -> str:
    """
    台股新聞格式化——精簡版本（for LINE 推送）。

    LINE 不支援 Markdown 表格，用最精簡文字呈現：
    [代碼] 名稱 現價 漲跌% | 新聞摘要（最新一則，60字內）
    """
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return "[格式化錯誤]"

    stocks = data.get("stocks", [])
    if not stocks:
        return "今日無股票資料"

    fetch_date = data.get("fetch_date", datetime.now().strftime("%Y-%m-%d"))
    lines = [f"📊 台股快報 {fetch_date}\n"]

    for stock in stocks:
        code = stock.get("code", "")
        name = stock.get("name", "")
        price = stock.get("price")
        change_pct = stock.get("change_pct")
        news = stock.get("news", [])

        price_str = f"${price:.0f}" if price is not None else "—"
        arrow = _arrow(change_pct)
        pct_str = _pct_str(change_pct)

        if news:
            summary = news[0].get("summary", "")[:60]
            if len(news[0].get("summary", "")) > 60:
                summary += "…"
            news_line = f"｜{summary}"
        else:
            news_line = ""

        lines.append(f"{code} {name} {price_str}{arrow}{pct_str}{news_line}")

    return "\n".join(lines)


# =============================================================================
# formatter for weekday_us_stock_news_scan
# =============================================================================

def format_us_report(json_str: str) -> str:
    """
    美股完整報告格式化（for weekday_us_stock_news_scan）。

    包含：
    - 市場趨勢 + 重大事件（有指數數值才列出指數）
    - 個股新聞（US 格式）
    - 口袋名單推薦

    輸入：weekday_us_stock_news_scan AI 輸出的 JSON
    輸出：可直接發送的 Telegram Markdown 字串
    """
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return f"> [格式化錯誤] 無法解析 JSON：{json_str[:100]}"

    fetch_date = data.get("fetch_date", datetime.now().strftime("%Y-%m-%d"))
    market = data.get("market", {})
    stocks = data.get("stocks", [])
    pocket_picks = data.get("pocket_picks", [])

    lines = [f"📅 美股重點報告（{fetch_date}）\n"]

    # 市場概況（>  包起來，標題行不包）
    lines.append("📈 美股市場")
    trend = market.get("trend", "")
    if trend:
        lines.append(f"> {trend} ")

    key_events = market.get("key_events", [])
    if key_events:
        for ev in key_events:
            lines.append(f"> · {ev} ")

    # 指數（只有有重大事件才列出）
    indices = market.get("indices", {})
    if indices:
        for name, info in indices.items():
            price = info.get("price")
            pct = info.get("change_pct")
            arrow = _us_arrow(pct)
            pct_str = _pct_str(pct, sign=True)
            price_str = f"{price:,.0f}" if price else "—"
            label = {"DJI": "道瓊", "SPX": "S&P 500", "IXIC": "Nasdaq", "SOX": "費半"}.get(name, name)
            lines.append(f"> {label}：{price_str} ({arrow}{pct_str}) ")

    # 台積電 ADR
    tsm = market.get("tsm_adr", {})
    if tsm:
        price = tsm.get("price")
        pct = tsm.get("change_pct")
        price_str = f"${price:.2f}" if price else "—"
        arrow = _us_arrow(pct)
        pct_str = _pct_str(pct, sign=True)
        lines.append(f"> 台積電 ADR：{price_str} ({arrow}{pct_str}) ")

    lines.append("")

    # 個股新聞
    if stocks:
        lines.append("📰 股票重點新聞（近3天）\n")
        for stock in stocks:
            lines.append(_format_single_us(stock, 3))
            lines.append("")

    # 口袋名單
    if pocket_picks:
        lines.append("💰 口袋名單推薦\n")
        for i, pick in enumerate(pocket_picks, 1):
            code = pick.get("code", "")
            name = pick.get("name", "")
            price = pick.get("price")
            change_pct = pick.get("change_pct")
            thesis = pick.get("thesis", "")
            news_item = pick.get("news", [])
            if isinstance(news_item, list) and news_item:
                news_summary = news_item[0].get("summary", "") if news_item[0] else ""
            elif isinstance(news_item, dict):
                news_summary = news_item.get("summary", "")
            else:
                news_summary = ""

            price_str = f"${price:.2f}" if price else "—"
            arrow = _us_arrow(change_pct)
            pct_str = _pct_str(change_pct, sign=True)

            # 第一行不包
            lines.append(f"{i}. [{code}] [{name}] — {price_str} ({arrow}{pct_str})")
            if thesis:
                lines.append(f"> {thesis} ")
            if news_summary:
                if len(news_summary) > 100:
                    news_summary = news_summary[:100] + "…"
                lines.append(f"> 📰 {news_summary} ")
            lines.append("")

    return "\n".join(lines).strip()


# =============================================================================
# formatter for weekday_stock_picker_recommend (LINE 格式)
# =============================================================================

def format_picker_line(json_str: str) -> str:
    """
    台股選股推薦格式化——LINE 版本（for weekday_stock_picker_recommend）。

    輸入：weekday_stock_picker_recommend AI 輸出的 JSON
    輸出：可直接發送到 LINE 群組的文字（無 Markdown，純文字）

    格式：
    📊 今日台股選股推薦｜YYYY-MM-DD 週X

    🔥 【短線進場】2 檔
    ─────────────────────
    1️⃣ {代碼} {名稱}（{產業}）
       收盤：{價格}  {漲跌%+/-%}
       評分：{短線分}/100
       📈 三大法人：{5d_total 淨買超張數張}
       🏛️ 主力/散戶：{main_retail}%（較上週 {+/-change}）
       💡 進場區間：{建議區間}
       📰 近3日：{新聞摘要一句話}
       🎯 短線策略：{strategy}

    🟢 【長線佈局】5 檔
    ...（同上格式）
    """
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        return "[格式化錯誤] 無法解析 JSON"

    fetch_date = data.get("fetch_date", datetime.now().strftime("%Y-%m-%d"))
    short_picks = data.get("short_picks", [])
    long_picks = data.get("long_picks", [])
    settlement = data.get("settlement_reminder", {})

    lines = []

    # 結算日提醒
    reminder_text = settlement.get("reminder_text", "")
    if reminder_text:
        lines.append(reminder_text)
        lines.append("")

    # 標題
    today = datetime.strptime(fetch_date, "%Y-%m-%d")
    weekday_map = {0: "一", 1: "二", 2: "三", 3: "四", 4: "四", 5: "五", 6: "六"}
    weekday = weekday_map.get(today.weekday(), "")
    lines.append(f"📊 今日台股選股推薦｜{fetch_date} 週{weekday}\n")

    # 短線
    if short_picks:
        lines.append("🔥 【短線進場】2 檔")
        lines.append("─" * 16)
        for i, pick in enumerate(short_picks, 1):
            code = pick.get("code", "")
            name = pick.get("name", "")
            industry = pick.get("industry", "")
            price = pick.get("price")
            change_pct = pick.get("change_pct")
            score = pick.get("score", 0)
            total = pick.get("法人5d_total", 0)
            mr = pick.get("main_retail", 0)
            mr_chg = pick.get("main_retail_change", 0)
            entry = pick.get("entry_range_short", {})
            news_item = pick.get("news", [{}])[0]
            strategy = pick.get("strategy", "")

            price_str = f"${price:.0f}" if price else "—"
            arrow = _arrow(change_pct)
            pct_str = _pct_str(change_pct)
            total_str = f"{total:+,}" if total else "—"
            mr_str = f"{mr:.1f}%"
            mr_chg_str = f"+{mr_chg:.1f}%" if mr_chg >= 0 else f"{mr_chg:.1f}%"
            entry_str = f"${entry.get('low', '—'):.0f}～${entry.get('high', '—'):.0f}" if entry else "—"
            news_summary = news_item.get("summary", "")[:60] if news_item.get("summary") else "無新聞"
            if len(news_item.get("summary", "")) > 60:
                news_summary += "…"

            lines.append(f"{i}️⃣ {code} {name}（{industry}）")
            lines.append(f"> 收盤：{price_str}  {arrow}{pct_str}")
            lines.append(f"> 評分：{score:.1f}/100")
            lines.append(f"> 📈 三大法人：{total_str} 張")
            lines.append(f"> 🏛️ 主力/散戶：{mr_str}（較上週 {mr_chg_str}）")
            lines.append(f"> 💡 進場區間：{entry_str}")
            lines.append(f"> 📰 近3日：{news_summary}")
            lines.append(f"> 🎯 策略：{strategy}")
            lines.append("")

    # 長線
    if long_picks:
        lines.append("🟢 【長線佈局】5 檔")
        lines.append("─" * 16)
        for i, pick in enumerate(long_picks, 1):
            code = pick.get("code", "")
            name = pick.get("name", "")
            industry = pick.get("industry", "")
            price = pick.get("price")
            change_pct = pick.get("change_pct")
            score = pick.get("score", 0)
            total = pick.get("法人5d_total", 0)
            mr = pick.get("main_retail", 0)
            mr_chg = pick.get("main_retail_change", 0)
            director_pct = pick.get("director_pct", 0)
            entry = pick.get("entry_range_long", {})
            news_item = pick.get("news", [{}])[0]
            strategy = pick.get("strategy", "")

            price_str = f"${price:.0f}" if price else "—"
            arrow = _arrow(change_pct)
            pct_str = _pct_str(change_pct)
            total_str = f"{total:+,}" if total else "—"
            mr_str = f"{mr:.1f}%"
            mr_chg_str = f"+{mr_chg:.1f}%" if mr_chg >= 0 else f"{mr_chg:.1f}%"
            director_str = f"{director_pct:.1f}%" if director_pct else "—"
            entry_str = f"${entry.get('low', '—'):.0f}～${entry.get('high', '—'):.0f}" if entry else "—"
            news_summary = news_item.get("summary", "")[:60] if news_item.get("summary") else "無新聞"
            if len(news_item.get("summary", "")) > 60:
                news_summary += "…"

            lines.append(f"{i}️⃣ {code} {name}（{industry}）")
            lines.append(f"> 收盤：{price_str}  {arrow}{pct_str}")
            lines.append(f"> 評分：{score:.1f}/100")
            lines.append(f"> 📈 三大法人：{total_str} 張")
            lines.append(f"> 🏛️ 主力/散戶：{mr_str}（董監事 {director_str}）")
            lines.append(f"> 💡 佈局區間：{entry_str} ")
            lines.append(f"> 📰 近3日：{news_summary}")
            lines.append(f"> 🎯 策略：{strategy}")
            lines.append("")

    lines.append("⚠️ 免責聲明：以上為程式化篩選結果，非投資建議，請自行評估風險。")

    result = "\n".join(lines).strip()

    # LINE 字元限制（4800字）
    if len(result) > 4800:
        result = result[:4797] + "…"

    return result


# =============================================================================
# CLI 測試
# =============================================================================

def main() -> None:
    """
    CLI 測試模式：
    python stock_news_formatter.py TW < json   # format_tw_news
    python stock_news_formatter.py US < json   # format_us_news
    python stock_news_formatter.py COMPACT < json  # format_tw_compact
    python stock_news_formatter.py US_REPORT < json  # format_us_report
    python stock_news_formatter.py PICKER < json  # format_picker_line
    """
    import sys
    if len(sys.argv) < 2:
        print("用法: python stock_news_formatter.py TW|US|COMPACT|US_REPORT|PICKER")
        sys.exit(1)

    mode = sys.argv[1].upper()
    json_input = sys.stdin.read()

    if mode == "TW":
        print(format_tw_news(json_input))
    elif mode == "US":
        print(format_us_news(json_input))
    elif mode == "COMPACT":
        print(format_tw_compact(json_input))
    elif mode == "US_REPORT":
        print(format_us_report(json_input))
    elif mode == "PICKER":
        print(format_picker_line(json_input))
    else:
        print(f"未知模式: {mode}")


if __name__ == "__main__":
    main()


# =============================================================================
# 技術面掃描結果格式化（供 daily_scan_compose.py 使用）
# =============================================================================

def format_scan_entry(r: dict, co: dict, news_summary: str = "") -> str:
    """
    格式化 daily_scan_analyze.py 輸出的 scan_results.json 單筆結果。

    格式（帥哥偏好，每指標一行）：
    [代碼] [名稱] 現價 ▲/▼%
    ↳ 新聞摘要
    ↳ 📊技術：訊號
    ↳ 📈綜合評分：分數 趨勢
    ↳ 法人N日
    ↳ 大戶N.NNx
    """
    lines = []
    code = r.get("code", "")
    name = r.get("name", "")
    price = r.get("current_price")
    change = r.get("change", 0)
    change_pct = r.get("change_pct", 0)

    arrow = "▲" if change >= 0 else "▼"
    pct_str = f"{abs(change_pct):.2f}%"
    price_str = f"{price:.2f}" if price is not None else "N/A"
    lines.append(f"{code} {name} {price_str} {arrow}{pct_str}")

    if "error" in r:
        lines.append("↳ 無資料")
        lines.append(f"↳ 📊技術：{r.get('indicator','')}（{r.get('params','')}）")
        return "\n".join(lines)

    # 新聞摘要
    if news_summary:
        lines.append(f"↳ {news_summary}")

    # composite / streak / ratio
    comp_val = co.get("composite", "")
    inst_streak = co.get("inst_streak", "")
    ratio = co.get("ratio", "")

    sig = r.get("signal", "")
    if sig:
        lines.append(f"↳ 📊技術：{sig}")

    comp_str = fmt_composite(comp_val)
    if comp_str and comp_str != "N/A":
        lines.append(f"↳ 📈綜合評分：{comp_str}")

    if inst_streak:
        lines.append(f"↳ 法人{inst_streak}日")
    if ratio:
        try:
            lines.append(f"↳ 大戶{float(ratio):.2f}x")
        except (ValueError, TypeError):
            pass

    return "\n".join(lines)
