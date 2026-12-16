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
#   BACKUP_GIT_REMOTE       if set: force-push encrypted dumps to this git remote (needs the
#                           passphrase file, BACKUP_GIT_KEY and BACKUP_GIT_KNOWN_HOSTS)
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

find "$BACKUP_DIR" -maxdepth 1 -type f \( -name 'cachai-*' -o -name 'umami-*' \) -mtime +"$KEEP" -delete

offbox=0
if [ -n "${BACKUP_GIT_REMOTE:-}" ]; then
  # Private GitHub repo as off-box store. Only encrypted files ever leave the
  # server; each run force-pushes a single fresh commit holding the last
  # $KEEP days, so the repository never grows.
  [ -n "${BACKUP_PASSPHRASE_FILE:-}" ] || { echo "BACKUP_GIT_REMOTE needs BACKUP_PASSPHRASE_FILE (refusing to upload unencrypted dumps)" >&2; exit 1; }
  export GIT_SSH_COMMAND="ssh -i ${BACKUP_GIT_KEY:?BACKUP_GIT_KEY not set} -o IdentitiesOnly=yes -o UserKnownHostsFile=${BACKUP_GIT_KNOWN_HOSTS:?BACKUP_GIT_KNOWN_HOSTS not set} -o StrictHostKeyChecking=yes"
  work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
  find "$BACKUP_DIR" -maxdepth 1 -type f \( -name '*.gpg' -o -name '*.gpg.sha256' \) -exec cp -p {} "$work/" \;
  cat >"$work/README.md" <<'README'
# CachAI backups (encrypted)

Nightly `pg_dump -Fc` of the `cachai` and `umami` databases, encrypted with
gpg (AES-256, symmetric). The passphrase is not stored here. Restore steps:
`docs/BACKUP.md` in the CachAI repository. This branch is force-pushed each
night and holds only the last 14 days.
README
  git -C "$work" init -q -b main
  git -C "$work" -c user.name="CachAI backup" -c user.email="backup@cachai.invalid" add -A
  git -C "$work" -c user.name="CachAI backup" -c user.email="backup@cachai.invalid" commit -q -m "backup $STAMP"
  git -C "$work" push -q --force "$BACKUP_GIT_REMOTE" main
  echo "pushed $(find "$work" -name '*.gpg' | wc -l) encrypted dumps to the backup repo"
  offbox=1
fi
if [ -n "${BACKUP_RCLONE_REMOTE:-}" ]; then
  for f in "${files[@]}"; do rclone copy --quiet "$f" "$BACKUP_RCLONE_REMOTE"; done
  echo "copied off-box via rclone"; offbox=1
fi
if [ -n "${BACKUP_RSYNC_TARGET:-}" ]; then
  rsync -a "${files[@]}" "$BACKUP_RSYNC_TARGET"
  echo "copied off-box via rsync"; offbox=1
fi
[ "$offbox" = 1 ] || echo "WARNING: no off-box target set; backup is local only" >&2
