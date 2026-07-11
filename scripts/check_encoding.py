"""
check_encoding.py

檢查 TWSE CSV 檔案的編碼格式（cp950 / big5 / ms950），確保中文內容正確解讀。

用途：
    - 下載 TWSE 個股日成交資訊後，用來驗證編碼是否正確。
    - 嘗試以 cp950、big5、ms950 三種常見中文編碼解讀原始 bytes。

用法：
    python check_encoding.py
"""

# Download using curl (outputs raw bytes, not transcoded)
result = subprocess.run(
    ["curl", "-s", url,
     "-H", "User-Agent: Mozilla/5.0",
     "-o", output],
    capture_output=True
)

print("curl exit:", result.returncode)

# Check what we got
with open(output, 'rb') as f:
    raw = f.read(300)
print("hex:", raw[:80].hex())

# Try reading as cp950 / big5 / ms950
for enc in ['cp950', 'big5', 'ms950']:
    try:
        text = raw.decode(enc)
        print(f"{enc} OK:", text[:120].replace('\r\n',' | '))
        break
    except Exception as e:
        print(f"{enc} FAIL:", e)