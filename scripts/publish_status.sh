#!/bin/bash
# Publish ONLY status.json: why the last Mac read failed, so the Campaigns page's "Update is late" line can say why.
# Called by scripts/mac_daily.sh when a read fails. Touches no numbers (the page keeps the last good ones).
# Best effort: if there's no network, it just doesn't publish. Usage: scripts/publish_status.sh <update slot> <reason text>
set -uo pipefail
cd "$(dirname "$0")/.."
REPO="https://github.com/pj807/nbr-kpi-45bl2l.git"
SLOT="$1"; REASON="$2"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
git clone -q --depth 1 "$REPO" "$TMP/site" || exit 0
python3 -I - "$TMP/site/status.json" "$SLOT" "$REASON" <<'PY'
import json, sys
from datetime import datetime, timezone
json.dump({"_note": "Why the last Mac read failed (scripts/mac_daily.sh). Older than the latest read = already fixed.",
           "at": datetime.now(timezone.utc).isoformat(), "slot": sys.argv[2], "reason": sys.argv[3][:160]},
          open(sys.argv[1], "w"), indent=1)
PY
cd "$TMP/site"
git add status.json
python3 -I scripts/privacy_scan.py status.json || exit 0
git diff --cached --quiet && exit 0
git -c user.name="nbr-kpi-mac" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -q -m "Mac read failed: $SLOT" || exit 0
for i in 1 2 3; do git push -q && exit 0; [ $i -lt 3 ] && sleep 30; done   # retry: brief network drops (Dec 16)
exit 0
