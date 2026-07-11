#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
create_stock_picker_cron.py
建立 08:35 選股推薦 cron job。
"""
import subprocess
import sys
from pathlib import Path

PROMPT_PATH = Path(r"C:/Users/Claw/AppData/Local/hermes/scripts/prompts/stock_picker_prompt.txt")
HERMES_CLI = "hermes"

prompt = PROMPT_PATH.read_text(encoding="utf-8")

# schedule 跟 prompt 是 positional
# --skill 可重複
cmd = [
    HERMES_CLI, "cron", "create",
    "--name", "weekday_stock_picker_recommend",
    "--deliver", "line:C82a8222c4a4d0c4f58d045d5aad6571d",
    "--skill", "terminal",
    "35 8 * * 1-5",  # schedule
    prompt,  # prompt
]
print(f"=== 執行 hermes cron create ===")
print(f"schedule: 35 8 * * 1-5")
print(f"deliver:  line:C82a8222c4a4d0c4f58d045d5aad6571d")
print(f"name:     weekday_stock_picker_recommend")
print(f"skills:   terminal")
print(f"prompt:   {len(prompt)} 字元")
print()
result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
print(f"exit code: {result.returncode}")
print("=== STDOUT ===")
print(result.stdout)
if result.stderr:
    print("=== STDERR ===")
    print(result.stderr)
sys.exit(result.returncode)
