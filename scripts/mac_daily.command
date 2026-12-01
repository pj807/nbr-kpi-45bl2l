#!/bin/bash
# Opened by launchd in Terminal (Terminal already has access to the iCloud NBR folder; launchd itself doesn't).
"$(dirname "$0")/mac_daily.sh" "$@"
code=$?
# close this Terminal window when done
osascript -e 'tell application "Terminal" to close (every window whose name contains "mac_daily.command")' >/dev/null 2>&1 &
exit $code
