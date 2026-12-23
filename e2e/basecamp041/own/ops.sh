#!/usr/bin/env bash
# The steps around the user's in the network-session run (own/hook.sh), called by own/run.mjs between its clicks. Two
# differ from e2e/basecamp041/ops.sh, which runs every other one unchanged:
#   ops.sh import             the user's deposits imported: the vault captured again (capture-1), crown-driver check,
#                             crown-driver crown-b --skip-stages 1 (capture-0 was applied before the user opened: Init,
#                             Register, ImportRoot n=1 of the operator's own deposit): ImportFees when schedule 1 is
#                             absent, ImportRoot n (every deposit so far)
#   ops.sh checkpoint-prove   as ops.sh's, for a checkpoint of BC041_BURNS burns (3: the operator's own, then the
#                             user's private and public burn)
set -uo pipefail
. "${BC041_ENV:?BC041_ENV, the values of the run (own/hook.sh writes them)}"
SHARED="$(cd "$(dirname "$0")/.." && pwd)/ops.sh"
say() { echo "[ops $(date -u +%T)] $*" >&2; }
die() { echo "ops: $*" >&2; exit 1; }
lower() { tr 'A-F' 'a-f'; }
ci_zone() {
  if [ -n "${CI_RT_LEZ_HOME:-}" ]; then env -u RISC0_SERVER_PATH RISC0_HOME="$CI_RT_LEZ_HOME" "$B/ci_zone" "$@"; else "$B/ci_zone" "$@"; fi
}
CPD="$W/checkpoint"
case "${1:-}" in
  import)
    slots="$("$B/crown-driver" capture-slots | jq -r '.slots[].slot')"
    sargs=(); for s in $slots; do sargs+=(--slot "$s"); done
    rm -rf "$W/capture-1"
    python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-1" \
      > "$W/capture-1.log" 2>&1 || { tail -n 20 "$W/capture-1.log" >&2; die "the capture of the vault"; }
    "$B/crown-driver" check --chain stand-in --program-bin "$B/ferrata_lez.bin" --bridge-bin "$B/ferrata_bridge.bin" \
      --capture "$W/capture-0" --capture "$W/capture-1" --identity "$SA" --operator-only yes > "$W/check.log" 2>&1 \
      || say "crown-driver check (native) did not pass; crown-b is the import (its log: lez/crown-b-1.log): $(tail -n 3 "$W/check.log" | tr '\n' ' ')"
    cp "$W/check.log" "$R/lez/crown-check-1.log" 2>/dev/null || true
    "$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-0" --capture "$W/capture-1" \
      --private fake --operator-only yes --skip-stages 1 --session-out "$W/session-b-1.json" --notes-out "$W/notes-1.json" \
      > "$R/lez/crown-b-1.log" 2>&1 || { tail -n 25 "$R/lez/crown-b-1.log" >&2; die "crown-driver crown-b --skip-stages 1"; }
    jq '{blocks, configId, vault, steps: [.steps[] | {step, status, block, tx_hash: (.tx_hash // .tx)}]}' "$W/session-b-1.json" > "$R/lez/operator-steps-1.json" 2>/dev/null \
      || cp "$W/session-b-1.json" "$R/lez/operator-steps-1.json"
    n_applied="$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b-1.json")"
    n_steps="$(jq '.steps | length' "$W/session-b-1.json")"
    [ "$n_steps" -ge 1 ] && [ "$n_applied" = "$n_steps" ] || die "the operator's steps: $n_applied of $n_steps applied"
    cp "$W/capture-1/fixture.json" "$R/lez/capture-1-fixture.json" 2>/dev/null || true
    jq -c -n --argjson block "$(jq '.block // null' "$W/capture-1/fixture.json" 2>/dev/null || echo null)" \
      --argjson steps "$(jq -c '[.steps[] | {step, status}]' "$W/session-b-1.json")" '{import: "applied", fixture_block: $block, steps: $steps}'
    ;;
  checkpoint-prove)
    want="${BC041_BURNS:-3}"
    [ ! -f "$CPD/prove.pid" ] || die "a checkpoint proof was started already ($CPD/prove.pid)"
    "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-all" --bridge-account "$BRIDGE" --attest-account "$ATTEST" \
      --txs-json "$W/txs.json" > "$R/lez/transactions-at-checkpoint.tsv" 2> "$W/txs.err" || { tail -n 5 "$W/txs.err" >&2; die "seqnet-txs"; }
    mkdir -p "$CPD" "$R/checkpoint"
    ci_zone checkpoint --identity "$W/ci-identity.json" --txs "$W/txs.json" --out-dir "$CPD" \
      ${PROVER_IN_JOURNAL:+--prover "$RELAYER"} > "$W/ci-zone.log" 2>&1 || { tail -n 10 "$W/ci-zone.log" >&2; die "ci_zone checkpoint"; }
    CP="$CPD/cp-ci-b.json"
    cp "$CP" "$R/checkpoint/"
    [ "$(jq -r .burnCount "$CP")" = "$want" ] || die "the checkpoint counts $(jq -r .burnCount "$CP") burns, not $want"
    [ "$(jq -r .parentState "$CP" | lower)" = "$(echo "$GS" | lower)" ] || die "the checkpoint does not start at the vault's genesis state"
    mkdir -p "$W/prove-tmp"
    rm -f "$CPD/prove.rc"
    ( trap '' HUP
      nice -n 15 env PROGRAM="$B/checkpoint_b.bin" IMAGE="$CPB_ID" THREADS=5 GPU_WAIT=5 PROVE_TMP="$W/prove-tmp" \
        bash "$PROVE" "$CPD" cp-ci-b > "$CPD/prove.log" 2>&1
      echo $? > "$CPD/prove.rc.tmp" && mv "$CPD/prove.rc.tmp" "$CPD/prove.rc" ) < /dev/null > /dev/null 2>&1 &
    echo $! > "$CPD/prove.pid"
    say "the checkpoint's proof started (pid $(cat "$CPD/prove.pid"))"
    jq -c --argjson txs "$(jq '[.blocks[] | length] | add' "$W/txs.json")" --argjson blocks "$(jq '.blocks | length' "$W/txs.json")" \
      '{burnCount, burnRoot, parentState, newState, zone_txs: $txs, zone_blocks: $blocks, proving: true}' "$CP"
    ;;
  env)
    # ops.sh's public values and this run's: the tools' directory (the bridge program's binary the host names), the zone,
    # the public account ids of the two phrases; rpc, Logos Core's Ethereum endpoint, is the run's front (eth-front.py).
    bash "$SHARED" env | tail -n 1 | jq -c --arg b "$B" --arg z "$ZONE" --arg d "$DEPLOYMENT" --arg u0 "$USER_PUB0" --arg up0 "$USER_PRIV0" \
      --arg a0 "$ADMIN_PUB0" --arg a1 "$CROWN_ADMIN" --arg a2 "$CROWN_FREEZE_AUTHORITY" \
      --arg f "${ETH_FRONT:-}" '. + (if $f == "" then {} else {rpc: $f} end) + {tools: $b, zone: $z, deployment_file: $d, user_public_0: $u0, user_private_0: $up0, admin_public_0: $a0, lez_admin: $a1, lez_freeze_authority: $a2}'
    ;;
  fresh)
    # A fresh Sepolia address for a burn's recipient (random; no key is made: nothing is ever spent from it), checksummed.
    cast to-check-sum-address "0x$(od -An -N20 -tx1 /dev/urandom | tr -d ' \n')" | jq -R -c .
    ;;
  approve-lez|fund|gasdrop-lines) die "$1: not in this run (no chain service; the funds are the hook's)" ;;
  *) exec bash "$SHARED" "$@" ;;
esac
