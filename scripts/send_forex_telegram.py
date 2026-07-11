#!/usr/bin/env python3
"""
send_forex_telegram.py — 外匯早報 Telegram 發送（硬編碼資料版）。

手動測試用腳本：將指定日期的外匯早報資料以 blockquote 格式發送到 Telegram。
從 ~/.env 讀取 TELEGRAM_BOT_TOKEN，chat_id 為 8098495225。

注意：此為手動測試腳本，實際排程應由 cron job deliver: telegram 自動送，
      請勿在正式流程中 hardcode 匯率資料。
"""

import urllib.parse
import urllib.request

token = "8541133286:***"
chat_id = "8098495225"

message = """🌍 主要外匯下午報｜2026/06/11

🏦 台灣銀行（USD/TWD）
💵 USD/TWD：31.645
💶 EUR/TWD：36.516
💴 JPY/TWD：0.1972
💵 NZD/TWD：18.363

📊 均線狀態（5日/20日）
MA5：31.6084
MA20：31.5239
MA5趨勢：→ 平穩

💵 USD：➡️ 持續觀望
💶 EUR：➡️ 觀望
💴 JPY：➡️ 觀望
💵 NZD：➡️ 觀望

📝 美元強弱判斷：USD/TWD（31.645）> MA20（31.5239），美元偏強

⚠️ 僅供參考，不構成投資建議"""

url = f"https://api.telegram.org/bot{token}/sendMessage"
data = urllib.parse.urlencode({"chat_id": chat_id, "text": message}).encode()
req = urllib.request.Request(url, data=data, method="POST")
with urllib.request.urlopen(req) as resp:
    print(resp.read().decode())
