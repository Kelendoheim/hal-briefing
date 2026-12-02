#!/usr/bin/env bash
set -euo pipefail
cd /root/hermes-workspace
python3 /root/hermes-workspace/scripts/daily_news_briefing.py
python3 /root/hermes-workspace/scripts/build_briefing_dashboard.py
