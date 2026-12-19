#!/usr/bin/env bash
# run022: fresh Sepolia burn recipients (B1, B2) for the public run, as make-sepolia-keys.sh makes its keys: one encrypted foundry keystore and one random password file per
# role, under $KEYS (folder 700, files 600). Prints only addresses. Refuses to overwrite an existing key.
#   make-sepolia-keys.sh KEYS_DIR OUT_ADDRESSES_TSV
set -euo pipefail
umask 077
KEYS=$1; OUT=$2
CAST=$FW/home/.foundry/bin/cast
mkdir -p "$KEYS"; chmod 700 "$KEYS"
: > "$OUT.tmp"
for name in burn1 burn2; do
  ks="$KEYS/$name"; pw="$KEYS/$name.pass"
  if [ -e "$ks" ] || [ -e "$pw" ]; then echo "refused: $name exists already" >&2; exit 1; fi
  # 32 random bytes as the password, never printed.
  head -c 32 /dev/urandom | base64 | tr -d '\n' > "$pw"
  chmod 600 "$pw"
  log="$KEYS/.$name.new.log"
  CAST_PASSWORD="$(cat "$pw")" "$CAST" wallet new "$KEYS" "$name" > "$log" 2>&1
  chmod 600 "$ks" "$log"
  made=$(grep -E '^Address:' "$log" | grep -oE '0x[0-9a-fA-F]{40}' | head -1)
  rm -f "$log"
  # Re-derive from the keystore with the password file: proves the pair opens, prints the address only.
  back=$("$CAST" wallet address --keystore "$ks" --password-file "$pw")
  [ -n "$made" ] && [ "$made" = "$back" ] || { echo "refused: $name address check failed" >&2; exit 1; }
  printf '%s\t%s\n' "$name" "$back" >> "$OUT.tmp"
done
mv "$OUT.tmp" "$OUT"
ls -la "$KEYS" | awk '{print $1, $NF}'
