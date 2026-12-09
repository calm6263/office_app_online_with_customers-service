#!/bin/sh
# Restore a backup folder into TARGET_DB (created fresh) and, when RESTORE_UPLOADS=1, the documents volume.
# Usage (inside the backup container): RESTORE_FROM=/backups/<stamp> TARGET_DB=glagol_restore sh /restore.sh
set -eu
: "${RESTORE_FROM:?}" "${TARGET_DB:?}"
cd "$RESTORE_FROM"
# decrypted copies never outlive the run, also when a step fails
trap 'rm -f /tmp/database.dump /tmp/uploads.tar.gz' EXIT
for f in database.dump uploads.tar.gz; do
    if [ -f "$f.gpg" ]; then
        gpg --batch --yes --pinentry-mode loopback --passphrase "${BACKUP_PASSPHRASE:?}" -o "/tmp/$f" -d "$f.gpg"
    else
        cp "$f" "/tmp/$f"
    fi
done
( cd /tmp && sha256sum -c "$RESTORE_FROM/SHA256SUMS" )
dropdb --if-exists "$TARGET_DB"
createdb "$TARGET_DB"
pg_restore --no-owner --exit-on-error --dbname="$TARGET_DB" /tmp/database.dump
if [ "${RESTORE_UPLOADS:-0}" = "1" ]; then
    tar -C /data -xzf /tmp/uploads.tar.gz
fi
rm -f /tmp/database.dump /tmp/uploads.tar.gz
echo "restore ok into $TARGET_DB"
