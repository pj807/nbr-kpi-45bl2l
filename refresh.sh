#!/bin/bash
# Publish from the Mac: rebuild the page from ui.json (+ the GHL API if the Keychain has the token), privacy check, publish.
#   ./refresh.sh            rebuild + publish
#   ./refresh.sh --ui FILE  first merge a GHL read (data/raw/ghl_read_*.txt from scripts/ghl_read.js), then rebuild + publish
# The daily run (scripts/mac_daily.sh) calls this after its read.
# The working copy in iCloud has no .git: this script publishes from a temporary clone (never inside iCloud).
set -euo pipefail
cd "$(dirname "$0")"
REPO="https://github.com/pj807/nbr-kpi-45bl2l.git"

if [ "${1:-}" = "--ui" ]; then
  echo "0/4 Merging the GHL read into ui.json…"
  python3 -I scripts/ui_update.py "$2"
fi

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
echo "1/4 Getting the latest published version…"
git clone -q --depth 1 "$REPO" "$TMP/site"
# start from the published data.json: it carries the Action's last API read (the Mac has no token)
cp "$TMP/site/data.json" data.json 2>/dev/null || true
# and the published sending-pauses history (the Action may have added rows since)
cp "$TMP/site/history.json" history.json 2>/dev/null || true
# and the published campaigns page data (keeps today's fixed report and past campaigns if the Action made them)
cp "$TMP/site/campaigns.json" campaigns.json 2>/dev/null || true
# and the published daily totals (kept for good); pull.py merges them with this Mac's copy, so no day is ever lost
mkdir -p data/raw; cp "$TMP/site/daily.json" data/raw/daily_published.json 2>/dev/null || rm -f data/raw/daily_published.json

echo "2/4 Building the page data (read-only, NBR location)…"
python3 -I scripts/pull.py
python3 -I scripts/campaigns_build.py      # Campaigns page (campaigns.html): no GHL calls, re-arranges the read

echo "3/4 Privacy check…"
FILES="index.html details.html campaigns.html campaigns.json data.json history.json daily.json report.txt config.json ui.json README.md robots.txt .nojekyll .gitignore refresh.sh scripts/pull.py scripts/campaigns_build.py scripts/daily_store.py scripts/privacy_scan.py scripts/ui_update.py scripts/plan_update.py scripts/api_probe.py scripts/ghl_read.js scripts/receive.py scripts/mac_daily.sh scripts/mac_daily.command scripts/mac_daily_prompt.md scripts/publish_status.sh .github/workflows/daily-refresh.yml .github/workflows/api-test.yml"
python3 -I scripts/privacy_scan.py $FILES
for f in $FILES; do mkdir -p "$TMP/site/$(dirname "$f")"; cp "$f" "$TMP/site/$f"; done

echo "4/4 Publishing…"
cd "$TMP/site"
git add -A
python3 -I scripts/privacy_scan.py            # scans exactly what is staged
if git diff --cached --quiet; then echo "No changes."; exit 0; fi
git -c user.name="nbr-kpi-mac" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -q -m "Update from Mac $(date '+%Y-%m-%d %H:%M')"
# retry the push: a brief network drop (Dec 16, 8:30 AM ET: "Connection reset by peer") shouldn't lose the publish
ok=0; for i in 1 2 3; do git push -q && { ok=1; break; }; [ $i -lt 3 ] && { echo "Push failed (try $i of 3); retrying in 30 s…"; sleep 30; }; done
[ $ok = 1 ] || { echo "Push failed 3 times: not published."; exit 1; }
echo "Done. The live page updates within about a minute."
