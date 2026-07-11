"""手動寄送產業獲利分析報告電子郵件。

讀取 HTML 報告檔案，以 SMTP/TLS 寄送至指定信箱（yuanta.com）。
同時附上純文字摘要與 HTML 全文。
"""

import smtplib, ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# 讀取報告內容
with open(r'C:\Users\Claw\Documents\產業獨立獲利分析_20260607.html', encoding='utf-8') as f:
    html_content = f.read()

# 建立郵件
msg = MIMEMultipart('alternative')
msg['Subject'] = '📊 上市上櫃公司產業獨立獲利能力分析（2026-06-07）'
msg['From'] = 'littlesecretary520@gmail.com'
msg['To'] = 'lsk.0317@yuanta.com'

# 純文字版本
plain = (
    "帥哥，\n\n"
    "請參考附件中的「上市上櫃公司產業獨立獲利能力分析」報告。\n\n"
    "重點摘要：\n"
    "- AI伺服器：緯穎(6669) 買進訊號，EPS 298.4，P/E 17.7\n"
    "- 半導體：台積電(2330) 核心資產，祥碩(5269) 買進訊號\n"
    "- 雲端零組件：川湖(2059)、嘉澤(3533)、富世達(6805) 均為買進訊號\n"
    "- 光學/汽車：大立光(3008)、和泰車(2207) 持有評等\n"
    "- 綠能：上緯(3708) 價值修復，P/E 2.9 嚴重低估\n\n"
    "完整報告（HTML格式）已儲存於：\n"
    "C:\\Users\\Claw\\Documents\\產業獨立獲利分析_20260607.html\n\n"
    "⚠️ 本報告僅供參考，不構成投資建議。\n\n"
    "Hermes Agent | 2026-06-07"
)
msg.attach(MIMEText(plain, 'plain', 'utf-8'))
msg.attach(MIMEText(html_content, 'html', 'utf-8'))

# 寄送
ctx = ssl.create_default_context()
with smtplib.SMTP('smtp.gmail.com', 587) as server:
    server.ehlo()
    server.starttls(context=ctx)
    server.ehlo()
    server.login('littlesecretary520@gmail.com', 'taww qzuk yoov guvp')
    server.sendmail('littlesecretary520@gmail.com', ['lsk.0317@yuanta.com'], msg.as_string())
    print('Email sent successfully!')