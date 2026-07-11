import urllib.request, json

env_path = 'C:/Users/Claw/AppData/Local/hermes/.env'
token = None
with open(env_path, 'r') as f:
    for line in f:
        if line.startswith('TELEGRAM_BOT_TOKEN='):
            token = line.strip().split('=', 1)[1]
            break

CHAT_ID = '8098495225'

report = """📊 *台股 17:00 收盤報告*｜2026/07/06 週一

━━━━━━━━━━━━━━━━━━━━

🔷 *① 低價潛力股｜MA5 量增選股*
今日無符合條件股票

━━━━━━━━━━━━━━━━━━━━

🔷 *② 均線多頭排列｜MA5 > MA20 > MA60 且 MA5 向上（持續 10 日以上）*

🚀 *2481 強茂*  +9.90%
收盤 227.5｜MA5 205.0／MA20 171.1／MA60 137.5
價量齊揚，動能最強

🚀 *2305 全友*  +9.92%
收盤 42.65｜MA5 39.11／MA20 32.80／MA60 23.26
低價股同樣亮眼

🔴 *3035 智原*  -5.17%
收盤 211.0｜MA5 216.1／MA20 206.6／MA60 192.5
均線多頭但今日回調

━━━━━━━━━━━━━━━━━━━━

📋 完整均線多頭列表：

`2330 台積電`  2460 (+0.61%)  MA5:2457 MA20:2388 MA60:2273
`2481 強茂`    227.5 (+9.90%) MA5:205 MA20:171 MA60:137
`3035 智原`    211 (-5.17%)   MA5:216 MA20:206 MA60:192
`9958 世紀鋼`  120.5 (+0.42%) MA5:118 MA20:115 MA60:108
`6023 元大期`  99.7 (-0.30%)  MA5:100 MA20:99.8 MA60:99.1
`3481 群創`    69.2 (+4.85%)  MA5:67.8 MA20:60.4 MA60:43.8
`2342 茂矽`    59.2 (+1.54%)  MA5:57 MA20:50.4 MA60:42
`2302 麗正`    52.2 (+0.38%)  MA5:51.6 MA20:44 MA60:31
`2305 全友`    42.65 (+9.92%) MA5:39.1 MA20:32.8 MA60:23.3
`1734 杏輝`    33.8 (+0.60%)  MA5:33.2 MA20:32.1 MA60:31.5

━━━━━━━━━━━━━━━━━━━━

🔷 *③ 複合指標｜Phase3 Composite*
無今日資料

🔷 *④ 財報分析｜StockList*
全數 30 檔追蹤股票暫無最新財報數據（P/E N/A）

━━━━━━━━━━━━━━━━━━━━

📅 報告時間：2026/07/06 17:03"""

url = f'https://api.telegram.org/bot{token}/sendMessage'
payload = {
    'chat_id': CHAT_ID,
    'text': report,
    'parse_mode': 'Markdown'
}
data = json.dumps(payload).encode('utf-8')
req = urllib.request.Request(url, data=data, headers={'Content-Type':'application/json'}, method='POST')
with urllib.request.urlopen(req, timeout=30) as resp:
    result = json.loads(resp.read().decode())
    print('OK' if result.get('ok') else f'FAIL: {result}')
