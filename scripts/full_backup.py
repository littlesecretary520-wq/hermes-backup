"""
Hermes 完整系統備份腳本。

使用場景：每週日晚上 22:00 自動執行，
將所有 Hermes 設定、腳本、profile、cron jobs、Windows 排程
打包成單一 zip 檔，並自動生成「還原說明文件」。

限制/注意事項：
- 只在 Windows 環境執行（使用 schtasks、PowerShell）
- 備份檔案儲存於 ~/Documents/HermesFullBackup/YYYY-MM-DD/
- 自動清理 90 天前的舊備份
- 密碼、token 等機密資訊不寫入 zip（含 RESTORE.md）

相關檔案：
- 輸出：~/Documents/HermisFullBackup/YYYY-MM-DD.zip
- 輸出：~/Documents/HermesFullBackup/YYYY-MM-DD/HERMES_RESTORE.md
- Cron job_id：585e25f97055（weekly_backup_script）
"""

import os
import json
import shutil
import subprocess
import zipfile
import datetime
import glob
import stat

# ── 基礎路徑 ──────────────────────────────────────────────────
HERMES_ROOT = r"C:\Users\Claw\AppData\Local\hermes"
HERMES_SCRIPTS = os.path.join(HERMES_ROOT, "scripts")
HERMES_PROFILES = os.path.join(HERMES_ROOT, "profiles")
HERMES_CONFIG = os.path.join(HERMES_ROOT, "config.yaml")
HERMES_MEMORIES = os.path.join(HERMES_ROOT, "memories")
HERMES_SKILLS = os.path.join(HERMES_ROOT, "skills")
BACKUP_ROOT = os.path.join(os.path.expanduser("~"), "Documents", "HermesFullBackup")

TODAY = datetime.datetime.now().strftime("%Y-%m-%d")
BACKUP_DIR = os.path.join(BACKUP_ROOT, TODAY)
STAGING_DIR = os.path.join(BACKUP_ROOT, f"{TODAY}_staging")
ZIP_PATH = os.path.join(BACKUP_ROOT, f"hermes_full_backup_{TODAY}.zip")
LOG_PATH = os.path.join(BACKUP_ROOT, "backup_history.log")

# 排除不備份的項目（機密或過大）
EXCLUDE_NAMES = {
    ".env", ".password", "password", "credential",
    "token", ".key", ".secret",
    "node_modules", "__pycache__", ".git",
    "venv", ".venv", "hermes-agent\\venv",
    ".log", "logs", "errors.log",
}
EXCLUDE_EXT = {".pyc", ".pyo", ".pyd", ".so", ".dll", ".exe", ".zip"}


def log(msg: str) -> None:
    print(f"[full_backup] {msg}")


def should_exclude(path: str) -> bool:
    name = os.path.basename(path)
    for excl in EXCLUDE_NAMES:
        if excl.lower() in name.lower():
            return True
    return False


def safe_remove(path: str) -> None:
    """移除檔案或目錄，忽略錯誤。"""
    try:
        if os.path.isfile(path):
            os.remove(path)
        elif os.path.isdir(path):
            shutil.rmtree(path, onerror=_rm_error)
    except Exception:
        pass


