#!/usr/bin/env python3
"""
系統健康檢查腳本（工具人專用）
功能說明：每小時巡檢 default / bigdataanalyst / thetoolman 三個 profile 的所有 cron jobs，
         自動重啟有問題的任務，無法修復的則發送到會議室預警。
適用場景：工具人當維運者（C 方案核心）
上下游關係：被 cron job 「每小時健康檢查」呼叫，發現問題後 call hermes cron run 或輸出預警
輸入/輸出：無輸入；輸出送到 stdout（cron delivery=local）
"""
import subprocess, json, re, os, urllib.request, urllib.parse
from datetime import datetime

PROFILES = ["default", "bigdataanalyst", "thetoolman"]
ALERT_CHAT_ID = "8098495225"

def get_env(profile):
    """從 profile 的 .env 讀取 token"""
    env_path = rf"C:\Users\Claw\AppData\Local\hermes\profiles\{profile}\.env"
    token = None
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                if "TELEGRAM_BOT_TOKEN" in line and "=" in line:
                    token = line.split("=", 1)[1].strip()
                    # 脫敏顯示
                    if len(token) > 8:
                        token = token[:8] + "***"
                    break
    return token

TOOLMAN_TOKEN = get_env("thetoolman")
LOG = r"C:\Users\Claw\AppData\Local\hermes\profiles\thetoolman\scripts\health_check.log"

def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass

def run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return -1, "", "TIMEOUT"

def parse_cron_list(raw):
    """解析 hermes cron list 的表格輸出"""
    jobs = []
    blocks = re.split(r'\n(?=\s+[\da-f]{12}\s+\[)', raw)
    for block in blocks:
        if not block.strip():
            continue
        m_id = re.search(r'([\da-f]{12})\s+\[', block)
        if not m_id:
            continue
        job_id = m_id.group(1)
        m_name = re.search(r'Name:\s+(.+)', block)
        name = m_name.group(1).strip() if m_name else "?"
        m_script = re.search(r'Script:\s+(.+)', block)
        script = m_script.group(1).strip() if m_script else ""
        m_last = re.search(r'Last run:\s+(.+?)\s+(ok|error|paused)\s*(.*)', block, re.DOTALL)
        if m_last:
            last_run = m_last.group(1).strip()
            last_status = m_last.group(2)
            error_msg = m_last.group(3).strip()
        else:
            last_run, last_status, error_msg = None, None, ""
        m_enabled = re.search(r'\[(active|paused)\]', block)
        state = m_enabled.group(1) if m_enabled else "?"
        jobs.append({
            "job_id": job_id, "name": name, "script": script,
            "last_run": last_run, "last_status": last_status,
            "error_msg": error_msg, "state": state,
        })
    return jobs

def get_script_path(profile, script):
    """解析 script 為絕對路徑"""
    if not script:
        return None
    # 去掉命令行參數（--retry 等）
    base_script = script.split(" ")[0].strip()
    if base_script.startswith("../"):
        # ../scripts/xxx.py → 從 profiles/<profile>/ 的上層對應過去
        if profile == "default":
            # default 的 scripts 在 hermes/scripts/ 而非 profiles/default/scripts/
            base = r"C:\Users\Claw\AppData\Local\hermes"
        else:
            base = rf"C:\Users\Claw\AppData\Local\hermes\profiles\{profile}"
        rel = base_script.replace("../", "")
        return os.path.join(base, rel)
    else:
        if profile == "default":
            return rf"C:\Users\Claw\AppData\Local\hermes\scripts\{base_script}"
        else:
            return rf"C:\Users\Claw\AppData\Local\hermes\profiles\{profile}\scripts\{base_script}"

def check_gateway(profile):
    """檢查 profile 的 gateway 是否活著（用 hermes gateway list 全局指令）"""
    code, out, _ = run('hermes gateway list', timeout=8)
    if code != 0:
        return False
    # 找 "✓ profile (current) — PID xxx" 或 "✓ profile — PID xxx"
    pattern = re.compile(r'[✓✗]\s+' + re.escape(profile) + r'(\s+\(current\))?\s+—\s+(PID \d+|stopped)', re.IGNORECASE)
    m = pattern.search(out)
    if not m:
        return False
    return "PID" in m.group(0) and "stopped" not in m.group(0).lower()

