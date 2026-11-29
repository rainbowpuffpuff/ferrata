#!/usr/bin/env bash
# C-4: key setup feeds cast's password prompt through a private file/pty; neither CAST_PASSWORD nor argv carries it.
set -euo pipefail
umask 077 # as_role in ferrata-bridge-keys sets UMask=0077
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/test-bridge-keys.XXXXXX")"
trap 'rm -rf "$W"' EXIT
mkdir -p "$W/home"
chmod 700 "$W/home"
printf 'throwaway-test-password\n' >"$W/password"
chmod 600 "$W/password"
KEY_SCRIPT="$ROOT/deploy/testnet/host/bin/ferrata-bridge-keys"
grep -q 'wallet new.*new.out' "$KEY_SCRIPT"
! grep -q 'CAST_PASSWORD' "$KEY_SCRIPT"
grep -q '<"\$d/password" > /dev/null' "$KEY_SCRIPT"

if ! command -v cast >/dev/null 2>&1 || ! command -v script >/dev/null 2>&1; then
  echo 'SKIP: cast and util-linux script are needed for the password-delivery rehearsal'
  exit 0
fi
cat >"$W/capture-cast" <<'SH'
#!/bin/bash
set -eu
capture="$1"; shift
home="$1"; shift
if [ "${1:-}" = --capture-env ]; then
  shift
  env >"$capture"
fi
printf '%s\n' "$@" >"$capture.argv"
exec "$@"
SH
chmod +x "$W/capture-cast"
REAL_CAST="$(command -v cast)"

HOME="$W/home" CAST="$W/capture-cast" script -q -e -c \
  '"$CAST" "$HOME/launcher.env" "$HOME" --capture-env '"$REAL_CAST"' wallet new "$HOME" key > "$HOME/new.out" 2>&1' \
  /dev/null <"$W/password" >/dev/null
cast wallet address --keystore "$W/home/key" --password-file "$W/password" >"$W/address"
grep -q '^0x[0-9a-fA-F]\{40\}$' "$W/address"
! grep -q 'CAST_PASSWORD\|throwaway-test-password' "$W/home/launcher.env"
! grep -q 'throwaway-test-password' "$W/home/launcher.env.argv"
[ "$(stat -c %a "$W/password")" = 600 ]
[ "$(stat -c %a "$W/home/key")" = 600 ]
echo 'PASS: cast receives the password only on its prompt; its environment and argv contain no password; launcher output is discarded'
