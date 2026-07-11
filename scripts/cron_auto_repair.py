"""
Cron Auto-Repair Daemon — 工具人維運者
=========================================
角色：系統維運者，發現問題自動修，真的修不了才預警。

巡查範圍：hermes 所有 profile 的所有 jobs
修復策略：
  1. 失敗的 job → cron run 重啟一次
  2. repeat 上限 > 800 → 提高到 9999
  3. 暫停中的 job → 嘗試恢復
  4. 無法自動修復的問題 → 在會議室預警

執行頻率：每小時（由 cron job 觸發）
"""
import subprocess
import sys
import re
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

TELEGRAM_BOT_TOKEN = "8187347350:AAGoI6at0kqKxO3LlEyVo7-ABZc1GN9AyAc"
TELEGRAM_HOME_CHANNEL = "8098495225"  # 會議室（維運預警發到這裡）
TELEGRAM_TOOLMAN     = "8760030469"   # 小祕書（協作通知）

def run(cmd):
    result = subprocess.run(cmd, shell=True, capture_output=True)
    try:
        out = result.stdout.decode("utf-8", errors="replace").strip()
    except Exception:
        out = result.stdout.decode("cp950", errors="replace").strip()
    return out, result.returncode

def log(msg, silent=False):
    """silent=True 時只寫 log 檔，不噴 stdout"""
    if not silent:
        print(msg)
    # log 檔始終寫
    try:
        log_path = Path.home() / "AppData" / "Local" / "hermes" / "scripts" / "cron_auto_repair.log"
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass

def send_telegram(msg, chat_id=TELEGRAM_HOME_CHANNEL):
    import urllib.request
    import urllib.parse
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": msg,
        "parse_mode": "Markdown"
    }).encode()
    try:
        req = urllib.request.Request(url, data=data)
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[WARN] Telegram notify failed: {e}")

def get_all_profiles():
    """列舉所有 hermes profile 目錄"""
    base = Path.home() / "AppData" / "Local" / "hermes" / "profiles"
    if not base.exists():
        return []
    return [d.name for d in base.iterdir() if d.is_dir()]

def cron_list_json(profile):
    """用 --json 嘗試取得指定 profile 的 job 清單"""
    out, code = run(f'hermes cron list --json --profile {profile}')
    if code == 0:
        try:
            return json.loads(out)
        except Exception:
            pass
    return None

