#!/bin/bash
# NBR KPI dashboard: the daily read-only GHL read on PJ's Mac, then publish.
# Started by launchd (scripts/com.nbr.kpi.daily.plist, through scripts/mac_daily.command in Terminal) several times each evening Manila time; the first start
# at or after 6:25 AM ET does the read, later starts that day exit at once. Run by hand: scripts/mac_daily.sh --now
#
# What it does (read-only, NBR only):
#   1. starts scripts/receive.py on 127.0.0.1 (this Mac only) with a one-time secret path
#   2. runs Claude Code headless with Claude in Chrome (claude -p --chrome) and the fixed prompt in
#      scripts/mac_daily_prompt.md: open the NBR GHL Email Services page, run scripts/ghl_read.js, close the tab.
#      Claude may use only the Chrome tab/navigate/JavaScript tools; Bash, file edits and web fetches are not allowed.
#   3. checks and merges the read (scripts/ui_update.py), then ./refresh.sh rebuilds, privacy-scans and publishes.
# Needs: Mac awake and logged in, Chrome open with the Claude extension and GHL logged in (Chrome profile "WUW").
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p data/raw
LOG=data/raw/mac_daily.log
TODAY=$(TZ=America/New_York date +%F)
HM=$(TZ=America/New_York date +%H%M)
DONE="data/raw/.done_$TODAY"
log() { echo "$(TZ=America/New_York date '+%F %H:%M:%S ET') $*" >> "$LOG"; }
notify() { osascript -e "display notification \"$1\" with title \"NBR KPI dashboard\"" >/dev/null 2>&1 || true; }

if [ "${1:-}" != "--now" ]; then
  [ -f "$DONE" ] && { log "skip: already read today"; exit 0; }
  [ $((10#$HM)) -lt 625 ] && { log "skip: before 6:25 AM ET"; exit 0; }
fi
log "start (ET $HM)"

PORT=8765
SECRET=$(python3 -c 'import secrets;print(secrets.token_hex(8))')
OUT="data/raw/ghl_read_${TODAY}_${HM}.txt"
python3 -I scripts/receive.py "$PORT" "$SECRET" "$OUT" 900 >> "$LOG" 2>&1 &
RPID=$!
sleep 1
PROMPT=$(sed "s#{{SINK}}#http://127.0.0.1:$PORT/nbr-kpi/$SECRET#" scripts/mac_daily_prompt.md)

ALLOWED="mcp__claude-in-chrome__tabs_context_mcp mcp__claude-in-chrome__tabs_create_mcp mcp__claude-in-chrome__navigate mcp__claude-in-chrome__javascript_tool mcp__claude-in-chrome__tabs_close_mcp"
DENIED="Bash Edit Write NotebookEdit WebFetch WebSearch mcp__claude-in-chrome__computer mcp__claude-in-chrome__form_input mcp__claude-in-chrome__file_upload mcp__claude-in-chrome__browser_batch"
( printf '%s\n' "$PROMPT" | claude -p --chrome --allowedTools $ALLOWED --disallowedTools $DENIED >> "$LOG" 2>&1 ) &
CPID=$!
for _ in $(seq 1 120); do kill -0 $CPID 2>/dev/null || break; sleep 5; done   # at most 10 minutes
kill $CPID 2>/dev/null
wait $RPID 2>/dev/null; kill $RPID 2>/dev/null

if [ ! -s "$OUT" ]; then
  log "FAILED: no GHL read received (Chrome closed, extension not connected, GHL logged out, or Mac asleep). Page keeps the last numbers."
  notify "Daily GHL read failed. The page keeps the last numbers and turns amber after 26 hours."
  exit 1
fi
if python3 -I scripts/ui_update.py "$OUT" >> "$LOG" 2>&1 && ./refresh.sh >> "$LOG" 2>&1; then
  touch "$DONE"
  log "done: read saved, merged and published"
else
  log "FAILED: the read could not be merged or published (see above). Page keeps the last numbers."
  notify "Daily GHL read could not be published. See data/raw/mac_daily.log"
  exit 1
fi
