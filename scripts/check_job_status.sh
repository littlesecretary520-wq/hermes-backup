#!/bin/bash
# Check all cron job output files for errors (no_agent watchdog pattern)
# Run from: ~/AppData/Local/hermes/scripts/check_job_status.sh

OUTPUT_DIR="$HOME/AppData/Local/hermes/cron/output"
TODAY=$(date +%Y-%m-%d)

failed=""
for job_dir in "$OUTPUT_DIR"/*/; do
  [ -d "$job_dir" ] || continue
  job_id=$(basename "$job_dir")

  # Get most recent file
  latest=$(ls -t "$job_dir" | head -1)
  [ -z "$latest" ] && continue

  # Only check today's files
  file_date=$(echo "$latest" | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}')
  if [ "$file_date" != "$TODAY" ]; then
    continue
  fi

  # Real failure patterns
  if grep -qE "^# Cron Job:.*(FAILED|ERROR)|^## Error|RuntimeError:" "$job_dir$latest" 2>/dev/null; then
    failed="$failed $job_id"
    echo "[FAIL] $job_id ($latest)"
  fi
done

if [ -n "$failed" ]; then
  echo "FAILED_JOBS:$failed"
  exit 1
else
  echo "ALL_JOBS_OK"
  exit 0
fi