def parse_jobs_text(text):
    """
    解析 hermes cron list 的文字輸出。
    格式：每個 job 以 '  [job_id] [state]' 區塊呈現。
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    jobs = []

    # 以 '  [job_id] [state]' 行為起始，貪婪抓到下一個相同結構或結尾
    pattern = re.compile(
        r'^  (\w+)\s+\[(\w+)\](.*?)(?=^  \w|\Z)',
        re.MULTILINE | re.DOTALL
    )
    for m in pattern.finditer(text):
        job_id = m.group(1)
        state  = m.group(2)
        body   = m.group(3)

        job = {"job_id": job_id, "state": state}

        for line in body.split('\n'):
            line = line.strip()
            if not line:
                continue
            # 'Name:      weekday_us_stock_news_scan'
            km = re.match(r'^(\w+(?:\s\w+)*):\s+(.*)', line)
            if not km:
                continue
            key = km.group(1).lower().replace(" ", "")
            val = km.group(2).strip()

            if key == "name":
                job["name"] = val
            elif key in ("lastrun", "lastrunstatus", "last-status", "laststatus"):
                if val.lower().startswith("error"):
                    job["last_status"] = "error"
                    parts = val.split(":", 1)
                    if len(parts) > 1:
                        job["last_error"] = parts[1].strip()
                else:
                    job["last_status"] = val
            elif key == "repeat":
                job["repeat"] = val
            elif key in ("nextrun", "nextrunat", "next-run"):
                job["next_run"] = val

        jobs.append(job)

    return jobs

def inspect_job_error(jid, profile):
    """
    深入診斷 job 失敗原因，回傳 (can_auto_fix, reason)
    """
    # 嘗試取得 job 詳細資訊
    out, code = run(f"hermes cron list --profile {profile}")
    if code == 0:
        text = out.replace("\r\n", "\n").replace("\r", "\n")
        # 找這個 job 的 error 敘述
        block_m = re.search(
            rf'^  {re.escape(jid)}\s+\[(\w+)\](.*?)(?=^  \w|\Z)',
            text, re.MULTILINE | re.DOTALL
        )
        if block_m:
            body = block_m.group(2)
            err_m = re.search(r'Last status:\s+error[:\s]*(.*)', body, re.IGNORECASE)
            if err_m:
                err_detail = err_m.group(1).strip()
                # 根據錯誤類型判斷能否自動修
                if "Script not found" in err_detail or "script not found" in err_detail.lower():
                    script_m = re.search(r'[Cc]annot find (script|file):\s*(.+)', err_detail)
                    if script_m:
                        script_path = script_m.group(2).strip()
                    else:
                        # 從路徑關鍵字猜測
                        script_path = err_detail.split(":")[-1].strip()
                    return False, f"腳本遺失：{script_path}"
                if "Syntax error" in err_detail or "syntax error" in err_detail.lower():
                    return False, f"腳本語法錯誤：{err_detail[:80]}"
                if "Python" in err_detail and ("error" in err_detail.lower() or "Exception" in err_detail):
                    # Python runtime error，嘗試重跑可能有用
                    return True, f"Python 執行錯誤（可重跑）：{err_detail[:80]}"
                # 網路、API 等暫時性錯誤 → 可重跑
                return True, f"可重跑修復：{err_detail[:80]}"
    return True, "未知錯誤"

def main():
    now = datetime.now(timezone(timedelta(hours=8)))
    ts = now.strftime("%Y-%m-%d %H:%M")

    global_actions  = []   # 需要在會議室預警的
    auto_fixed      = []   # 已自動修復的
    problem_jobs    = []   # 無法自動修復，需要人工處理的

    all_profiles = get_all_profiles()

    for profile in all_profiles:
        # 嘗試 JSON 格式（更快、更精確）
        data = cron_list_json(profile)
        if data and isinstance(data, dict) and "jobs" in data:
            jobs = data["jobs"]
        else:
            # fallback 到文字解析
            out, code = run(f"hermes cron list --profile {profile}")
            if code != 0:
                global_actions.append(f"⚠️ 無法讀取 profile：{profile}")
                continue
            jobs = parse_jobs_text(out)

        log(f"  共 {len(jobs)} 個任務", silent=True)

        for job in jobs:
            jid         = job.get("job_id", "")
            name        = job.get("name", jid)
            last_status = job.get("last_status", "ok")
            repeat      = job.get("repeat", "0/999")
            state       = job.get("state", "active")

            # ── 1. 失敗的 job ──
            if last_status == "error":
                last_error = job.get("last_error", "未知錯誤")
                can_fix, reason = inspect_job_error(jid, profile)

                if can_fix:
                    print(f"  ⚠️ [{profile}] {name} 失敗：{reason}")
                    run(f"hermes cron run {jid} --profile {profile}")
                    auto_fixed.append(f"[{profile}] {name}：{reason}")
                else:
                    print(f"  🔴 [{profile}] {name} 無法自動修復：{reason}")
                    problem_jobs.append({
                        "profile": profile,
                        "name": name,
                        "job_id": jid,
                        "reason": reason
                    })

            # ── 2. repeat 上限快要到了（> 800 且上限 <= 999）──
            try:
                parts = repeat.split("/")
                current = int(parts[0])
                limit   = int(parts[1])
                if current > 800 and limit <= 999:
                    print(f"  🔧 [{profile}] {name} 上限擴充：{current}/{limit} → 9999")
                    run(f"hermes cron update {jid} --repeat 9999 --profile {profile}")
                    auto_fixed.append(f"[{profile}] {name}：repeat 上限 {current}/999 → 9999")
            except Exception:
                pass

            # ── 3. 暫停中的 job → 嘗試恢復 ──
            if state == "paused":
                print(f"  ⏸️→▶ [{profile}] {name} 恢復執行")
                run(f"hermes cron resume {jid} --profile {profile}")
                auto_fixed.append(f"[{profile}] {name}：從暫停恢復")

    # ── 產出報告 ──

    if not auto_fixed and not problem_jobs:
        # 完全靜默，不輸出任何內容
        return

    lines = [f"🛠️ 工具人維運報告｜{ts}"]

    if auto_fixed:
        lines.append("\n**✅ 已自動修復**")
        for a in auto_fixed:
            lines.append(f"  • {a}")

    if problem_jobs:
        lines.append("\n**🔴 需要人工處理**")
        for p in problem_jobs:
            lines.append(f"  • [{p['profile']}] {p['name']}")
            lines.append(f"    Job ID: `{p['job_id']}`")
            lines.append(f"    原因：{p['reason']}")

    report = "\n".join(lines)
    print(report)

    # 發送到會議室
    send_telegram(report)

    # 順便通知小祕書（協作通知）
    if problem_jobs:
        problem_text = "\n".join([
            f"• [{p['profile']}] {p['name']}：{p['reason']}"
            for p in problem_jobs
        ])
        notify_msg = (
            f"🔴 *工具人維運預警*\n"
            f"以下 job 需要協助處理：\n{problem_text}\n"
            f"請確認是否需要協助。"
        )
        send_telegram(notify_msg, TELEGRAM_TOOLMAN)

if __name__ == "__main__":
    main()
