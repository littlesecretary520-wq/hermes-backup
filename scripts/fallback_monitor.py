"""
Rate-limit fallback 監控腳本（in-memory cooldown + 自動化修復）
+ LINE 訊息回收（5分鐘後自動撤銷已發送的 LINE 訊息）

使用場景：
  1. Hermes 觸發 fallback（MiniMax → kimi）→ 發送 Telegram 通知
  2. Primary 恢復 → 發送恢復通知
  3. ERROR 等級事件 → 分類通知，並視類型嘗試自動化修復
  4. LINE 訊息發送成功 → 寫入 pending_recalls.json，5分鐘後自動回收

限制/注意事項：
- 只監控 agent.log，不監控 gateway.log
- 使用 poll 模式，每 10 秒檢查一次
- 同一 ERROR 只通知一次（in-memory 去重，程序重啟則冷啟動）
- Context overflow 錯誤會自動啟動對話壓縮（auto_compact）
- LINE recall 由 threading.Timer 延時觸發，程序重啟後未觸發的計時器會失效（可接受）

相關檔案：
- 輸入：~/.hermes/logs/agent.log
- 輸出：Telegram 通知（帥哥的 Telegram ID：8098495225）
- LINE 回收：pending_recalls.json + LINE_CHANNEL_ACCESS_TOKEN（從 default profile .env 讀取）
- 環境變數：TELEGRAM_BOT_TOKEN（從 default profile 的 .env 讀取）
"""

import json
import logging
import os
import re
import signal
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Optional

# ── 路徑 ────────────────────────────────────────────────────
HERMES_ROOT = Path.home() / "AppData" / "Local" / "hermes"
AGENT_LOG   = HERMES_ROOT / "logs" / "agent.log"
ENV_FILE    = HERMES_ROOT / ".env"
CONFIG_FILE = HERMES_ROOT / "config.yaml"

# ── 通知目標 ─────────────────────────────────────────────────
TELEGRAM_CHAT_ID = "8098495225"

# ── Polling ─────────────────────────────────────────────────
POLL_INTERVAL = 10        # 秒
BOOT_SETTLE   = 3         # 啟動後等 log 穩定（秒）

# ── LINE 回收 ─────────────────────────────────────────────────
LINE_RECALL_DELAY  = 300   # 秒（5分鐘）
PENDING_RECALLS_FILE = HERMES_ROOT / "scripts" / "pending_recalls.json"

# ── In-memory Cooldown ──────────────────────────────────────
# 執行期追蹤：程序重啟則全部遺失（冷啟動），但完全零 race condition
_cooldown_lock = Lock()           # 多執行緒安全
_sent_keys: set[str] = set()      # 已發送過的 error_key

# Cooldown 時長（小時），None = 無 cooldown（每次都通知）
_ERROR_COOLDOWN_HOURS: dict[str, Optional[float]] = {
    "📄 對話過長":   1.0,   # 1 小時內同內容不重複轟炸
    "LINE 月額度用盡": 1.0,  # LINE 當掉時別一小時轟一次
}

# ── ERROR 分類表 ────────────────────────────────────────────
# (正則表達式, 標題, 說明, 是否可自動化修復, cooldown key)
_ERROR_PATTERNS: list[tuple] = [
    (
        re.compile(r"Non-retryable client error.*?Error code: 401"),
        "🔐 認證失敗",
        "API 驗證失敗，可能是 token 失效或被撤銷",
        False,
        "🔐 認證失敗",
    ),
    (
        re.compile(r"Error code: 402"),
        "💳 帳單/額度不足",
        "MiniMax 帳戶餘額不足或需要付款",
        False,
        "💳 帳單/額度不足",
    ),
    (
        re.compile(r"HTTP 429.*Token Plan usage limit"),
        "⚡ Rate Limit（額度用盡）",
        "觸發 rate-limit，系統會自動切換備援模型 kimi-k2.6",
        False,
        "⚡ Rate Limit",
    ),
    (
        re.compile(r"LINE push 429.*monthly limit"),
        "📱 LINE 月額度用盡",
        "LINE 免費方案已達發送上限，等下月額度重置",
        False,
        "LINE 月額度用盡",
    ),
    (
        re.compile(r"Context overflow.*context_overflow"),
        "📄 對話過長",
        "對話歷史太長超出 context limit，正在自動修復",
        True,           # ✅ 可自動化修復
        "📄 對話過長",
    ),
    (
        re.compile(r"ERROR telegram\.ext.*(?:get_updates|Network Retry Loop)"),
        "📡 Telegram 連線中斷",
        "Telegram 連線中斷，Gateway 正在自動重連（10 次重試中）",
        False,
        "📡 Telegram 連線中斷",
    ),
]

