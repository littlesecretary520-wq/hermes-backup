"""
redownload_twse.py

下載 TWSE 每日收盤行情（MI_INDEX）CSV 檔，並轉換編碼為 UTF-8 with BOM。

用途：
    - 以 curl 下載 TWSE 個股日成交資訊（cp950 編碼）。
    - 將內容解讀後以 UTF-8 BOM 編碼寫出，方便 Excel 開啟。

輸出：
    - CSV 檔寫入 C:/Users/Claw/Documents/StockInfos/TWSE_MI_INDEX.YYYYMMDD.csv
"""

# Download raw bytes (cp950 = Windows ANSI for Traditional Chinese)
r = subprocess.run(
    ["curl", "-s", url,
     "-H", "User-Agent: Mozilla/5.0",
     "-o", tmp],
    capture_output=True
)
print("Download exit:", r.returncode)

# Read cp950 bytes, decode, re-encode as UTF-8 with BOM
with open(tmp, 'rb') as f:
    raw = f.read()

# Decode cp950 (Windows ANSI variant of Big5)
try:
    text = raw.decode('cp950')
    # Write as UTF-8 with BOM (Excel-friendly)
    with open(out, 'w', encoding='utf-8-sig', newline='') as f:
        f.write(text)
    print(f"✅ Written {out} ({len(text):,} chars)")
    # Preview
    lines = text.split('\r\n')
    for l in lines[:6]:
        print(l)
except Exception as e:
    print("FAIL:", e)
    sys.exit(1)