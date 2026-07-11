#!/usr/bin/env python3
"""發送排程關聯圖 SVG 到電子郵件與 Telegram。"""
import smtplib, ssl, urllib.request, urllib.parse
from pathlib import Path
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
import argparse

# ── 設定 ─────────────────────────────────────────────────────────────────────
SVG_PATH  = Path(__file__).parent / "_cron_deps_map.svg"
SMTP_FROM = "littlesecretary520@gmail.com"
SMTP_PASS = "taww qzuk yoov guvp"   # Gmail App Password
SMTP_TO   = ["lsk.0317@yuanta.com", "lskseason@gmail.com"]

TG_TOKEN  = "8541133286:AAEqU2kW6gB-1RiV5e6Z4m1LxQdBjT5qT2k"
TG_CHAT   = "8098495225"

# ── Email ─────────────────────────────────────────────────────────────────────
def send_email(subject: str, html_body: str, svg_data: bytes):
    msg = MIMEMultipart('mixed')
    msg['Subject'] = subject
    msg['From'] = SMTP_FROM
    msg['To']   = ", ".join(SMTP_TO)

    # Plain text fallback
    plain = f"""帥哥，

請參考附件中的排程關聯圖 SVG。

圖中包含：
- 20 個 Cron Jobs（含時程、狀態、啟用/停用）
- 晨報管線（08:00）16 步 vs 17:00 管線 12 步
- 31 支 Scripts 及其產出
- 20+ 個 Data Store 及其消費者
- 38 條箭頭標示生產者→消費者流向

⚠️ 僅供參考，不構成投資建議。

Hermes Agent | 小秘書
"""
    msg.attach(MIMEText(plain, 'plain', 'utf-8'))
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))

    # SVG as attachment
    img = MIMEImage(svg_data, _subtype='svg+xml')
    img.add_header('Content-Disposition', 'attachment', filename='_cron_deps_map.svg')
    msg.attach(img)

    ctx = ssl.create_default_context()
    with smtplib.SMTP('smtp.gmail.com', 587) as server:
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
        server.login(SMTP_FROM, SMTP_PASS)
        server.sendmail(SMTP_FROM, SMTP_TO, msg.as_string())
    print("✅ Email 寄送成功")

# ── Telegram ─────────────────────────────────────────────────────────────────
def send_telegram():
    svg_data = SVG_PATH.read_bytes()
    # Send as photo (Telegram accepts SVG as photo)
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendPhoto"
    boundary = "Boundary=="
    import io
    # Build multipart form data manually
    fields = {
        'chat_id': TG_CHAT,
        'caption': "📊 台股排程系統全景地圖\nCron Jobs × Scripts × Data Files\nHermes Agent 小秘書",
    }
    body_parts = []
    for name, value in fields.items():
        body_parts.append(
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
        )
    body_parts.append(
        f'--{boundary}\r\n'
        f'Content-Disposition: form-data; name="photo"; filename="_cron_deps_map.svg"\r\n'
        f'Content-Type: image/svg+xml\r\n\r\n'.encode()
        + svg_data + b'\r\n'
    )
    body_parts.append(f'--{boundary}--\r\n'.encode())
    body = b'\r\n'.join(body_parts)

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            'Content-Type': f'multipart/form-data; boundary={boundary}',
        },
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = resp.read()
        print(f"✅ Telegram 發送成功: {result.decode()[:100]}")

# ── Main ──────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--email', action='store_true')
    parser.add_argument('--telegram', action='store_true')
    parser.add_argument('--all', action='store_true')
    args = parser.parse_args()

    if not (args.email or args.telegram or args.all):
        args.all = True

    svg_data = SVG_PATH.read_bytes()
    subject  = "📊 台股排程系統全景地圖｜Hermes Cron Map"

    html_body = f"""
    <html><body>
    <h2>📊 台股排程系統全景地圖</h2>
    <p>帥哥，附件是完整的排程關聯圖，涵蓋：</p>
    <ul>
    <li><b>20 個 Cron Jobs</b> — 日排程、成長機制、系統備份、Agent/Skills，分色呈現</li>
    <li><b>晨報管線（08:00）</b> — 16 步流水線，含大戶分析、選股、產業資金流向</li>
    <li><b>17:00 管線</b> — 12 步，含回測、產業輪動、體制感知</li>
    <li><b>31 支 Scripts</b> — 生產者 → 消費者的完整流向</li>
    <li><b>20+ 個 Data Store</b> — 市場數據、名單、產業指標、報告</li>
    <li><b>38 條箭頭</b> — 紫色：Job→Script，青綠色：Script→Data</li>
    </ul>
    <p>SVG 格式可直接用瀏覽器開啟，縮放查看細節 🔍</p>
    <p style="color:#94a3b8">⚠️ 僅供參考，不構成投資建議｜Hermes Agent 小秘書</p>
    </body></html>
    """

    if args.all or args.email:
        send_email(subject, html_body, svg_data)
    if args.all or args.telegram:
        send_telegram()