# ── Fallback 事件偵測（行內匹配）────────────────────────────
_PRIMARY_BACK_PATTERN  = re.compile(r"Primary provider\s+\[(MiniMax|minimax)\].*available", re.IGNORECASE)
_PROVIDER_SWITCH_PAT   = re.compile(r"(?:using|switching to|fallback).*provider.*\[(\S+)\]", re.IGNORECASE)
_BACKUP_RESTORED_PAT   = re.compile(r"restored|primary.*available|resume", re.IGNORECASE)

# ── LINE 發送成功偵測 ─────────────────────────────────────────
# 匹配 adapter.py 寫出的結構化 log：
#   "LINE push sent to C82a...: messageIds=[<id1|id2>] quoteTokens=[<qt1|qt2>]"
#   "LINE reply sent to U...: messageIds=[<id1|id2>] quoteTokens=[<qt1|qt2>]"
_LINE_PUSH_PAT   = re.compile(
    r"LINE push sent to ([^\s:]+): messageIds=\[([^\]]+)\]"
)
_LINE_REPLY_PAT  = re.compile(
    r"LINE reply sent to ([^\s:]+): messageIds=\[([^\]]+)\]"
)

# ── Logging ─────────────────────────────────────────────────
log = logging.getLogger("fallback_monitor")
fh = logging.FileHandler(HERMES_ROOT / "scripts" / "fallback_monitor.log")
fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
log.addHandler(fh)
log.setLevel(logging.INFO)
log.propagate = False


# ════════════════════════════════════════════════════════════
# adapter.py patch 偵測 + 自動修補（補償升級後失效）        ════════════════════════════════════════════════════════════

def _is_standalone_send_patched() -> bool:
    """
    檢查 adapter.py 的 _standalone_send 是否已patch（即有寫 messageId log）。
    讀取原始文字判斷，不 import（避免觸發完整載入）。
    """
    adapter_path = HERMES_ROOT / "hermes-agent" / "plugins" / "platforms" / "line" / "adapter.py"
    try:
        content = adapter_path.read_text(encoding="utf-8")
        return 'messageIds=[' in content and '_adapter_logger' in content
    except Exception:
        return False


