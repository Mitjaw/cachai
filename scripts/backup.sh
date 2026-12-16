#!/usr/bin/env bash
# CachAI backup: pg_dump (custom format) of the cachai and umami databases from
# CachAI's own Postgres container, optionally encrypted, then copied off the box.
# Touches nothing outside this compose project.
#
#   scripts/backup.sh                    # uses settings below / from the environment
#
# Settings (environment, or a root-only file scripts/backup.env, never committed):
#   BACKUP_DIR              local target            (default /var/backups/cachai)
#   BACKUP_KEEP_DAYS        local retention         (default 14)
#   BACKUP_PASSPHRASE_FILE  if set: gpg --symmetric AES256 with this passphrase
#   BACKUP_RCLONE_REMOTE    if set: `rclone copy` there, e.g. hetzner-box:cachai
#   BACKUP_RSYNC_TARGET     if set: rsync there, e.g. u123@u123.your-storagebox.de:cachai/
# Cron (root): 17 3 * * * /root/projects/sourcehacks-hackathon/scripts/backup.sh >>/var/log/cachai-backup.log 2>&1
set -euo pipefail
umask 077

HERE="$(cd "$(dirname "$0")" && pwd)"
PROJECT="$(dirname "$HERE")"
[ -r "$HERE/backup.env" ] && { set -a; . "$HERE/backup.env"; set +a; }

BACKUP_DIR="${BACKUP_DIR:-/var/backups/cachai}"
KEEP="${BACKUP_KEEP_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

cd "$PROJECT"
ADMIN="$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2- || true)"
ADMIN="${ADMIN:-cachai_admin}"

files=()
for db in cachai umami; do
  out="$BACKUP_DIR/${db}-${STAMP}.dump"
  docker compose exec -T db pg_dump -U "$ADMIN" -d "$db" -Fc --no-owner >"$out.partial"
  # A custom-format dump starts with "PGDMP"; refuse to keep anything else.
  [ "$(head -c5 "$out.partial")" = "PGDMP" ] || { echo "dump of $db looks wrong" >&2; rm -f "$out.partial"; exit 1; }
  mv "$out.partial" "$out"
  if [ -n "${BACKUP_PASSPHRASE_FILE:-}" ]; then
    gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-file "$BACKUP_PASSPHRASE_FILE" \
        --symmetric --cipher-algo AES256 -o "$out.gpg" "$out"
    rm -f "$out"; out="$out.gpg"
  fi
  sha256sum "$out" >"$out.sha256"
  files+=("$out" "$out.sha256")
  echo "$(date -u +%FT%TZ) backed up $db → $out ($(stat -c%s "$out") bytes)"
done

if [ -n "${BACKUP_RCLONE_REMOTE:-}" ]; then
  for f in "${files[@]}"; do rclone copy --quiet "$f" "$BACKUP_RCLONE_REMOTE"; done
  echo "copied off-box via rclone"
elif [ -n "${BACKUP_RSYNC_TARGET:-}" ]; then
  rsync -a "${files[@]}" "$BACKUP_RSYNC_TARGET"
  echo "copied off-box via rsync"
else
  echo "WARNING: no off-box target set (BACKUP_RCLONE_REMOTE or BACKUP_RSYNC_TARGET); backup is local only" >&2
fi

find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'cachai-*' -o -name 'umami-*' \) -mtime +"$KEEP" -delete
