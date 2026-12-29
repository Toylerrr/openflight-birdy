#!/bin/bash
# Runs the Birdy putting page by hand and keeps it running. install-admin.sh sets up starting at power-on instead.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec 9>/tmp/birdy-page.lock; flock -n 9 || exit 0          # already running
while :; do
  [ -f ui.log ] && [ "$(stat -c %s ui.log)" -gt 2000000 ] && mv ui.log ui.log.old
  echo "== start $(date '+%F %T')" >> ui.log
  python3 -u setup_ui.py >> ui.log 2>&1 9>&-
  sleep 3
done