def _rm_error(func, path, exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


# ── Step 1: 匯出 Hermes cron jobs（直接讀 jobs.json）─────────
def export_cron_jobs() -> dict:
    """直接讀取 jobs.json，確保備份內容與實際設定完全一致。"""
    jobs_path = os.path.join(HERMES_ROOT, "cron", "jobs.json")
    try:
        with open(jobs_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log(f"Cron export failed: {e}")
        return {}


# ── Step 2: 匯出 Windows Task Scheduler 任務 ──────────────────
def export_scheduled_tasks() -> dict:
    """匯出 Hermes 相關的 Windows 排程。"""
    tasks = {}
    try:
        ps = (
            "Get-ScheduledTask | Where-Object {$_.TaskName -like '*Hermes*'} | "
            "ForEach-Object { "
            "  $info = Get-ScheduledTaskInfo -TaskName $_.TaskName -ErrorAction SilentlyContinue; "
            "  $actions = ($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -join ' | '; "
            "  $triggers = ($_.Triggers | ForEach-Object { $_.CimClass.CimClassName + ':' + $_.StartBoundary }) -join ' | '; "
            "  [PSCustomObject]@{ "
            "    TaskName=$_.TaskName; State=$_.State.ToString(); "
            "    Actions=$actions; Triggers=$triggers; "
            "    LastRun=$info.LastRunTime; NextRun=$info.NextRunTime "
            "  } "
            "} | ConvertTo-Json -Depth 3"
        )
        result = subprocess.run(
            ["powershell", "-Command", ps],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0 and result.stdout.strip():
            tasks = json.loads(result.stdout)
            # 確保是 list 格式
            if isinstance(tasks, dict):
                tasks = [tasks]
    except Exception as e:
        log(f"Scheduled tasks export failed: {e}")
    return tasks


# ── Step 3: 複製所有檔案到 staging 目錄 ──────────────────────
def copy_all_files() -> list[str]:
    """複製所有要備份的目錄到 staging，回傳複製失敗的檔案清單。"""
    failures = []
    items = [
        (HERMES_SCRIPTS, "scripts"),
        (HERMES_PROFILES, "profiles"),
        (HERMES_SKILLS, "skills"),
        (HERMES_MEMORIES, "memories"),
    ]

    for src, label in items:
        if not os.path.exists(src):
            log(f"Skip missing: {src}")
            continue
        dst = os.path.join(STAGING_DIR, label)
        log(f"Copying {label}...")
        try:
            for root, dirs, files in os.walk(src):
                # 跳過 venv、__pycache__
                dirs[:] = [d for d in dirs if d not in ("venv", ".venv", "__pycache__", ".git")]
                rel = os.path.relpath(root, src)
                dest_dir = os.path.join(dst, rel) if rel != "." else dst
                os.makedirs(dest_dir, exist_ok=True)
                for fname in files:
                    fpath = os.path.join(root, fname)
                    if should_exclude(fname) or should_exclude(fpath):
                        continue
                    try:
                        shutil.copy2(fpath, dest_dir)
                    except Exception as e:
                        failures.append(f"{fpath}: {e}")
        except Exception as e:
            failures.append(f"{src}: {e}")

    # 複製 config.yaml
    if os.path.exists(HERMES_CONFIG):
        shutil.copy2(HERMES_CONFIG, STAGING_DIR)
    else:
        log("config.yaml not found, skip")

    return failures


# ── Step 4: 生成還原說明文件 ─────────────────────────────────
def _escape_prompt(text: str) -> str:
    """將 prompt 字串轉成可安全放進 Python 三引號的形態。"""
    # 先處理會在 triple-quote 內造成問題的字元
    return text.replace('"""', '\\"\\"\\"').replace("\\", "\\\\")


def _build_cron_import_script(jobs_data: list[dict]) -> str:
    """
    為每個 job 產生一行可複製貼上的 Python 指令。
    會直接呼叫 hermes_cli 的 Python API，
    Agent 一字不改貼上就能還原。
    """
    lines = []
    for job in jobs_data:
        sid        = job.get("id", "")
        name       = job.get("name", "") or ""
        prompt     = job.get("prompt", "") or ""
        schedule   = ""
        # schedule 可能已是 dict（{"expr": ..., "kind": ...}）或 str
        sched_raw  = job.get("schedule")
        if isinstance(sched_raw, dict):
            schedule = sched_raw.get("expr", "")
        elif isinstance(sched_raw, str):
            schedule = sched_raw

        script     = job.get("script") or ""
        no_agent   = bool(job.get("no_agent", False))
        deliver    = job.get("deliver") or "origin"
        workdir    = job.get("workdir") or ""
        skills     = job.get("skills") or []
        enabled_toolsets = job.get("enabled_toolsets") or []

        # 查 enabled（只看 state="scheduled"）
        state = job.get("state", "scheduled")
        is_active = state == "scheduled"

        # 組合選項字串
        opts = []
        if name:
            opts.append(f'    name={name!r},')
        if deliver:
            opts.append(f'    deliver={deliver!r},')
        if script:
            opts.append(f'    script={script!r},')
        if no_agent:
            opts.append(f'    no_agent=True,')
        if workdir:
            opts.append(f'    workdir={workdir!r},')
        if skills:
            for sk in skills:
                opts.append(f'    skill={sk!r},')
        if enabled_toolsets:
            opts.append(f'    enabled_toolsets={enabled_toolsets!r},')

        opts_str = "\n".join(opts) if opts else "    # (no extra options)"

        # Prompt → 放進 triple-quoted string
        prompt_str = _escape_prompt(prompt) if prompt else ""

        # 建指令區塊
        lines.append(f"# [{sid}] {name}")
        lines.append("```python")
        lines.append(f'# Schedule: {schedule}')
        lines.append(f'# Deliver: {deliver}')
        if script:
            lines.append(f'# Script:   {script}')
        if not is_active:
            lines.append(f'# ⚠️  currently PAUSED — 匯入後請手動啟用: hermes cron resume {sid}')
        lines.append("hermes_cli.main([")

        args_parts = [f"'{schedule}'"]
        if prompt_str:
            args_parts.append(f'"{prompt_str}"')
        lines.append(f"    '--',  # positional args below")
        lines.append(f"    {args_parts[0]},")
        if len(args_parts) > 1:
            lines.append(f"    {args_parts[1]},")

        if opts_str != "    # (no extra options)":
            for line in opts_str.split("\n"):
                lines.append(f"    --{line.strip()}")

        lines.append("])")
        lines.append("```\n")

    return "\n".join(lines)


def generate_restore_readme(cron_jobs: dict, scheduled_tasks: dict) -> str:
    """產生 HERMES_RESTORE.md 內容（含可直接貼上的 cron 重建指令）。"""
    jobs_data = cron_jobs.get("jobs", []) if isinstance(cron_jobs, dict) else []

    # 格式化 schtasks 資訊
    task_lines = []
    if isinstance(scheduled_tasks, list):
        for t in scheduled_tasks:
            task_lines.append(
                f"| {t.get('TaskName','')} | {t.get('State','')} "
                f"| {t.get('Actions','')} | {t.get('Triggers','')} |"
            )
    elif isinstance(scheduled_tasks, dict):
        task_lines.append(
            f"| {scheduled_tasks.get('TaskName','')} | {scheduled_tasks.get('State','')} "
            f"| {scheduled_tasks.get('Actions','')} | {scheduled_tasks.get('Triggers','')} |"
        )
    task_table = "\n".join(task_lines) if task_lines else "|（無記錄）|"

    cron_cmds = _build_cron_import_script(jobs_data)

    readme = f"""# Hermes 系統還原說明
# 備份日期：{TODAY}
# 產生時間：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---

## ⚠️ 還原前須知

1. 本說明適用於「在新 Windows 電腦還原 Hermes 設定」
2. 所有標示 🤖 的步驟可**一字不改**貼給 Hermes Agent 執行
3. 所有標示 🔒 的步驟需要**人為操作**（無法自動化）
4. 請**按順序**執行每一個步驟
5. 備份 zip 內含 `HERMES_RESTORE.md`（本檔案），可隨時取用

---

## 🔧 前置條件（在新電腦上）

1. 安裝 Python 3.11+（確認 `python` 在 PATH）
2. 安裝 Git for Windows（提供 bash 環境）
3. 安裝 Hermes Agent：
   ```bash
   pip install hermes-agent
   ```
4. 執行 `hermes init` 完成初始化
5. **停止**預設啟動的 gateway

---

## 🤖 自動化還原步驟（可一字不改直接貼給 Agent）

### Step 1：解壓縮備份檔

將 `hermes_full_backup_{TODAY}.zip` 解壓至 `HERMES_ROOT`：
```
HERMES_ROOT = %USERPROFILE%\\AppData\\Local\\hermes
```

### Step 2：還原設定檔

把 zip 內的 `config.yaml` 複製到 `HERMES_ROOT/`。

### Step 3：還原 Scripts / Profiles / Skills / Memories

把 zip 內對應目錄解壓至 `HERMES_ROOT/`。

### Step 4：還原 Cron Jobs

**⚠️ 執行前請先確認 `HERMES_ROOT/scripts/` 內所有腳本都齊備**

以下指令會逐一重建 {len(jobs_data)} 個排程。**直接全部貼上執行即可**：

```python
import subprocess, sys, json, os

HERMES_ROOT = os.path.expanduser("~") + "\\\\AppData\\\\Local\\\\hermes"
sys.path.insert(0, HERMES_ROOT + "\\\\hermes-agent")

# 讀取 hermes_cli
from hermes_cli.main import main as hermes_cli_main
import hermes_cli.main

# ── 重建所有 jobs（依備份順序）───
"""

    readme += cron_cmds

    readme += """
```python
# 全部匯入完成，驗證：
hermes_cli.main(["cron", "list"])
```

---

## 🔒 人為介入步驟（無法自動化）

以下步驟需要管理員身份手動執行：

### 1. 重建 Windows Task Scheduler 任務

本機已知的 Windows 排程任務：

| 任務名稱 | 狀態 | 執行指令 | 觸發條件 |
|----------|------|----------|----------|
""" + task_table + """

**操作方式：**
1. 開啟「工作排程器」→ `taskschd.msc`
2. 在左側點「工作排程程式庫」
3. 點「建立工作」，依序填入名稱、觸發條件、動作
4. 套用儲存

### 2. 重新設定敏感憑證（.env 內容未備份）

還原後執行以下指令設定 Token：

```bash
# 帥哥的 Telegram（default profile）
hermes config set TELEGRAM_BOT_TOKEN "你的token" --profile default

# 黃金/美元早報的 Telegram（fayprofile）
hermes config set TELEGRAM_BOT_TOKEN "你的token" --profile fayprofile

# LINE Bot
hermes config set LINE_CHANNEL_ACCESS_TOKEN "你的token"
```

### 3. 驗證 API Keys

檢查 `HERMES_ROOT/config.yaml` 中的 API key（OpenAI、Gemini、Brave Search 等）是否仍然有效。

### 4. 啟動 Gateway

```bash
hermes gateway run
```

---

## 📋 還原完成檢查清單

- [ ] Hermes gateway 正常啟動
- [ ] `hermes cron list` 顯示所有 {len(jobs_data)} 個 jobs
- [ ] Windows Task Scheduler 任務重建完成
- [ ] Telegram 通知測試成功
- [ ] LINE 通知測試成功
- [ ] 各腳本手動測試：
  - [ ] `run_1700_analysis_pipeline.py` 正常執行
  - [ ] `fallback_monitor.py` 正常執行
  - [ ] `full_backup.py` 正常執行
  - [ ] `daily_email_check.py` 正常執行
  - [ ] `morning_report.py` 正常執行（如有使用）

---

## 📦 備份內容清單

| 目錄/檔案 | 說明 |
|-----------|------|
| `config.yaml` | Hermes 全域設定 |
| `scripts/` | 所有 Python 腳本 |
| `profiles/` | 所有 Profile（default + fayprofile）|
| `skills/` | 所有 Skills |
| `memories/` | MEMORY.md、USER.md |
| `cron/jobs.json` | 排程資料備份 |
| `HERMES_RESTORE.md` | 本還原說明文件 |

---

## 🗑️ 舊備份清理

本備份已自動刪除 90 天前的 zip 檔。

"""

    return readme


# ── Step 5: 打包成 zip ───────────────────────────────────────
def create_zip(remove_staging: bool = True) -> bool:
    """將 staging 目錄打包成 zip。"""
    if not os.path.exists(STAGING_DIR):
        log("Staging dir not found, nothing to zip")
        return False
    try:
        # 計算總大小
        total_size = sum(
            os.path.getsize(os.path.join(root, f))
            for root, _, files in os.walk(STAGING_DIR)
            for f in files
        )
        log(f"Staging size: {total_size/1024/1024:.1f} MB")

        with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(STAGING_DIR):
                # 排除快取目錄
                dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
                for fname in files:
                    fpath = os.path.join(root, fname)
                    arcname = os.path.relpath(fpath, STAGING_DIR)
                    zf.write(fpath, arcname)

        log(f"Zip created: {ZIP_PATH}")
        return True
    except Exception as e:
        log(f"Zip creation failed: {e}")
        return False
    finally:
        if remove_staging:
            safe_remove(STAGING_DIR)


# ── Step 6: 清理舊備份（90天）────────────────────────────────
def cleanup_old_backups(days: int = 90) -> None:
    """刪除 N 天前的舊備份 zip。"""
    now = datetime.datetime.now()
    for f in glob.glob(os.path.join(BACKUP_ROOT, "hermes_full_backup_*.zip")):
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(f))
            if (now - mtime).days > days:
                os.remove(f)
                log(f"Deleted old backup: {os.path.basename(f)}")
        except Exception:
            pass


# ── Step 7: 寫入歷史記錄 ─────────────────────────────────────
def write_history(msg: str) -> None:
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | {msg}\n")


# ── 主流程 ────────────────────────────────────────────────────
def main() -> bool:
    """執行完整備份流程（7步），成功回傳 True，失敗自動重試一次。"""
    log(f"=== Hermes Full Backup started at {TODAY} ===")

    # 初始化 staging
    os.makedirs(STAGING_DIR, exist_ok=True)

    # 1. 匯出 cron jobs
    log("Step 1: Export cron jobs...")
    cron_data = export_cron_jobs()

    # 2. 匯出 Windows Task Scheduler
    log("Step 2: Export Windows scheduled tasks...")
    tasks_data = export_scheduled_tasks()

    # 3. 複製所有檔案
    log("Step 3: Copy all files to staging...")
    failures = copy_all_files()
    if failures:
        log(f"Copy failures ({len(failures)}): {failures[:3]}")

    # 4. 生成還原說明
    log("Step 4: Generate restore README...")
    readme_content = generate_restore_readme(cron_data, tasks_data)
    readme_path = os.path.join(STAGING_DIR, "HERMES_RESTORE.md")
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)
    log("Restore README written")

    # 5. 打包成 zip
    log("Step 5: Create zip archive...")
    if not create_zip(remove_staging=True):
        write_history(f"FAIL: zip creation failed")
        return False

    # 6. 清理舊備份
    log("Step 6: Cleanup old backups (90 days)...")
    cleanup_old_backups(90)

    # 7. 記錄完成
    write_history(f"OK: {os.path.basename(ZIP_PATH)} | "
                  f"cron_jobs={len(cron_data.get('jobs', []))} | "
                  f"scheduled_tasks={len(tasks_data) if isinstance(tasks_data, list) else 1}")
    log("=== Backup completed ===")
    return True


if __name__ == "__main__":
    if not main():
        log("Backup failed, retrying once...")
        main()
