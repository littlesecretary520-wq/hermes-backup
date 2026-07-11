"""
台股晨報 Telegram 格式化器（LLM 版）。

使用場景：
  - 每週一至五 08:00 晨報管線（run_0800_pipeline.py）Phase 3 Step 13 執行
  - 由 compose_final_report.py 產出原始 Markdown 報告後，接續 LLM 重新排版
  - 純 Python（無 cron），不走 Agent，僅在管線內被呼叫

輸入/輸出路徑（使用 config 常數，不硬編碼）：
  輸入：
    daily_report.txt → REPORTS_DIR（由 compose_final_report.py 產出）
  輸出：
    telegram_formatted_report.txt → TELEGRAM_FORMATTED_REPORT（由 send_morning_report.py 消費）

限制/注意事項：
  - API token 從 config.py 的 MINIMAX_API_KEY 讀取，若無則降級寫入原始內容
  - 絕對不改變任何數字、股票代碼、名稱、數據內容
  - 只調整版面：段落間距、Markdown 語法適用於 Telegram
  - LLM 格式化失敗時降級寫入原始內容（不中斷管線）
  - 輸出為純文字，Telegram 會自動解析 Markdown（*bold*、_italic_、`code`、```code blocks```）
  - 長報告自動分段處理（每段 2500 字），最後合併
"""

import sys
import json
import urllib.request
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import REPORTS_DIR, TELEGRAM_FORMATTED_REPORT, MINIMAX_API_KEY

INPUT_FILE  = REPORTS_DIR / "daily_report.txt"
OUTPUT_FILE = TELEGRAM_FORMATTED_REPORT

API_BASE = "https://api.minimaxi.chat/v1"
MODEL    = "MiniMax-Text-01"
CHUNK_SIZE = 2500  # 每段字數（中文約 2500 字可控制在 max_tokens 內）


