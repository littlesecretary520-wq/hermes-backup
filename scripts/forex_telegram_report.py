#!/usr/bin/env python3
"""
forex_telegram_report.py — 外匯下午報 Telegram 發送（FinMind 資料版）。

手動測試用腳本：使用 FinMind API 取得即時匯率並發送到 Telegram。
從 ~/.env 讀取 TELEGRAM_BOT_TOKEN，chat_id 為 8098495225。

注意：此為手動測試腳本，實際排程應由 cron job deliver: telegram 自動送，
      請勿在正式流程中依賴 FinMind API 即時抓取。
"""

import urllib.parse
import urllib.request

def read_token():
    env_path = r"C:\Users\Claw\AppData\Local\hermes\.env"
    with open(env_path, 'rb') as f:
        raw = f.read()
    for line in raw.split(b'\n'):
        if b'TELEGRAM_BOT_TOKEN' in line:
            if b'=' in line:
                token = line.split(b'=', 1)[1].decode('utf-8', errors='replace')
                return token.strip().strip('"').strip()
    raise RuntimeError("TELEGRAM_BOT_TOKEN not found in .env")

token = read_token()
chat_id = "8098495225"

# Actual data from forex_save.py output
date = "2026/06/12"
usd = 31.611
eur = 36.514
jpy = 0.1972
nzd = 18.367

usd_ma5 = 31.6130
usd_ma20 = 31.5180
usd_trend = "→ 平穩"
usd_advice = "➡️ 持續觀望"

eur_ma5 = 36.6676
eur_ma20 = 36.7779
eur_trend = "↘ 下降"
eur_advice = "➡️ 觀望"

jpy_ma5 = 0.1977
jpy_ma20 = 0.1986
jpy_trend = "→ 平穩"
jpy_advice = "➡️ 觀望"

nzd_ma5 = 18.5045
nzd_ma20 = 18.5989
nzd_trend = "↘ 下降"
nzd_advice = "➡️ 觀望"

# Strength comparison
usd_str = "美元偏強" if usd > usd_ma20 else "美元偏弱"
eur_str = "歐元偏強" if eur > eur_ma20 else "歐元偏弱"
jpy_str = "日圓偏強" if jpy > jpy_ma20 else "日圓偏弱"
nzd_str = "紐元偏強" if nzd > nzd_ma20 else "紐元偏弱"

message = f"""🌍 主要外匯下午報｜{date}

💵 USD/TWD：{usd}
> MA5：{usd_ma5}
> MA20：{usd_ma20}
> MA5趨勢：{usd_trend}
> 建議：{usd_advice}
> 強弱：USD/TWD（{usd}）{'<' if usd < usd_ma20 else '>'} MA20（{usd_ma20}）→ {usd_str}

💶 EUR/TWD：{eur}
> MA5：{eur_ma5}
> MA20：{eur_ma20}
> MA5趨勢：{eur_trend}
> 建議：{eur_advice}
> 強弱：EUR/TWD（{eur}）{'<' if eur < eur_ma20 else '>'} MA20（{eur_ma20}）→ {eur_str}

💴 JPY/TWD：{jpy}
> MA5：{jpy_ma5}
> MA20：{jpy_ma20}
> MA5趨勢：{jpy_trend}
> 建議：{jpy_advice}
> 強弱：JPY/TWD（{jpy}）{'<' if jpy < jpy_ma20 else '>'} MA20（{jpy_ma20}）→ {jpy_str}

💵 NZD/TWD：{nzd}
> MA5：{nzd_ma5}
> MA20：{nzd_ma20}
> MA5趨勢：{nzd_trend}
> 建議：{nzd_advice}
> 強弱：NZD/TWD（{nzd}）{'<' if nzd < nzd_ma20 else '>'} MA20（{nzd_ma20}）→ {nzd_str}

⚠️ 僅供參考，不構成投資建議"""

url = f"https://api.telegram.org/bot{token}/sendMessage"
data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
req = urllib.request.Request(url, data=data, method="POST")
with urllib.request.urlopen(req) as resp:
    print(resp.read().decode())
