#!/bin/bash
# NBR KPI dashboard: the read-only GHL read on PJ's Mac, every 6 hours, then publish.
# Updates are published BY 2:00 AM, 8:00 AM, 2:00 PM and 8:00 PM New York time (config.json → schedule). For each update the
# read window opens 45 min before and closes 15 min before (e.g. 1:15–1:45 AM ET). launchd (scripts/com.nbr.kpi.daily.plist)
# checks every 10 min inside the windows and opens scripts/mac_daily.command in Terminal; each start makes ONE try, so the
# 4 starts per window are the retries. A start after the window (launchd runs a missed start once when the Mac wakes) is a
# catch-up for that update, up to 3 tries. Once an update's read is published, later starts for it exit at once.
# The 8:00 AM update makes the daily report (scripts/pull.py). Run by hand: scripts/mac_daily.sh --now (up to 3 tries).
#
# What it does (read-only, NBR only):
#   1. starts scripts/receive.py on 127.0.0.1 (this Mac only) with a one-time secret path
#   2. runs Claude Code headless with Claude in Chrome (claude -p --chrome) and the fixed prompt in
#      scripts/mac_daily_prompt.md: open the NBR GHL Email Services page, run scripts/ghl_read.js, close the tab.
#      Claude may use only the Chrome tab/navigate/JavaScript tools; Bash, file edits and web fetches are not allowed.
#   3. checks and merges the read (scripts/ui_update.py), then ./refresh.sh rebuilds, privacy-scans and publishes.
# Needs: Mac awake and logged in, Chrome open with the Claude extension and GHL logged in (Chrome profile "WUW"), claude logged in.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p data/raw
LOG=data/raw/mac_daily.log
TODAY=$(TZ=America/New_York date +%F)
HM=$(TZ=America/New_York date +%H%M)
NOW=$((10#${HM:0:2} * 60 + 10#${HM:2:2}))          # minutes after midnight, New York time
# which update is this for? the latest update time U (2 AM, 8 AM, 2 PM, 8 PM ET) whose window has opened (U - 45 min)
U=""; SLOT_DAY=$TODAY
for T in 1200 840 480 120; do [ $NOW -ge $((T - 45)) ] && { U=$T; break; }; done
[ -z "$U" ] && { U=1200; SLOT_DAY=$(TZ=America/New_York date -v-1d +%F); }
SLOT="${SLOT_DAY}_$(printf %02d $((U / 60)))00"
IN_WINDOW=0
[ "$SLOT_DAY" = "$TODAY" ] && [ $NOW -ge $((U - 45)) ] && [ $NOW -le $((U - 15)) ] && IN_WINDOW=1
DONE="data/raw/.done_$SLOT"
log() { echo "$(TZ=America/New_York date '+%F %H:%M:%S ET') $*" >> "$LOG"; }
notify() { osascript -e "display notification \"$1\" with title \"NBR KPI dashboard\"" >/dev/null 2>&1 || true; }

# Wait for the network. When the lid is closed, launchd runs missed starts in "dark wakes": a few seconds awake, no network,
# then back to sleep (Dec 15: every try failed with ENOTFOUND). Check that GHL and Claude's API resolve; if not, wait.
# `sleep` doesn't count time the Mac is asleep, so up to 10 min of AWAKE time: a start made in a dark wake waits through the
# night and goes on when the Mac really wakes. Back more than 30 min late: it starts over, so it reads for the update that
# is due now. Still no network after 10 min awake: it exits WITHOUT using a catch-up try; the next start tries again. Read-only: it only looks up two host names.
net_ok() { python3 -I -c 'import socket,sys
try:
    [socket.getaddrinfo(h, 443) for h in ("app.gohighlevel.com", "api.anthropic.com")]
except OSError:
    sys.exit(1)' >/dev/null 2>&1; }
[ "${1:-}" != "--now" ] && [ -f "$DONE" ] && { log "skip: update $SLOT already read"; exit 0; }
T0=$(date +%s)
if ! net_ok; then
  log "waiting for the network (Mac asleep or just woke; update $SLOT)"
  for _ in $(seq 1 60); do sleep 10; net_ok && break; done
  if ! net_ok; then log "skip: no network after 10 min awake (update $SLOT); not counted as a try"; exit 0; fi
  if [ $(( $(date +%s) - T0 )) -gt 1800 ]; then
    log "network back $(( ($(date +%s) - T0) / 60 )) min later (the Mac slept): starting over with the current time"
    exec "$0" "$@"   # works out the update again (catch-up rules as usual); the network is up now, so no second wait
  fi
  log "network back after $(( ($(date +%s) - T0) )) s"
fi

TRIES=1
if [ "${1:-}" = "--now" ]; then
  TRIES=3
else
  [ -f "$DONE" ] && { log "skip: update $SLOT already read"; exit 0; }
  if [ $IN_WINDOW = 0 ]; then
    CU="data/raw/.catchup_$SLOT"; c=$(cat "$CU" 2>/dev/null || echo 0)
    [ "$c" -ge 3 ] && { log "skip: update $SLOT missed, 3 catch-up tries used"; exit 0; }
    echo $((c + 1)) > "$CU"
    log "catch-up for update $SLOT (try $((c + 1)) of 3; the Mac was asleep or the window's tries failed)"
  fi
fi
# one read at a time (a start 10 min later must not overlap a read still running)
# The lock holds the running start's process ID. It is stale only if that process has ended (the old rule, "older than
# 14 min", counted time asleep, so on Dec 15 a second start took over a read that was still running: port 8765 clash).
LOCK=data/raw/.lock
if ! mkdir "$LOCK" 2>/dev/null; then
  LP=$(cat "$LOCK/pid" 2>/dev/null)
  if [ -n "$LP" ] && kill -0 "$LP" 2>/dev/null; then log "skip: another read is running (process $LP)"; exit 0; fi
  if [ -z "$LP" ] && [ -z "$(find "$LOCK" -maxdepth 0 -mmin +14 2>/dev/null)" ]; then log "skip: another read is running"; exit 0; fi
  rm -rf "$LOCK"; mkdir "$LOCK" || { log "skip: another read is running"; exit 0; }
fi
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT
log "start (ET $HM, update $SLOT)"
RUN_T0=$(date +%s)
# Keep the Mac awake while this read runs (Dec 16: the Mac slept partway through reads, so Chrome lost its connection).
# -i stops idle sleep, -s stops system sleep on power; -w ends it when this script ends. It can't stop sleep when the lid
# is closed on battery: that needs the Mac on power with the lid open.
caffeinate -i -s -w $$ >/dev/null 2>&1 &
# did the Mac sleep since this run started? (pmset's log, local clock; read-only)
slept_since() { pmset -g log 2>/dev/null | python3 -I -c 'import sys, datetime
t0 = int(sys.argv[1])
for l in sys.stdin:
    p = l.split()
    if len(p) > 3 and p[3] in ("Sleep", "DarkWake"):
        try: t = datetime.datetime.strptime(" ".join(p[:3]), "%Y-%m-%d %H:%M:%S %z").timestamp()
        except ValueError: continue
        if t >= t0: sys.exit(0)
sys.exit(1)' "$1"; }

# Claude login. Normally claude -p uses the login saved in the Keychain ("Claude Code-credentials"), which an interactive
# claude session refreshes. If that login expires while no session runs, headless runs fail with "OAuth session expired".
# Optional, never expires for a year: a long-lived token from `claude setup-token`, saved by PJ in the Keychain as
# "nbr-kpi-claude-token" (see README). Used only if present; never printed or written to a file.
if TOKEN=$(security find-generic-password -s nbr-kpi-claude-token -w 2>/dev/null) && [ -n "$TOKEN" ]; then export CLAUDE_CODE_OAUTH_TOKEN="$TOKEN"; fi
unset TOKEN

PORT=8765
OUT="data/raw/ghl_read_${TODAY}_${HM}.txt"
ALLOWED="mcp__claude-in-chrome__tabs_context_mcp mcp__claude-in-chrome__tabs_create_mcp mcp__claude-in-chrome__navigate mcp__claude-in-chrome__javascript_tool mcp__claude-in-chrome__tabs_close_mcp"
DENIED="Bash Edit Write NotebookEdit WebFetch WebSearch mcp__claude-in-chrome__computer mcp__claude-in-chrome__form_input mcp__claude-in-chrome__file_upload mcp__claude-in-chrome__browser_batch"
for TRY in $(seq 1 $TRIES); do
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
  if tail -n 30 "$LOG" | grep -q "Failed to authenticate"; then
    log "LOGIN EXPIRED: claude can't log in. Fix: open Terminal and run: claude   (then /login if it asks). See README."
    notify "Claude login expired: open Terminal, run claude (then /login). The GHL read can't run until then."
    break
  fi
  [ $TRY -lt $TRIES ] && sleep 120
done

if [ ! -s "$OUT" ]; then
  log "FAILED: no GHL read received for update $SLOT (Chrome closed, extension not connected, GHL or claude logged out, or Mac asleep). The next start retries; the page keeps the last numbers."
  notify "GHL read failed (update $SLOT). The next start retries; the page flags late numbers."
  # why, from this start's lines in the log, for the page's "Update is late" line (published alone, no numbers)
  T=$(awk -v s="start (ET $HM, update $SLOT)" 'index($0,s){f=1;print;next} f&&/ start \(ET /{exit} f' "$LOG")
  WHY="no GHL read arrived"
  echo "$T" | grep -q "ENOTFOUND\|Can't reach the API" && WHY="the Mac had no network"
  echo "$T" | grep -q "extension isn't connected\|tabs_context_mcp failed" && WHY="Chrome or the Claude extension wasn't running"
  echo "$T" | grep -q "is not on screen\|the URL is not the NBR location" && WHY="the GHL page didn't load (or showed another account)"
  echo "$T" | grep -q "not logged in to GHL" && WHY="GHL was logged out in Chrome"
  echo "$T" | grep -q "timed out\|still running" && WHY="the GHL read timed out"
  echo "$T" | grep -q "Failed to authenticate\|LOGIN EXPIRED" && WHY="Claude's login on the Mac expired"
  if [ "$WHY" != "Claude's login on the Mac expired" ] && slept_since "$RUN_T0"; then
    WHY="the Mac was asleep (plug it in and keep the lid open during read times)"; log "the Mac slept during this run (pmset log)"
  fi
  log "reason for the page: $WHY"
  scripts/publish_status.sh "$SLOT" "$WHY" >> "$LOG" 2>&1 || true
  exit 1
fi
if python3 -I scripts/ui_update.py "$OUT" >> "$LOG" 2>&1 && ./refresh.sh >> "$LOG" 2>&1; then
  touch "$DONE"
  log "done: update $SLOT read, merged and published"
else
  log "FAILED: the read could not be merged or published (see above). Page keeps the last numbers."
  notify "Daily GHL read could not be published. See data/raw/mac_daily.log"
  exit 1
fi
