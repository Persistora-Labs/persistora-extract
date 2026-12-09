#!/usr/bin/env bash
# Encrypt a backup made by backup.sh and copy it off this server.
#   sudo bash offsite.sh [ARCHIVE | --latest]
#
# The archive is encrypted with GnuPG to a PUBLIC key (OFFSITE_RECIPIENT_FILE): this server can
# encrypt but never decrypt, so neither the server nor the off-host copy alone exposes the
# documents. The private key stays with the operator (a password manager or an offline machine),
# and is needed to restore (restore.sh ARCHIVE.gpg on a machine that holds it).
#
# Copied to OFFSITE_DEST, either a directory (an attached or mounted disk, e.g. /mnt/backups) or
# an scp/ssh target user@host:/path (a key in /root/.ssh; another provider or the operator's own
# machine). Three files: ARCHIVE.gpg, ARCHIVE.gpg.sha256 and ARCHIVE.sha256 (the checksum of the
# archive inside, checked after decryption), plus ARCHIVE.inventory (counts only, no names or
# values). The copy is checked against its checksum at the destination. On success the time is
# written to $BACKUPS/last-offsite (healthcheck.sh alerts when it gets old).
#
# Settings: environment, or $ROOT/ops.env (KEY=value lines, read without running anything):
#   OFFSITE_DEST            where to copy (required)
#   OFFSITE_RECIPIENT_FILE  the public key, ASCII-armoured (default $ROOT/backup-recipient.asc)
# Prints file names and sizes only, never contents or keys.
set -euo pipefail

ROOT="${PERSISTORA_ROOT:-/opt/persistora}"
BACKUPS="${BACKUP_DIR:-$ROOT/backups}"
GPG="${GPG:-gpg}"

log() { printf '%s offsite.sh: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
die() { log "FAILED: $*"; exit 1; }

# KEY=value settings from ops.env, without sourcing it (nothing in it is executed).
setting() {  # $1 = name, $2 = default
  local v="${!1:-}"
  if [ -z "$v" ] && [ -f "$ROOT/ops.env" ]; then
    v="$(sed -n "s/^$1=//p" "$ROOT/ops.env" | tail -n 1)"
    v="${v%\"}"; v="${v#\"}"
  fi
  printf '%s' "${v:-$2}"
}

DEST="$(setting OFFSITE_DEST "")"
RECIPIENT="$(setting OFFSITE_RECIPIENT_FILE "$ROOT/backup-recipient.asc")"
[ -n "$DEST" ] || die "OFFSITE_DEST is not set (environment or $ROOT/ops.env)"
[ -f "$RECIPIENT" ] || die "no public key at $RECIPIENT (OFFSITE_RECIPIENT_FILE)"
RECIPIENT="$(cd "$(dirname "$RECIPIENT")" && pwd)/$(basename "$RECIPIENT")"
case "$DEST" in
  *:* | /*) ;;
  *) mkdir -p "$DEST" && DEST="$(cd "$DEST" && pwd)" ;;  # a relative directory
esac

ARCHIVE="${1:---latest}"
if [ "$ARCHIVE" = --latest ]; then
  ARCHIVE="$(ls -1 "$BACKUPS"/persistora-*.tar.gz 2>/dev/null | sort | tail -n 1 || true)"
  [ -n "$ARCHIVE" ] || die "no backup in $BACKUPS"
fi
[ -f "$ARCHIVE" ] || die "no archive $ARCHIVE"
DIR="$(cd "$(dirname "$ARCHIVE")" && pwd)"
NAME="$(basename "$ARCHIVE")"
cd "$DIR"
[ -f "$NAME.sha256" ] || die "no checksum $NAME.sha256 next to the archive"
sha256sum -c --quiet "$NAME.sha256" || die "the archive does not match its checksum"

# A throwaway keyring: the public key is imported for this run only.
GNUPGHOME="$(mktemp -d)"
export GNUPGHOME
work="$(mktemp -d)"
trap 'rm -rf "$GNUPGHOME" "$work"' EXIT
chmod 0700 "$GNUPGHOME" "$work"
"$GPG" --batch --quiet --import "$RECIPIENT" 2>/dev/null || die "cannot read the public key $RECIPIENT"
fpr="$("$GPG" --batch --with-colons --list-keys 2>/dev/null | awk -F: '$1 == "fpr" {print $10; exit}')"
[ -n "$fpr" ] || die "no key in $RECIPIENT"
"$GPG" --batch --quiet --yes --trust-model always --recipient "$fpr" \
  --cipher-algo AES256 --compress-algo none --output "$work/$NAME.gpg" --encrypt "$NAME" \
  || die "encryption failed"
(cd "$work" && sha256sum "$NAME.gpg" > "$NAME.gpg.sha256")
cp "$NAME.sha256" "$work/"
[ -f "$NAME.inventory" ] && cp "$NAME.inventory" "$work/"
log "encrypted $NAME for key ${fpr: -16} ($(du -h "$work/$NAME.gpg" | cut -f1))"

files=("$NAME.gpg" "$NAME.gpg.sha256" "$NAME.sha256")
[ -f "$work/$NAME.inventory" ] && files+=("$NAME.inventory")
case "$DEST" in
  *:*)  # user@host:/path over ssh
    host="${DEST%%:*}"; path="${DEST#*:}"
    (cd "$work" && scp -q -o BatchMode=yes "${files[@]}" "$host:$path/") || die "copy to $host failed"
    ssh -o BatchMode=yes "$host" "cd '$path' && sha256sum -c --quiet '$NAME.gpg.sha256'" \
      || die "the copy on $host does not match its checksum"
    ;;
  *)
    mkdir -p "$DEST"
    (cd "$work" && cp "${files[@]}" "$DEST/") || die "copy to $DEST failed"
    (cd "$DEST" && sha256sum -c --quiet "$NAME.gpg.sha256") || die "the copy in $DEST does not match its checksum"
    ;;
esac
printf '%s %s\n' "$(date -u +%FT%TZ)" "$NAME.gpg" > "$BACKUPS/last-offsite"
chmod 0600 "$BACKUPS/last-offsite"
log "copied off the server and checked: $NAME.gpg -> $DEST"
