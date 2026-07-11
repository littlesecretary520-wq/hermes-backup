#!/usr/bin/env python3
"""
surge_send_report.py — 讀取 surge_pick_latest.json 並發送 Telegram 報告
由 cron job 呼叫
"""
import json, os, subprocess, urllib.request, urllib.parse

OUT = r"C:\Users\Claw\Documents\StockInfos\surge_pick_latest.json"
TOKEN_FILE = r"C:\Users\Claw\AppData\Local\hermes\.env"
CHAT_ID = "8098495225"

def get_token():
    with open(TOKEN_FILE) as f:
        for line in f:
            if "TELEGRAM_BOT_TOKEN" in line and "=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip()
    return None

def load_results():
    with open(OUT, encoding="utf-8") as f:
        return json.load(f)

def escape_markdown(text):
    """簡單的 Markdown escape"""
    for ch in ["_", "*", "[", "]", "(", ")", "~", "`", ">"]:
        text = text.replace(ch, "\\" + ch)
    return text

def format_report(data):
    lines = []
    lines.append(f"📊 *起漲點偵測報告*")
    lines.append(f"掃描時間：{data.get('scan_time','N/A')}")
    lines.append(f"掃描檔數：{data.get('total_stocks',0)} 檔　成功：{data.get('scanned',0)} 檔")
    lines.append("")

    results = data.get("results", [])
    # Top關注
    top = [r for r in results if r["total_score"] >= 40]
    if top:
        lines.append("━━━ *重點關注* ━━━")
        for r in top[:5]:
            s = r["signals"]
            lines.append("")
            lines.append(f"*{r['code']} {r['name']}*　{r['grade']}")
            lines.append(f"總分：{r['total_score']}/100　價：{r['price']:.2f}　MA20：{r['ma20']:.2f if r['ma20'] else 'N/A'}")
            lines.append(f"量比：{r['vol_ratio']}x　週漲：{r['week_chg']:+.1f}%")
            for key, label in [
                ("vol_explosion",   "①量能"),
                ("price_breakout",  "②突破"),
                ("inst_buying",     "③法人"),
                ("compression",      "④形態"),
                ("news_catalyst",   "⑤新聞"),
                ("rsi_reversal",    "⑥RSI"),
                ("macd_positive",   "⑦MACD"),
            ]:
                sig = s[key]
                mark = "✅" if sig["score"] >= 8 else "⚠️" if sig["score"] > 0 else "  "
                lines.append(f"{mark} {label}: {sig['detail']}")
            if r.get("news"):
                lines.append(f"📰 {r['news'][:100]}")
    else:
        lines.append("━━━ *重點關注* ━━━")
        lines.append("目前無股票滿足關注門檻（40分）")

    lines.append("")
    lines.append("━━━ *完整排名 Top 10* ━━━")
    for r in results[:10]:
        lines.append(f"  {r['code']} {r['name']:<8} {r['total_score']:>3}分　{r['grade']}　"
                     f"價:{r['price']:.2f}　量:{r['vol_ratio']}x　週:{r['week_chg']:+.1f}%")

    lines.append("")
    lines.append("━━━ *操作紀律* ━━━")
    lines.append("A 級(70+)：積極進場，MA20 設停損")
    lines.append("B 級(50-69)：分批試單，確認法人連續買超再加重")
    lines.append("C 級(30-49)：觀望，逢回測 MA20 再評估")
    lines.append("D 級(<30)：不考慮，等待下一波整理結束")

    return "\n".join(lines)

def send_telegram(text):
    token = get_token()
    if not token:
        print("ERROR: TELEGRAM_BOT_TOKEN not found")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": "true"
    }

    data = urllib.parse.urlencode(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode())
        if result.get("ok"):
            print(f"Sent successfully. Message ID: {result.get('result', {}).get('message_id')}")
            return True
        else:
            print(f"Failed: {result}")
            return False
    except Exception as e:
        print(f"ERROR: {e}")
        return False

if __name__ == "__main__":
    if not os.path.exists(OUT):
        print(f"Result file not found: {OUT}")
        exit(1)

    data = load_results()
    report = format_report(data)
    print(report)
    print("\n" + "="*50)
    send_telegram(report)
