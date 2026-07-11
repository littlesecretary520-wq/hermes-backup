"""測試 Telegram HTML parse mode 的 blockquote 與換行行為。

用途：手動執行以驗證 HTML 格式訊息（含 blockquote 標籤）
在 Telegram 中的呈現效果，確認版面是否符合預期。
"""
import asyncio
import os
import telegram

HTML_TEST = """🌍 主要外匯下午報｜2026/06/22

💵 <b>USD/TWD：31.646</b>
<blockquote>MA5：31.643
MA20：31.5774
MA5趨勢：→ 平穩
建議：➡️ 持續觀望
強弱：USD/TWD（31.646）> MA20（31.5774）→ 美元偏強</blockquote>

💶 <b>EUR/TWD：36.292</b>
<blockquote>MA5：36.4062
MA20：36.5469
MA5趨勢：↘ 下降
建議：➡️ 觀望
強弱：EUR/TWD（36.292）< MA20（36.5469）→ 歐元偏弱</blockquote>

⚠️ 僅供參考，不構成投資建議"""


async def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("TELEGRAM_BOT_TOKEN not set")
        return
    bot = telegram.Bot(token)
    chat_id = 8098495225

    print("=== 測試：HTML parse mode + blockquote ===")
    try:
        await bot.send_message(
            chat_id=chat_id,
            text=HTML_TEST,
            parse_mode=telegram.constants.ParseMode.HTML,
        )
        print("OK")
    except Exception as e:
        print(f"FAIL: {e}")


asyncio.run(main())
