#!/bin/zsh

while pgrep -f "archive_year_workflow.py --mode reload --years 2023" >/dev/null 2>&1; do
  sleep 30
done

.venv/bin/python -u archive_year_workflow.py --mode backfill --years 2023 2022 2021 2020 --sample-limit 4 > workflow_post_2023.log 2>&1
