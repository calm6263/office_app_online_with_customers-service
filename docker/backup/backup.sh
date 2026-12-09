#!/bin/sh
# Nightly backup: full database dump (as the owner, so row-level security cannot hide rows) + customer documents.
# Encrypted with BACKUP_PASSPHRASE (AES-256 via gpg). Without the passphrase the backup is REFUSED
# (customer documents must never sit on disk in clear) unless BACKUP_ALLOW_PLAINTEXT=1 is set on purpose.
# Keeps the last BACKUP_KEEP_DAYS days.
set -eu
umask 077
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${PGDATABASE:?}"
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ "${BACKUP_ALLOW_PLAINTEXT:-0}" != "1" ]; then
    echo "backup refused: BACKUP_PASSPHRASE is not set" >&2
    exit 1
fi
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT=/backups/$STAMP
mkdir -p "$OUT"
# any failure removes the half-written folder (it may hold an unencrypted dump)
trap 'status=$?; if [ "$status" -ne 0 ]; then rm -rf "$OUT"; echo "backup FAILED: $STAMP" >&2; fi' EXIT
pg_dump --format=custom --no-owner --file="$OUT/database.dump" "$PGDATABASE"
tar -C /data -czf "$OUT/uploads.tar.gz" uploads
( cd "$OUT" && sha256sum database.dump uploads.tar.gz > SHA256SUMS )
if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    for f in database.dump uploads.tar.gz; do
        gpg --batch --yes --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" \
            --symmetric --cipher-algo AES256 -o "$OUT/$f.gpg" "$OUT/$f"
        rm "$OUT/$f"
    done
fi
test -s "$OUT/SHA256SUMS"
find /backups -mindepth 1 -maxdepth 1 -type d -mtime "+${BACKUP_KEEP_DAYS:-14}" -exec rm -rf {} +
echo "backup ok: $STAMP"
