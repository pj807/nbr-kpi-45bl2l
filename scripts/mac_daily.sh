#!/bin/bash
# NBR KPI dashboard: the read-only GHL read on PJ's Mac, 3 times a day, then publish.
# Started by launchd (scripts/com.nbr.kpi.daily.plist, through scripts/mac_daily.command in Terminal). Three read slots a day,
# 6:25 AM, 12:25 PM and 6:25 PM ET: the first start in a slot does the read (up to 3 tries, 2 minutes apart); later starts in the
# same slot exit at once (they are retries if the Mac was asleep or Chrome was closed). Run by hand: scripts/mac_daily.sh --now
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
# which read slot are we in? (before 6:25 AM ET = yesterday evening's slot)
H=$((10#$HM))
if   [ $H -ge 1825 ]; then SLOT="${TODAY}_pm"
elif [ $H -ge 1225 ]; then SLOT="${TODAY}_noon"
elif [ $H -ge 625 ];  then SLOT="${TODAY}_am"
else SLOT="$(TZ=America/New_York date -v-1d +%F)_pm"; fi
DONE="data/raw/.done_$SLOT"
log() { echo "$(TZ=America/New_York date '+%F %H:%M:%S ET') $*" >> "$LOG"; }
notify() { osascript -e "display notification \"$1\" with title \"NBR KPI dashboard\"" >/dev/null 2>&1 || true; }

if [ "${1:-}" != "--now" ]; then
  [ -f "$DONE" ] && { log "skip: slot $SLOT already read"; exit 0; }
fi
log "start (ET $HM)"

PORT=8765
OUT="data/raw/ghl_read_${TODAY}_${HM}.txt"
ALLOWED="mcp__claude-in-chrome__tabs_context_mcp mcp__claude-in-chrome__tabs_create_mcp mcp__claude-in-chrome__navigate mcp__claude-in-chrome__javascript_tool mcp__claude-in-chrome__tabs_close_mcp"
DENIED="Bash Edit Write NotebookEdit WebFetch WebSearch mcp__claude-in-chrome__computer mcp__claude-in-chrome__form_input mcp__claude-in-chrome__file_upload mcp__claude-in-chrome__browser_batch"
for TRY in 1 2 3; do
  SECRET=$(python3 -c 'import secrets;print(secrets.token_hex(8))')
  python3 -I scripts/receive.py "$PORT" "$SECRET" "$OUT" 900 >> "$LOG" 2>&1 &
  RPID=$!
  sleep 1
  PROMPT=$(sed "s#{{SINK}}#http://127.0.0.1:$PORT/nbr-kpi/$SECRET#" scripts/mac_daily_prompt.md)
  ( printf '%s\n' "$PROMPT" | claude -p --chrome --allowedTools $ALLOWED --disallowedTools $DENIED >> "$LOG" 2>&1 ) &
  CPID=$!
  for _ in $(seq 1 120); do kill -0 $CPID 2>/dev/null || break; sleep 5; done   # at most 10 minutes
  kill $CPID 2>/dev/null
  kill $RPID 2>/dev/null; wait $RPID 2>/dev/null
  [ -s "$OUT" ] && break
  log "try $TRY: no GHL read received"
  [ $TRY -lt 3 ] && sleep 120
done

if [ ! -s "$OUT" ]; then
  log "FAILED: no GHL read received (Chrome closed, extension not connected, GHL logged out, or Mac asleep). Page keeps the last numbers."
  notify "GHL read failed after 3 tries. The page keeps the last numbers and flags them when they are late."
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