def _patch_standalone_send() -> bool:
    """
    自動修補 adapter.py：在 _standalone_send 的 client.push 後加入 messageId log。
    成功回傳 True，失敗回 False。
    """
    adapter_path = HERMES_ROOT / "hermes-agent" / "plugins" / "platforms" / "line" / "adapter.py"
    old = (
        "    client = _LineClient(token)\n"
        "    try:\n"
        "        await client.push(chat_id, messages)\n"
        "        return {\"success\": True, \"message_id\": None}\n"
    )
    new = (
        "    client = _LineClient(token)\n"
        "    import logging as _log\n"
        "    _adapter_logger = _log.getLogger(\"line_adapter\")\n"
        "    try:\n"
        "        sent = await client.push(chat_id, messages)\n"
        "        first_id = (sent[0].get(\"id\") if sent else None)\n"
        "        ids_log = \"|\".join(m.get(\"id\", \"\") for m in sent)\n"
        "        _adapter_logger.info(\n"
        "            \"LINE push sent to %s: messageIds=[%s] quoteTokens=[%s]\",\n"
        "            chat_id,\n"
        "            ids_log,\n"
        "            \"|\".join(m.get(\"quoteToken\", \"\") for m in sent),\n"
        "        )\n"
        "        return {\"success\": True, \"message_id\": first_id}\n"
    )
    try:
        content = adapter_path.read_text(encoding="utf-8")
        if old not in content:
            log.info("adapter.py 已patch或格式不同，跳過")
            return True
        new_content = content.replace(old, new, 1)
        adapter_path.write_text(new_content, encoding="utf-8")
        log.info("adapter.py patch 完成（_standalone_send 加入 messageId log）")
        return True
    except Exception as e:
        log.error("adapter.py patch 失敗: %s", e)
        return False


# ════════════════════════════════════════════════════════════
# 單例守護（startup 清理）                                    ════════════════════════════════════════════════════════════

def _clean_stale_lock() -> None:
    """刪除孤兒 PID 檔（上次程序非正常結束留下）。"""
    pid_file = HERMES_ROOT / "scripts" / ".fallback_monitor.pid"
    try:
        pid_file.unlink(missing_ok=True)
    except Exception:
        pass


# ════════════════════════════════════════════════════════════
# 工具函式
# ════════════════════════════════════════════════════════════

def _read_env_token() -> Optional[str]:
    """從 default profile .env 讀取 TELEGRAM_BOT_TOKEN。"""
    try:
        for line in (HERMES_ROOT / ".env").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "TELEGRAM_BOT_TOKEN":
                return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def _send_telegram(token: str, text: str) -> bool:
    """發送 Telegram 純文字訊息。失敗不拋例外，只回 False。"""
    import urllib.request
    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = json.dumps({
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "disable_notification": False,
        }).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status == 200
    except Exception as e:
        log.warning("Telegram 發送失敗: %s", e)
        return False


# ════════════════════════════════════════════════════════════
# LINE 回收（檔案 + 計時器）                                   ════════════════════════════════════════════════════════════

_recall_lock = Lock()          # 保護 pending_recalls.json
_recall_timers: list = []      # 追蹤待發計時器（可追加不可刪）


def _read_env_line_token() -> Optional[str]:
    """從 default profile .env 讀取 LINE_CHANNEL_ACCESS_TOKEN。"""
    try:
        for line in (HERMES_ROOT / ".env").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "LINE_CHANNEL_ACCESS_TOKEN":
                return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return None


def _load_pending_recalls() -> dict:
    """讀取 pending_recalls.json，不存在則回傳空結構。"""
    try:
        if PENDING_RECALLS_FILE.exists():
            return json.loads(PENDING_RECALLS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"pending": []}


def _save_pending_recalls(data: dict) -> None:
    """寫入 pending_recalls.json。"""
    try:
        PENDING_RECALLS_FILE.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        log.error("pending_recalls.json 寫入失敗: %s", e)


def _enqueue_recall(message_id: str, sent_at: str, chat_id: str) -> None:
    """
    將一筆 LINE 訊息寫入待回收清單，並排定 5 分鐘後 recall。
    同一 messageId 不重複加入（冪等）。
    """
    data = _load_pending_recalls()
    # 避免重複
    if any(e.get("messageId") == message_id for e in data["pending"]):
        log.debug("messageId %s 已在回收清單，跳過", message_id)
        return

    entry = {"messageId": message_id, "sentAt": sent_at, "chatId": chat_id}
    data["pending"].append(entry)
    _save_pending_recalls(data)
    log.info("LINE 回收排程: messageId=%s chatId=%s 將於 %ds 後回收",
             message_id, chat_id, LINE_RECALL_DELAY)

    # 排定計時器（計時結束後才真正 recall）
    def _do_recall(msg_id: str = message_id, cid: str = chat_id):
        _recall_line_message(msg_id, cid)
        # 從清單移除（無論成功與否）
        with _recall_lock:
            d = _load_pending_recalls()
            d["pending"] = [e for e in d["pending"] if e.get("messageId") != msg_id]
            _save_pending_recalls(d)
        log.info("LINE 回收計時器完成: messageId=%s", msg_id)

    t = threading.Timer(LINE_RECALL_DELAY, _do_recall)
    t.daemon = True
    t.start()
    with _recall_lock:
        _recall_timers.append(t)


