#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="/root/hermes-workspace"
BRIEFING_SCRIPT="$WORKSPACE/scripts/run_briefing_stack.sh"
BRIEFING_FILE="$WORKSPACE/briefings/daily-briefing-latest.md"
TARGET="telegram:6394461319"

send_message() {
  local body="$1"
  hermes send --to "$TARGET" --quiet "$body"
}

if ! bash "$BRIEFING_SCRIPT"; then
  send_message "Daily briefing generation failed. Likely source or fetch limitation in the local pipeline."
  exit 1
fi

if [[ ! -s "$BRIEFING_FILE" ]]; then
  send_message "Daily briefing generation finished, but the latest briefing file was missing or empty."
  exit 1
fi

hermes send --to "$TARGET" --file "$BRIEFING_FILE" --quiet
