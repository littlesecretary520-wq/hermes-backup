import sqlite3, datetime

db = r'C:\Users\Claw\AppData\Local\hermes\kanban.db'
conn = sqlite3.connect(db)
cur = conn.cursor()
now = int(datetime.datetime.now().timestamp())

description = """## 任務
請對 1314 中石化（石化業）跑完整回測，補完 StockList.csv 後五欄：

| 欄位 | 說明 |
|------|------|
| 首選指標 | MA_CROSS / RSI / MACD / KD / BB |
| 指數參數 | 進場/出場參數 |
| 總報酬% | 歷史總報酬 |
| 勝率% | 歷史勝率 |
| 交易次數 | 總交易次數 |

股票代號：1314
股票名稱：中石化
產業別：石化業

請將結果直接更新至：
`C:/Users/Claw/Documents/StockInfos/StockList.csv`

備註：目前 StockList.csv 第 1314 列只有前四欄（代號/名稱/產業/首選指標），後五欄空白待補。"""

cur.execute('''INSERT INTO tasks (title, body, assignee, status, priority, created_at)
VALUES (?, ?, ?, ?, ?, ?)''',
    ('1314 中石化回測', description, 'default', 'backlog', 80, now))
conn.commit()
print('Task created, ID:', cur.lastrowid)
conn.close()
