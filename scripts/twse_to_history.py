"""
twse_to_history.py

將 TWSE 每日收盤行情 CSV 轉換並寫入個股歷史股價 JSON 檔。

用途：
    - 每日 17:00 下載 TWSE 檔後，將新交易日資料寫入 history。
    - 自動處理所有股票（已存在 + 新掛牌）。
    - 只補當日缺少的日期，不重寫整份 history。
    - 適用於 cron no_agent 模式。

輸出：
    - 歷史股價 JSON 檔：~/Documents/StockInfos/backtest/history/{code}.json

用法：
    uv run python twse_to_history.py          # 增量更新
    uv run python twse_to_history.py --full    # 重新掃描並寫入所有股票（少用）

依賴：
    - TWSE CSV 來源：~/Documents/StockInfos/TWSE_MI_INDEX.*.csv
    - 標準 library：csv, os, json, re, sys
"""
import csv, os, json, re, sys
from config import STOCK_DIR, HISTORY_DIR

def parse_twse_file(filepath):
    """用 csv.reader 解析 TWSE_MI_INDEX.csv，回傳 {code: record}"""
    with open(filepath, encoding='utf-8-sig') as f:
        content = f.read()

    # 從內容解析民國年日期
    date_str = None
    for line in content.split('\n'):
        m = re.search(r'(\d+)年(\d+)月(\d+)日', line)
        if m:
            date_str = f"{int(m.group(1)) + 1911}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
            break
    if not date_str:
        return {}

    records = {}
    reader = csv.reader(content.split('\n'))
    for row in reader:
        if not row or len(row) < 9:
            continue
        code = row[0].strip()
        if not code or not code.isdigit() or len(code) != 4:
            continue
        try:
            records[code] = {
                "date": date_str,
                "open": float(row[5].replace(',', '')),
                "high": float(row[6].replace(',', '')),
                "low": float(row[7].replace(',', '')),
                "close": float(row[8].replace(',', '')),
                "volume": int(row[2].replace(',', '')) if row[2].replace(',', '').isdigit() else 0
            }
        except:
            pass
    return records


def main(full=False):
    # 找出 history 目錄中已有的股票
    existing = set(f.replace('.json', '') for f in os.listdir(HISTORY_DIR) if f.endswith('.json'))

    # 找出今日（最新）的 TWSE 檔
    twse_files = sorted([f for f in os.listdir(STOCK_DIR) if f.startswith('TWSE_MI_INDEX.') and f.endswith('.csv')])
    if not twse_files:
        print("⚠️ 找不到任何 TWSE_MI_INDEX 檔")
        return

    if full:
        # 全量模式：重新解析所有 TWSE 檔，建立所有股票
        print(f"全量模式：解析 {len(twse_files)} 個 TWSE 檔...")
        all_codes = set()
        for fname in twse_files:
            records = parse_twse_file(f"{STOCK_DIR}/{fname}")
            all_codes.update(records.keys())

        code_data = {code: {} for code in all_codes}
        for fname in twse_files:
            records = parse_twse_file(f"{STOCK_DIR}/{fname}")
            for code, rec in records.items():
                code_data[code][rec['date']] = rec

        for code in sorted(all_codes):
            path = f"{HISTORY_DIR}/{code}.json"
            if code in existing:
                with open(path, encoding='utf-8') as f:
                    data = json.load(f)
                existing_dates = set(r['date'] for r in data)
                for date_str, rec in code_data[code].items():
                    if date_str not in existing_dates:
                        data.append(rec)
                data.sort(key=lambda x: x['date'])
            else:
                data = sorted(code_data[code].values(), key=lambda x: x['date'])

            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)

            mark = "🆕" if code not in existing else "  "
            print(f"{mark} {code}: {len(data)}筆")

    else:
        # 增量模式：只解析最新的 TWSE 檔（當日下載的）
        latest = twse_files[-1]
        records = parse_twse_file(f"{STOCK_DIR}/{latest}")
        new_count = 0
        for code, rec in sorted(records.items()):
            path = f"{HISTORY_DIR}/{code}.json"
            if code in existing:
                with open(path, encoding='utf-8') as f:
                    data = json.load(f)
                existing_dates = set(r['date'] for r in data)
                if rec['date'] not in existing_dates:
                    data.append(rec)
                    data.sort(key=lambda x: x['date'])
                    with open(path, 'w', encoding='utf-8') as f:
                        json.dump(data, f, ensure_ascii=False)
                    new_count += 1
            else:
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump([rec], f, ensure_ascii=False)
                new_count += 1
        print(f"  ✅ 增量寫入完成：共 {len(records)} 檔，{new_count} 檔有新資料")


if __name__ == "__main__":
    full = '--full' in sys.argv
    main(full)
    print("完成！")