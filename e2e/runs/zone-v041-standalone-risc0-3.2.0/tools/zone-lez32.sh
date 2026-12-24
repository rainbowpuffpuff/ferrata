#!/usr/bin/env bash
# LEZ v0.4.1 on RISC Zero 3.2.0 (build-lez32.sh), its standalone sequencer on this PC: a public transfer, a private transfer proven with
# 3.2.0 and accepted, and a private transfer of the unmodified v0.4.1 wallet (3.1.0) refused. Local only, nothing is sent anywhere.
set -uo pipefail
. "${ENV:-/dev/null}"; V=${V:?the folder with upstream/lez-v0.4.1, bundle-v041 and this tree at wt-risc0-32}; T=${T:?a work folder}; D=$T/tmp/trips-lez32; Z=$T/tmp/trips-zone32; WT=$V/wt-risc0-32
ss -ltnu | grep -qE ':(19390|19290|19190|18080) ' && { echo "a port of the local zone is taken"; exit 1; }
rm -rf "$Z/r" "$Z/out" "$D/bundle"; mkdir -p "$Z/r/checkpoint" "$Z/r/scripts" "$Z/scratch"
# the bundle: v0.4.1's, with the two patched binaries and r0vm 3.2.0
cp -a "$V/bundle-v041/bundle" "$D/bundle"
cp "$D/target-standalone/release/sequencer_service" "$D/bundle/bin/sequencer_service_standalone"; cp "$D/target/release/wallet" "$D/bundle/bin/wallet"
R32=$T/tmp/risc0-320/r0vm; cp "$R32" "$D/bundle/bin/r0vm"; "$D/bundle/bin/r0vm" --version
( cd "$D/bundle" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS && tar --sort=name -cf - . | zstd -q -3 -f -o "$D/bundle.tar.zst" )
cp -a "$WT/checkpoint/attestor" "$Z/r/checkpoint/"; cp "$WT"/scripts/*.py "$Z/r/scripts/"
python3 -I - "$Z/r/checkpoint/attestor/zone-v040.sh" "$V/bundle-v041/bundle/bin/wallet" "$T/tmp/r0vm-auto/r0vm" <<'PY'
import sys
p, wallet, r0vm = sys.argv[1:]; s = open(p).read()
call = 'private_transfer "$R" "$A"; else fact private_enabled false; fi\n'
assert s.count(call) == 1
s = s.replace(call, 'old_wallet_refused "$R"; private_transfer "$R" "$A"; else fact private_enabled false; fi\n')
fn = "private_transfer() { # url payer"
assert s.count(fn) == 1
s = s.replace(fn, '''old_wallet_refused() { # url: LEZ v0.4.1's own wallet, unmodified (RISC Zero 3.1.0), makes a real private transfer; this sequencer must refuse it
  local R="$1" O="$work/wallet-old" A="" P="" s rc=0 out h0 h1
  mkdir -p "$O"; zl_wallet_config "$lez/lez/wallet/configs/debug/wallet_config.json" "$O/wallet_config.json" "$R" || die "the old wallet's config"
  ow() { LEE_WALLET_HOME_DIR="$O" LEE_WALLET_PASSWORD="$PASSWORD" RISC0_SERVER_PATH=%s env -u RISC0_DEV_MODE %s "$@"; }
  ow account list > "$work/wallet-old-init.private" 2>&1 || true
  for s in $(zl_published_secrets "$lez/Justfile"); do A="$(ow account import public --secret "$s" 2>&1 | zl_public_id)"; done
  P="$(ow account new private 2>&1 | { grep -o -E 'Private/[1-9A-HJ-NP-Za-km-z]{32,44}' || true; } | sed -n 1p)"
  [ -n "$A" ] && [ -n "$P" ] || die "the old wallet's accounts"
  h0="$(rpc "$R" getLastBlockId)"
  out="$(ow auth-transfer send --from "$A" --to "$P" --amount 500 2>&1 | tee "$work/logs/private-3.1.0.log")" || rc=$?
  tx="$(echo "$out" | zl_tx_hash)"; sleep 20; h1="$(rpc "$R" getLastBlockId)"
  rcpt=""; [ -z "$tx" ] || rcpt="$(rpc "$R" getTransactionReceipt "[\\"$tx\\"]")"
  log "3.1.0 wallet's private transfer: exit $rc, tx '${tx:-none}', receipt '${rcpt:-none}', blocks $h0 -> $h1; last lines: $(echo "$out" | sed 's/\\x1b\\[[0-9;]*m//g' | grep -v '^$' | tail -n 3 | tr '\\n' ' ' | cut -c1-600)"
  fact_s old_wallet_exit "$rc"; fact_s old_wallet_tx "${tx:-}"; fact_s old_wallet_receipt "${rcpt:-}"
  if [ -n "$rcpt" ] && [ "$rcpt" != null ]; then die "the 3.2.0 sequencer applied a 3.1.0 proof"; fi
}

''' % (r0vm, wallet) + fn)
open(p, "w").write(s)
PY
cd "$Z/r/checkpoint" && bash -n attestor/zone-v040.sh && TMPDIR="$Z/scratch" ZONE_LEZ=$V/upstream/lez-v0.4.1 RAYON_NUM_THREADS=6 \
  nice -n 5 bash attestor/zone-v040.sh standalone "$D/bundle.tar.zst" "$Z/out" 5
echo "zone exit $?"; grep -a -i "proof\|refus\|reject\|invalid" "$Z/out/logs/sequencer.log" | tail -5 | cut -c1-300
