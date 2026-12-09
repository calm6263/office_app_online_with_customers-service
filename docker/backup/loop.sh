#!/bin/sh
# Runs backup.sh once a day at BACKUP_HOUR (UTC); logs only the result line.
set -u
while true; do
    sh /backup.sh || echo "backup FAILED $(date -u +%FT%TZ)"
    now=$(date -u +%s); target=$(date -u -d "tomorrow ${BACKUP_HOUR:-01}:30" +%s 2>/dev/null || echo $((now + 86400)))
    sleep $((target - now))
done
