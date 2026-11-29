#!/usr/bin/env bash
# C-4: key setup feeds cast's password prompt through a private file/pty; neither CAST_PASSWORD nor argv carries it.
# The keystore is made by ferrata-bridge-keys' own new_keystore (the script sourced for that function), with a password
# file made as the script makes it (32 random bytes as hex, no newline), and cast on PATH; a cast that waits on its
# prompt fails the test at its deadline instead of hanging it.
set -euo pipefail
umask 077 # as_role in ferrata-bridge-keys sets UMask=0077
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/test-bridge-keys.XXXXXX")"
trap 'rm -rf "$W"' EXIT
mkdir -p "$W/home"
chmod 700 "$W/home"
head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' >"$W/password"
chmod 600 "$W/password"
PASSWORD="$(cat "$W/password")"
KEY_SCRIPT="$ROOT/deploy/testnet/host/bin/ferrata-bridge-keys"
! grep -q 'CAST_PASSWORD' "$KEY_SCRIPT"

if ! command -v cast >/dev/null 2>&1 || ! command -v script >/dev/null 2>&1; then
  echo 'SKIP: cast and util-linux script are needed for the password-delivery rehearsal'
  exit 0
fi
FERRATA_SCRIPT="$(command -v script)"
export FERRATA_SCRIPT
REAL_CAST="$(command -v cast)"
# cast, as the script runs it, behind a recorder of its environment and arguments.
cat >"$W/capture-cast" <<SH
#!/bin/bash
env >"$W/home/launcher.env"
printf '%s\n' "\$@" >"$W/home/launcher.env.argv"
exec "$REAL_CAST" "\$@"
SH
chmod +x "$W/capture-cast"

# The runner stands in for as_role: the role's HOME and the cast to run, nothing else of the caller's environment.
timeout -s KILL 90 bash -c '
  . "$1"
  new_keystore "$2" env -i HOME="$2/home" PATH=/usr/bin:/bin CAST="$2/capture-cast"
' _ "$KEY_SCRIPT" "$W" || { echo "FAIL: new_keystore did not finish (cast waiting on its prompt?)" >&2; exit 1; }

cast wallet address --keystore "$W/home/key" --password-file "$W/password" >"$W/address"
grep -q '^0x[0-9a-fA-F]\{40\}$' "$W/address"
grep -qi "$(sed 's/^0x//' "$W/address")" "$W/home/new.out" || { echo "FAIL: the keystore is not the one cast made" >&2; exit 1; }
! grep -q -e 'CAST_PASSWORD' -e "$PASSWORD" "$W/home/launcher.env"
! grep -q -e "$PASSWORD" "$W/home/launcher.env.argv"
[ "$(stat -c %a "$W/password")" = 600 ]
[ "$(stat -c %a "$W/home/key")" = 600 ]
echo 'PASS: cast receives the password (no newline in its file) only on its prompt; its environment and argv contain no password; launcher output is discarded'
