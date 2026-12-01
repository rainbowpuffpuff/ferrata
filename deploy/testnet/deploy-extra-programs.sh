#!/usr/bin/env bash
# Deploy further programs with the selected LEZ's own wallet CLI (`wallet program-loader deploy`), immutable, each
# at fresh header and segment accounts, paid by the host's operator account (its key never leaves the host, never
# printed). Records the program (header) account ids in /var/lib/ferrata/status/extra-programs.json; run
# deploy-programs.sh publish afterwards to merge them into programs.json. As root on the host:
#
#   deploy-extra-programs.sh NAME=FILE:IMAGE_ID ...      e.g. ferrata_msg=/opt/ferrata/programs/ferrata_msg.bin:0x04ae…
#
# A name already recorded is skipped (programs are immutable; a second deployment would be another program).
# FERRATA_LEZ_TAG is v0.4.0-rc3 by default, v0.4.0 or v0.4.1. v0.4.0 and v0.4.1 (the same key forms) take a
# PublicAccountSecret with --secret, not an rc3 private key: they import the operator key only when payer.key.tag sits
# beside payer.key and contains exactly that tag. install.sh writes that marker when the tag generates the key; an
# unmarked rc3 key is never imported.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lez-tag.sh"
DATA=/var/lib/ferrata
OUT="$DATA/status/extra-programs.json"
HOME_W="$DATA/keys/cli-wallet"
export PATH=/opt/ferrata/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
LOG=/var/log/ferrata/deploy-extra-programs.log
install -d -o ferrata -g ferrata -m 700 "$HOME_W"
if [ ! -f "$HOME_W/password" ]; then
  ( umask 077; head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$HOME_W/password" ); chown ferrata:ferrata "$HOME_W/password"
fi
cli() { runuser -u ferrata -- env LEE_WALLET_HOME_DIR="$HOME_W" LEE_WALLET_PASSWORD="$(cat "$HOME_W/password")" \
  XDG_CACHE_HOME=/opt/ferrata/cache RISC0_SERVER_PATH=/opt/ferrata/bin/r0vm /opt/ferrata/bin/wallet "$@"; }
if [ ! -f "$HOME_W/wallet_config.json" ]; then
  sed 's#"sequencer_addr": *"[^"]*"#"sequencer_addr": "http://127.0.0.1:3040"#' \
    "$LEZ_SRC/lez/wallet/configs/debug/wallet_config.json" > "$HOME_W/wallet_config.json"
  chown ferrata:ferrata "$HOME_W/wallet_config.json"
fi
cli account list > /dev/null 2>&1 || true
# The operator's account, imported once from its key file (read here, not printed). LEZ's wallet takes the key only as
# `account import public --private-key HEX` on rc3 or `account import public --secret HEX` on v0.4.0 and v0.4.1 (no file,
# environment or stdin form), so the key is in that process's command line, readable in /proc/<pid>/cmdline by local
# users for the instant it runs; on this host every local user is one of the network's own services. Done once per
# host (operator.id), never again.
if [ ! -f "$HOME_W/operator.id" ]; then
  case "$LEZ_TAG" in
    v0.4.0|v0.4.1)
      if [ ! -f "$DATA/keys/operator/payer.key.tag" ] \
         || [ "$(cat "$DATA/keys/operator/payer.key.tag")" != "$LEZ_TAG" ]; then
        echo "refusing to import operator/payer.key on $LEZ_TAG without payer.key.tag containing $LEZ_TAG" >&2
        exit 1
      fi
      ;;
  esac
  op="$(cli account import public "$WALLET_IMPORT_FLAG" "$(tr -d ' \n' < "$DATA/keys/operator/payer.key")" 2>&1 \
        | grep -o -E 'Public/[1-9A-HJ-NP-Za-km-z]{32,44}' | head -1)"
  [ -n "$op" ] || { echo "could not import the operator account"; exit 1; }
  echo "$op" > "$HOME_W/operator.id"
fi
OP="$(cat "$HOME_W/operator.id")"
[ -f "$OUT" ] || echo '{}' > "$OUT"
new_public() { cli account new public 2>&1 | grep -o -E 'Public/[1-9A-HJ-NP-Za-km-z]{32,44}' | head -1; }
for spec in "$@"; do
  name="${spec%%=*}"; rest="${spec#*=}"; file="${rest%%:*}"; image="${rest#*:}"
  if python3 -I -c 'import json,sys; sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1])) else 1)' "$OUT" "$name"; then
    echo "$name: deployed already"; continue
  fi
  got="$(r0vm --elf "$file" --id | tail -n 1)"
  [ "0x${got#0x}" = "$image" ] || { echo "$name: image id $got is not $image"; exit 1; }
  # LEZ v0.4.1 (LEZ #1165): the loader refuses at deploy a program whose user ELF has more than
  # 8 PT_LOAD segments or more than 4 MiB of summed p_memsz. Refuse it here, before any account is
  # made for it; the other tags have no caps (lez/scripts/load-limits.py prints the margins).
  if [ "$LEZ_TAG" = v0.4.1 ]; then
    python3 -I "$HERE/../../lez/scripts/load-limits.py" "$file" > /dev/null \
      || { echo "$name: over LEZ v0.4.1's loader caps (run: python3 -I $HERE/../../lez/scripts/load-limits.py $file)" >&2; exit 1; }
  fi
  size="$(stat -c %s "$file")"; n=$(( (size + 98303) / 98304 ))
  H="$(new_public)"; SEGS=(); for _ in $(seq 1 "$n"); do SEGS+=("$(new_public)"); done
  t0=$(date +%s)
  # The loader chunks the user ELF inside the binary, smaller than the file: LEZ's CLI says how many segments it wants.
  if ! cli program-loader deploy --elf "$file" --header "$H" --segments "${SEGS[@]}" --immutable --payer "$OP" >> "$LOG" 2>&1; then
    want="$(tail -n 5 "$LOG" | sed -n 's/.*splits into \([0-9]*\) segment.*/\1/p' | tail -n 1)"
    [ -n "$want" ] || { tail -n 20 "$LOG"; echo "$name: deploy failed"; exit 1; }
    while [ "${#SEGS[@]}" -lt "$want" ]; do SEGS+=("$(new_public)"); done
    SEGS=("${SEGS[@]:0:$want}"); n="$want"
    cli program-loader deploy --elf "$file" --header "$H" --segments "${SEGS[@]}" --immutable --payer "$OP" >> "$LOG" 2>&1 \
      || { tail -n 20 "$LOG"; echo "$name: deploy failed"; exit 1; }
  fi
  python3 -I - "$OUT" "$name" "${H#Public/}" "$image" "$(sha256sum "$file" | cut -d' ' -f1)" "$n" "$(( $(date +%s) - t0 ))" "$LEZ_TAG" <<'EOF'
import json, sys
out, name, header, image, sha, n, secs, tag = sys.argv[1:9]
d = json.load(open(out))
d[name] = {"program_account": header, "image_id": image, "binary_sha256": sha, "segments": int(n), "immutable": True,
           "deployed_with": f"LEZ {tag} wallet program-loader deploy", "seconds": int(secs)}
json.dump(d, open(out, "w"), indent=1)
EOF
  chown ferrata:ferrata "$OUT"
  echo "$name: program account ${H#Public/} ($n segments + header, $(( $(date +%s) - t0 )) s)"
done