def try_run(profile, job_id, skip_self_check=True):
    """skip_self_check: 若為 True，執行前先確認自己 job ID，避免巢狀遞迴"""
    if skip_self_check:
        # 確認即將執行的是否是自己（health_check 嘗試重跑自己會造成巢狀）
        code_list, out_list, _ = run(f'hermes cron list --profile {profile}', timeout=15)
        if code_list == 0:
            block_match = re.search(r'\n\s+' + re.escape(job_id) + r'\s+\[active\]\n.*?Script:\s+(.+)', out_list, re.DOTALL)
            if block_match:
                script_cmd = block_match.group(1).strip()
                script_name = script_cmd.split(" ")[0].strip()
                # health_check / health_check.py → 跳過
                if script_name in ("health_check.py", "health_check"):
                    return False, "SKIP_self"
    code, out, err = run(f'hermes cron run --profile {profile} {job_id}', timeout=30)
    return code == 0, (out + err)[:300]

def send_alert(messages):
    # 從 .env 讀完整 token（避開 mask 格式 8914577212:***）
    env_path = r"C:\Users\Claw\AppData\Local\hermes\profiles\thetoolman\.env"
    full_token = None
    if os.path.exists(env_path):
        with open(env_path) as f:
            content = f.read()
        # 找 TELEGRAM_BOT_TOKEN= 後不是 *** 的行
        for line in content.splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                val = line.split("=", 1)[1].strip()
                if "***" not in val:  # 確認不是 mask 版
                    full_token = val
                    break
    if not full_token:
        log("無法發送 Alert：無法讀取完整 TOOLMAN_TOKEN")
        return

    text = "⚠️ *系統健康檢查報警*\n\n" + "\n".join(messages)
    # Telegram Markdown: escape | _ ` 三種元字符
    for ch in ("|", "`", "_", "*"):
        text = text.replace(ch, "\\" + ch)
    data = json.dumps({
        "chat_id": ALERT_CHAT_ID,
        "text": text,
        "parse_mode": "Markdown"
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{full_token}/sendMessage",
        data=data,
        headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
        log("Alert 發送成功")
    except Exception as e:
        log(f"Alert 發送失敗: {e}")

def main():
    log("=== 健康檢查開始 ===")
    alerts = []
    repaired = []

    for profile in PROFILES:
        log(f"檢查 profile: {profile}")

        # Step 1: gateway 是否活著
        alive = check_gateway(profile)
        if not alive:
            log(f"  ⚠️ Gateway 已停止，嘗試重啟...")
            code, out, err = run(f'hermes gateway restart', timeout=15, env_profile=profile)
            if code == 0:
                repaired.append(f"{profile} Gateway 重啟成功")
                log(f"  → 重啟成功")
            else:
                alerts.append(f"*{profile}* Gateway 進程已停止且重啟失敗，需要人工介入！")
                log(f"  → 重啟失敗: {err[:100]}")
            continue

        # Step 2: 取得 job 清單
        code, out, err = run(f'hermes cron list --profile {profile}', timeout=15)
        if code != 0:
            alerts.append(f"*{profile}* 無法取得任務列表: {err[:100]}")
            log(f"  → 無法取得任務列表: {err}")
            continue

        jobs = parse_cron_list(out)
        log(f"  找到 {len(jobs)} 個任務")

        for job in jobs:
            jid = job["job_id"]
            name = job["name"]
            status = job["last_status"]
            state = job["state"]
            script = job["script"]
            error_msg = job["error_msg"]

            if state == "paused":
                continue

            if status == "error":
                log(f"  ❌ {name} — {error_msg[:80]}")

                # 檢查 script 是否存在
                if script:
                    script_path = get_script_path(profile, script)
                    if script_path and not os.path.exists(script_path):
                        alerts.append(
                            f"*{profile}* 任務「{name}」\n"
                            f"腳本遺失: `{script}`\n"
                            f"需人工修復！"
                        )
                        log(f"  → 腳本不存在: {script_path}")
                        continue

                # 自動重跑（跳過嘗試重跑 health_check 自己的 job，防止巢狀遞迴）
                ok, result = try_run(profile, jid)
                if ok:
                    repaired.append(f"{profile}/{name}")
                    log(f"  → 重跑成功")
                elif result == "SKIP_self":
                    log(f"  → 跳過（嘗試重跑自己）")
                else:
                    alerts.append(
                        f"*{profile}* 任務「{name}」重跑失敗\n"
                        f"Job ID: `{jid}`\n"
                        f"原因: {result[:150]}"
                    )
                    log(f"  → 重跑失敗: {result[:100]}")

    # 發送預警
    if alerts:
        send_alert(alerts)

    log(f"=== 健康檢查完成 ===")
    log(f"修復: {repaired if repaired else '無'}")
    log(f"預警: {len(alerts)} 條")

if __name__ == "__main__":
    main()