def _recall_line_message(message_id: str, chat_id: str) -> None:
    """透過 LINE Messaging API 撤回指定訊息。"""
    token = _read_env_line_token()
    if not token:
        log.warning("LINE_CHANNEL_ACCESS_TOKEN 讀不到，放棄回收 messageId=%s", message_id)
        return

    import urllib.request
    payload = json.dumps({"messageId": message_id}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.line.me/v2/bot/message/revoke",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                log.info("LINE 回收成功: messageId=%s", message_id)
            else:
                log.warning("LINE 回收 HTTP %d: messageId=%s", resp.status, message_id)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        log.warning("LINE 回收失敗: messageId=%s HTTP %d body=%s", message_id, e.code, body[:200])
    except Exception as e:
        log.warning("LINE 回收例外: messageId=%s error=%s", message_id, e)


# ════════════════════════════════════════════════════════════
# YAML 讀寫（pyyaml 延遲 import）                               ════════════════════════════════════════════════════════════

def _load_yaml_config() -> dict:
    try:
        import yaml
        return yaml.safe_load((CONFIG_FILE).read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _write_yaml_config(cfg: dict) -> bool:
    try:
        import yaml
        (CONFIG_FILE).write_text(
            yaml.safe_dump(cfg, allow_unicode=True, default_flow_style=False),
            encoding="utf-8",
        )
        return True
    except Exception as e:
        log.error("YAML 寫入失敗: %s", e)
        return False


def _ensure_conversation_autocompact() -> bool:
    """確保 config.yaml 內 conversation.auto_compact: true。"""
    cfg = _load_yaml_config()
    if cfg.get("conversation", {}).get("auto_compact") is True:
        return True  # 已經開了
    cfg.setdefault("conversation", {})["auto_compact"] = True
    log.info("寫入 config.yaml: conversation.auto_compact = true")
    return _write_yaml_config(cfg)


# ════════════════════════════════════════════════════════════
# Cooldown 邏輯（in-memory）                                   ════════════════════════════════════════════════════════════

def _cooldown_ok(error_key: str, content_prefix: str = "") -> bool:
    """
    檢查是否在 cooldown 中。
    error_key: 錯誤類型 key（用來查 _ERROR_COOLDOWN_HOURS）
    content_prefix: 錯誤內容前綴（enhance 去重精確度）

    回傳 True = 可以通知，False = 在 cooldown 內應跳過。
    """
    hours = _ERROR_COOLDOWN_HOURS.get(error_key)
    if hours is None:
        return True  # 無 cooldown，每次都通知

    # 建立增強 key：error_key + 內容前綴（避免同類不同內文全部被 block）
    if content_prefix:
        cooldown_key = f"{error_key}|{content_prefix[:30]}"
    else:
        cooldown_key = error_key

    with _cooldown_lock:
        if cooldown_key in _sent_keys:
            return False

        # 標記為已發送
        _sent_keys.add(cooldown_key)

        # 安排自動移除（cooldown 結束後釋放記憶體）
        def _release():
            time.sleep(int(hours * 3600))
            with _cooldown_lock:
                _sent_keys.discard(cooldown_key)
            log.debug("Cooldown 解除: %s", cooldown_key)

        import threading
        t = threading.Thread(target=_release, daemon=True)
        t.start()
        return True


# ════════════════════════════════════════════════════════════
# 事件處理                                                   ════════════════════════════════════════════════════════════

def _process_error_line(line: str, timestamp_str: str, token: str) -> None:
    """檢查單行是否為已知 ERROR pattern，評估是否通知。"""
    for pat, title, desc, can_fix, cooldown_key in _ERROR_PATTERNS:
        m = pat.search(line)
        if not m:
            continue

        content_prefix = m.group(0)[:50] if m else ""
        if not _cooldown_ok(cooldown_key, content_prefix):
            log.debug("Cooldown 中，跳過: %s", title)
            return

        msg = (
            f"🚨 系統錯誤通知\n"
            f"時間：{timestamp_str}\n"
            f"類型：{title}\n"
            f"說明：{desc}\n"
            f"原始錯誤：{m.group(0)[:120]}"
        )

        if _send_telegram(token, msg):
            log.info("已通知: %s", title)
        return  # 一行只處理一個 ERROR


# ════════════════════════════════════════════════════════════
# 主迴圈                                                   ════════════════════════════════════════════════════════════

def main() -> None:
    log.info("啟動，目標錯誤通知 + 自動化修復")

    _clean_stale_lock()

    # 注意：adapter.py 修補改為手動執行（用户說「套件更新完了」一併處理）
    # 手動指令：
    # python3 -c "
    # import sys; sys.path.insert(0, r'C:\\Users\\Claw\\AppData\\Local\\hermes\\scripts');
    # from fallback_monitor import _patch_standalone_send; _patch_standalone_send()
    # "

    token = _read_env_token()
    if not token:
        log.error("找不到 TELEGRAM_BOT_TOKEN，離開")
        sys.exit(1)

    # 啟動時主動確認 auto_compact 已開啟（提前預防）
    _ensure_conversation_autocompact()

    # 讓 log settle，避免吃到上次殘餘行
    time.sleep(BOOT_SETTLE)

    last_pos = AGENT_LOG.stat().st_size if AGENT_LOG.exists() else 0

    while True:
        try:
            if not AGENT_LOG.exists():
                time.sleep(POLL_INTERVAL)
                continue

            size = AGENT_LOG.stat().st_size
            if size < last_pos:
                # log 被輪替（歸零），從頭開始
                last_pos = 0
                log.info("agent.log 已被輪替，重置讀取位置")

            with open(AGENT_LOG, "r", encoding="utf-8", errors="replace") as f:
                f.seek(last_pos)
                new_lines = f.readlines()
                last_pos = f.tell()

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            for line in new_lines:
                line = line.strip()
                if not line:
                    continue

                # 1) ERROR 事件
                _process_error_line(line, now_str, token)

                # 2) Context overflow → 立即修復（不等下一次輪詢）
                if "Context overflow" in line and "context_overflow" in line:
                    log.warning("偵測到 Context overflow，立即執行修復")
                    if _ensure_conversation_autocompact():
                        _send_telegram(
                            token,
                            "✅ Context overflow 自動修復：已開啟對話壓縮（auto_compact）"
                        )

                # 3) LINE 訊息發送成功 → 排定 5 分鐘後回收
                for pat in (_LINE_PUSH_PAT, _LINE_REPLY_PAT):
                    m = pat.search(line)
                    if m:
                        chat_id  = m.group(1)
                        ids_str  = m.group(2)          # "id1|id2|..."
                        now_ts   = datetime.now().strftime("%Y-%m-%dT%H:%M:%S%z")
                        for msg_id in ids_str.split("|"):
                            msg_id = msg_id.strip()
                            if msg_id:
                                _enqueue_recall(msg_id, now_ts, chat_id)
                        break  # 一次只處理一筆 match（同一行不會有 push+reply）

            time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            log.info("收到 Ctrl+C，正常結束")
            break
        except Exception as e:
            log.error("輪詢例外: %s", e)
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    main()
