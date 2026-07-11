#!/usr/bin/env python3
"""
forex_telegram_send.py — 外匯下午報 Telegram 發送（硬編碼資料版）。

手動測試用腳本：將指定日期的外匯資料以 blockquote 格式發送到 Telegram。
從 ~/.env 讀取 TELEGRAM_BOT_TOKEN，chat_id 為 8098495225。

注意：此為手動測試腳本，實際排程應由 cron job deliver: telegram 自動送，
      請勿在正式流程中 hardcode 匯率資料。
"""

import urllib.parse
import urllib.request

token = "8541133286:***"
chat_id = "8098495225"

date = "2026/06/12"

usd = 31.611
usd_ma5 = 31.6130
usd_ma20 = 31.5180
usd_trend = "→ 平穩"
usd_advice = "➡️ 持續觀望"

eur = 36.514
eur_ma5 = 36.6676
eur_ma20 = 36.7779
eur_trend = "↘ 下降"
eur_advice = "➡️ 觀望"

jpy = 0.1972
jpy_ma5 = 0.1977
jpy_ma20 = 0.1986
jpy_trend = "→ 平穩"
jpy_advice = "➡️ 觀望"

nzd = 18.367
nzd_ma5 = 18.5045
nzd_ma20 = 18.5989
nzd_trend = "↘ 下降"
nzd_advice = "➡️ 觀望"

usd_strong = "美元偏強" if usd > usd_ma20 else "美元偏弱"
eur_strong = "歐元偏強" if eur > eur_ma20 else "歐元偏弱"
jpy_strong = "日圓偏強" if jpy > jpy_ma20 else "日圓偏弱"
nzd_strong = "紐元偏強" if nzd > nzd_ma20 else "紐元偏弱"

usd_cmp = ">" if usd > usd_ma20 else "<"
eur_cmp = ">" if eur > eur_ma20 else "<"
jpy_cmp = ">" if jpy > jpy_ma20 else "<"
nzd_cmp = ">" if nzd > nzd_ma20 else "<"

message = f"""🌍 主要外匯下午報｜{date}

💵 USD/TWD：{usd}
> MA5：{usd_ma5}
> MA20：{usd_ma20}
> MA5趨勢：{usd_trend}
> 建議：{usd_advice}
> 強弱：USD/TWD（{usd}）{usd_cmp} MA20（{usd_ma20}）→ {usd_strong}

💶 EUR/TWD：{eur}
> MA5：{eur_ma5}
> MA20：{eur_ma20}
> MA5趨勢：{eur_trend}
> 建議：{eur_advice}
> 強弱：EUR/TWD（{eur}）{eur_cmp} MA20（{eur_ma20}）→ {eur_strong}

💴 JPY/TWD：{jpy}
> MA5：{jpy_ma5}
> MA20：{jpy_ma20}
> MA5趨勢：{jpy_trend}
> 建議：{jpy_advice}
> 強弱：JPY/TWD（{jpy}）{jpy_cmp} MA20（{jpy_ma20}）→ {jpy_strong}

💵 NZD/TWD：{nzd}
> MA5：{nzd_ma5}
> MA20：{nzd_ma20}
> MA5趨勢：{nzd_trend}
> 建議：{nzd_advice}
> 強弱：NZD/TWD（{nzd}）{nzd_cmp} MA20（{nzd_ma20}）→ {nzd_strong}

⚠️ 僅供參考，不構成投資建議"""

url = f"https://api.telegram.org/bot{token}/sendMessage"
data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
req = urllib.request.Request(url, data=data, method="POST")
with urllib.request.urlopen(req) as resp:
    print(resp.read().decode())