def llm_reformat_chunk(chunk: str) -> str:
    """叫 LLM 重新排版一個段落（不改內容，只改版面）。"""
    if not MINIMAX_API_KEY:
        return chunk

    system_prompt = r"""你是一個 Telegram 格式化助理。你的任務是：
1. 讀取用戶提供的台股晨報內容段落
2. **完全不改變任何內容**（數字、股票代碼、名稱、數據全部原樣保留）
3. 只重新安排版面讓它更適合 Telegram 呈現

⚠️ 輸出格式說明：
- 本報告經由 sendRichMessage（Bot API 10.1）發送，底層使用 InputRichMessage 的 markdown 欄位
- 支援完整 GFM（GitHub Flavored Markdown）語法

=============================================
【表格組成鐵律】請嚴格遵守，否則表格會壞掉
=============================================

❌ 錯誤示範（千萬不要這樣寫）：
| 股票 | 名稱 | 收盤 |  ← 漏掉分隔線
| 2342 | 茂矽 | 51.00 |
| 3035 | 智原 | 206.50 |

✅ 正確格式（三個元素缺一不可）：

第一行（標題列）：
| 欄位A | 欄位B | 欄位C |

第二行（對齊列，絕對不能省）：
| :--- | :---: | ---: |

第三行起（資料列）：
| 資料A | 資料B | 資料C |

範例（完整正確）：
| 股票 | 名稱 | 收盤 | P/E |
| :--- | :---: | ---: | ---: |
| 2342 | 茂矽 | 51.00 | -463.6 |
| 3035 | 智原 | 206.50 | 516.2 |

【鐵律摘要】
1. 每個表格一定有三部分：標題行 → 對齊行（`:---`、`:---:`、`---:`）→ 資料行
2. 對齊行絕對不能省略，否則 Telegram 無法識別這是表格
3. 資料內不需要任何反斜線轉義，直接寫 `|` 即可
4. 同一格內不要混用 `**` 粗體和普通文字，分開寫
5. 表格頭尾不要加額外空白行（輸出時 strip 過）

=============================================
允許使用的 GFM 語法：
=============================================

| 樣式 | 語法 | 說明 |
| :--- | :--- | :--- |
| 二級標題 | ## 文字 | 支援，會渲染成大標題 |
| 三級標題 | ### 文字 | 支援，會渲染成中等標題 |
| 粗體 | *文字* | |
| 斜體 | _文字_ | |
| 刪除線 | ~文字~ | |
| 劇透隱藏 | \|\|文字\|\| | |
| 單行程式碼 | `code` | 反引號包住 |
| 多行程式碼 | ```語言\ncode``` | 可指定語言高亮 |
| 引言區塊 | > 文字 | 段落縮排 |
| 超連結 | [文字](網址) | |
| 表格 | | 欄位 | 欄位 |\n          | :--- | :--- |\n          | 資料 | 資料 | | 完整 GFM 表格（含對齊行） |

❌ 禁止使用的語法：
- 絕對不要用 ** 包裹文字（Telegram MarkdownV2 不支援，會顯示星號）
- 絕對不要用 HTML 標籤（如 <b>、<i> 等）

排版原則：
- 原始 ## / ### 標題 → 維持原樣
- 段落之間用空行隔開
- 數值表格務必包含對齊行（`| :--- | :---: |`），否則 Telegram 無法正確渲染
- 引言區塊用 > 文字，但**只針對真正的引用內容**，不要把普通段落包成引言
- 絕對不要把「訊號說明」之類的普通段落用 > 包起來

請直接輸出排版後的純文字內容，不要加任何前置說明。

【嚴禁事項】
- 絕對不要在輸出開頭加 ```markdown 或在結尾加 ```
- 輸出必須是純 Markdown 文字，不是程式碼區塊"""

    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"請重新排版以下段落：\n\n{chunk}"},
        ],
        "temperature": 0.1,
        "max_tokens": 4000,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{API_BASE}/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {MINIMAX_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            content = result["choices"][0]["message"]["content"].strip()
            finish = result["choices"][0].get("finish_reason", "")
            if finish == "length":
                print(f"  ⚠️  段落超長可能被截斷（max_tokens 4k）")
            return content
    except urllib.error.HTTPError as e:
        print(f"⚠️  LLM API HTTP 錯誤 {e.code}：{e.reason}")
        return chunk
    except Exception as e:
        print(f"⚠️  LLM 格式化失敗：{e}")
        return chunk


def smart_chunk(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """智慧分段：以 section 邊界（## 標題）為優先分段點，避免切在段落中間。"""
    sections = text.split("## ")
    chunks = []
    current = ""

    for i, section in enumerate(sections):
        if i == 0:  # 第一段（沒有 ## 前綴）
            part = section
        else:
            part = "## " + section

        if len(current) + len(part) <= size:
            current += part
        else:
            if current:
                chunks.append(current)
            # 如果單一 section 就超過 size，強切
            current = part if len(part) <= size else part[:size]

    if current:
        chunks.append(current)
    return chunks


def main():
    if not INPUT_FILE.exists():
        print(f"⚠️  原始報告不存在：{INPUT_FILE}，略過格式化")
        return

    raw = INPUT_FILE.read_text(encoding="utf-8").strip()
    if not raw:
        print("⚠️  原始報告內容空白，略過格式化")
        return

    if not MINIMAX_API_KEY:
        print("⚠️  無 MINIMAX_API_KEY，直接寫入原始內容")
        OUTPUT_FILE.write_text(raw, encoding="utf-8")
        return

    print(f"📝 開始 LLM 格式化（原始 {len(raw)} 字）...")

    # 智慧分段
    chunks = smart_chunk(raw)
    print(f"   拆分為 {len(chunks)} 個段落處理")

    formatted_parts = []
    for i, chunk in enumerate(chunks, 1):
        print(f"   處理段落 {i}/{len(chunks)}（{len(chunk)} 字）...", end=" ", flush=True)
        part = llm_reformat_chunk(chunk)
        formatted_parts.append(part)
        print("✅")

    formatted = "\n\n".join(formatted_parts)
    OUTPUT_FILE.write_text(formatted, encoding="utf-8")
    print(f"✅ 格式化完成（輸出 {len(formatted)} 字）→ {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
