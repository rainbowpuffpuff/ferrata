#!/usr/bin/env bash
# probes-testnet041.sh: attack probes on Ferrata's PUBLIC LEZ v0.4.1 deployment (testnet.lez.logos.co): transactions
# that MUST be refused. For the coordinator, after run-021 (the attestation instance) and run-022 (the bridge). An agent
# never sends them. Every probe that sends is signed only after the program's own function, run locally on the record
# the zone holds, refuses it too: a probe the program would accept is never signed.
#
#   probes-testnet041.sh plan              what each probe sends, the refusal expected, its cost (nothing read or sent)
#   probes-testnet041.sh rehearse          every refusal through LEZ v0.4.1's executor (the harness, the deployed
#                                          programs' images), on this PC: nothing sent (about 6 min, RISC0_DEV_MODE=1)
#   probes-testnet041.sh sign PROBE        sign one probe (kept in $PROBES/store/tx/<stage>/), nothing sent
#   probes-testnet041.sh send PROBE        send a signed probe: FERRATA_TESTNET_SEND=yes and PROBES_ACCEPT_COST=yes
#                                          (one probe at a time: each is signed at the payer's next nonce)
#   probes-testnet041.sh check PROBE       its result: refused as expected (exit 0), applied (exit 1: a finding)
#   probes-testnet041.sh client PROBE      the client-side probes (dry runs; the tools refuse before sending)
#
# Probes that send (LEZ testnet; no Sepolia gas):
#   attest-wrong-slot   an Attest of the newest record's proofs under header(instance, S-1): no record there
#   attest-wrong-block  an Attest under the newest record with eth_getProof of the PARENT Ethereum block
# Client-side probes (dry runs, nothing signed; the tools refuse before sending):
#   claim-replay        `ferrata claim --leaf N` of a leaf already claimed: ALREADY_CLAIMED (250)
#   burn-beyond         `ferrata burn` of more than the account holds: INSUFFICIENT_BALANCE
# Not sendable by any tool yet (rehearsed through the executor only; NEEDS-OWNER.md): the RFP-021 central adversarial
# test on the public instance (an Open of a fabricated chain, a forged committee, forged participation, forged
# finality), an on-chain replayed claim and an on-chain burn beyond holdings.
# The return leg's probes (rule A, Sepolia, eth_call only: 0 gas) are the rulea lane's:
#   /home/q/ferrata-testnet041/out/rulea/bin/probes-public.sh (and probes-anvil.sh for its fork rehearsal).
#
# Environment (as day1.sh's): FERRATA_DAY1_KEYS (run-021's keys: payer.key pays the probes, used only through
# ferrata-day1 sign, as day1.sh's stages use it), FERRATA_DAY1_STATE (run-021's state), PROBES_DAY1 (a ferrata-day1
# with the probe stages: branch testnet-041-verify, or /home/q/ferrata-testnet041/out/verify/bin/day1/ferrata-day1),
# URL (https://testnet.lez.logos.co), SEPOLIA_RPC (a public Sepolia RPC, read only), PROBES (this script's state,
# default $FERRATA_DAY1_STATE/probes), FERRATA_BIN (the ferrata CLI, client probes), CLAIMED_LEAF, BURN_AMOUNT;
# r0vm 3.1.0 on PATH or RISC0_SERVER_PATH (ferrata-day1 replays the zone's blocks).
# Rehearsed: `sign` of both probes against a local v0.4.1 zone with an unfunded throwaway payer (nothing sent).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; REPO="$(cd "$HERE/.." && pwd)"
URL="${URL:-https://testnet.lez.logos.co}"
UA="curl/8"
VAULT="0x04eE8FF19cC11CEE4aE65d03e12b9888043de44c"   # the vault run-021 attests (day1.sh VAULT)
VAULT_SLOTS="0,1"
FETCH_PY="$REPO/lez-v03/scripts/fetch.py"
cmd="${1:-plan}"; probe="${2:-}"
die() { echo "probes: $*" >&2; exit 1; }

plan() {
  cat <<'EOF'
probe               where   sends                                   refusal expected                       cost
attest-wrong-slot   LEZ     1 Attest, 6,488 bytes, gas limit        the program: no header record at the   the payer must hold the max fee,
                            2,000,000                               slot before the newest record's        128,544,640 LEZ units; charged at most
                                                                                                           16,051,904 (the gas limits at base fees
                                                                                                           8 and 8); an applied Attest is charged
                                                                                                           2,048,400, a refusal stops earlier.
                                                                                                           Sepolia: 0 gas
attest-wrong-block  LEZ     1 Attest, 6,488 bytes, gas limit        code 120 HeaderHashMismatch (the       same; Sepolia: 0 gas (eth_getProof and
                            2,000,000; eth_getProof of the parent   parent's header is not the record's    the block are reads)
                            block                                   block)
claim-replay        client  nothing (a dry run)                     ALREADY_CLAIMED (250), checked before  0 LEZ units, 0 gas
                                                                    sending, from the zone's history
burn-beyond         client  nothing (a dry run)                     INSUFFICIENT_BALANCE, checked before   0 LEZ units, 0 gas
                                                                    sending
return leg (rule A) Sepolia eth_call only (rulea's probes-public)   the vault's custom errors              0 gas (reads)
central (RFP-021)   LEZ     NOT SENDABLE YET: an Open of a forged   (rehearsed: redteam_lc 11/11 refused)  if sent: one Open, at most its gas limit
                            update needs a sender (NEEDS-OWNER)                                            4,800,000 x base fee 8 = 38,400,000 LEZ
                                                                                                           units; an applied Open used about
                                                                                                           2.96 million exec gas = 23.8 million units
claim-replay on     LEZ     NOT SENDABLE YET (the CLI refuses       (rehearsed: bridge_refusals "repeated:  a claim's gas if sent
chain                       first)                                  leaf 6 again" ALREADY_CLAIMED)
burn-beyond on      LEZ     NOT SENDABLE YET (the CLI refuses       (rehearsed: bridge_burn "Burn 10 ETH    a burn's gas if sent
chain                       first)                                  with 9 held" INSUFFICIENT_BALANCE)
Sign and send ONE probe at a time (sign, send, check; then the next): each is signed at the payer's next nonce.
EOF
}

rehearse() {
  local R=/home/q/ferrata-testnet041/out/verify/bin/redteam-rehearse.sh
  [ -x "$R" ] || die "no $R"
  bash "$R" redteam_lc-36ad1ef41d9c4d0b redteam_attest-d49b9cf6602b5de8 captured_committee_exposure-50d8ef154ce7fff9 \
    bridge_refusals-9623da86aaa412e9 bridge_burn-af0d56cc7a827728 redteam_bridge-9160f1dfceda2af1
}

setup() {
  KEYS="${FERRATA_DAY1_KEYS:?FERRATA_DAY1_KEYS: the keys of run-021}"
  STATE="${FERRATA_DAY1_STATE:?FERRATA_DAY1_STATE: the state of run-021}"
  DAY1="${PROBES_DAY1:?PROBES_DAY1: a ferrata-day1 with the probe stages (branch testnet-041-verify)}"
  PROBES="${PROBES:-$STATE/probes}"; STORE="$PROBES/store"
  [ -x "$DAY1" ] || die "no $DAY1"
  command -v r0vm > /dev/null || [ -n "${RISC0_SERVER_PATH:-}" ] \
    || die "r0vm 3.1.0 on PATH or RISC0_SERVER_PATH: ferrata-day1 replays the zone's blocks (as day1.sh's environment)"
  [ -f "$KEYS/instance.json" ] || die "no $KEYS/instance.json (stage b of run-021 writes it)"
  mkdir -p "$STORE"; cp "$KEYS/instance.json" "$STORE/instance.json"
  export FERRATA_SEQUENCER_REMOTE="$URL"
  FH=(--follow-head yes)
}
stage_of() {
  case "$1" in
    attest-wrong-slot) echo probe-attest-wrong-slot ;;
    attest-wrong-block) echo probe-attest-wrong-block ;;
    *) die "not a sendable probe: $1 (plan lists them)" ;;
  esac
}
tool() { "$DAY1" "$@" "${FH[@]}" --rpc "$URL"; }

sign_probe() {
  setup; local stage; stage="$(stage_of "$probe")"
  [ ! -d "$STORE/tx/$stage" ] || die "$probe is signed already ($STORE/tx/$stage): send or check it"
  if [ "$probe" = attest-wrong-block ]; then
    local target slot hash parent
    target="$(tool target --keys "$KEYS" --state "$STATE")"
    slot="$(echo "$target" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["slot"])')"
    hash="$(echo "$target" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["block_hash"])')"
    parent="$(curl -sS -m 30 -A "$UA" -H 'Content-Type: application/json' \
      --data "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"eth_getBlockByHash\",\"params\":[\"$hash\",false]}" \
      "${SEPOLIA_RPC:?SEPOLIA_RPC: a public Sepolia RPC}" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["result"]["parentHash"])')"
    echo "the newest record: slot $slot, block $hash; the probe's proofs: its parent block $parent"
    python3 -I "$FETCH_PY" proof "$PROBES/fetch-parent" "$slot" "$parent" "$VAULT" "$VAULT_SLOTS"
    export FERRATA_PROBE_PROOFS="$PROBES/fetch-parent/proofs/$slot"
  fi
  tool sign --keys "$KEYS" --state "$STATE" --store "$STORE" --stage "$stage" --fetch "$STATE/fetch"
  python3 -I -c 'import json,sys; s=json.load(open(sys.argv[1])); print(json.dumps(s.get("info",{}), indent=1)[:2000])' "$STORE/tx/$stage/stage.json" 2>/dev/null || true
}

send_probe() {
  setup; local stage; stage="$(stage_of "$probe")"
  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || die "FERRATA_TESTNET_SEND=yes is required to send"
  [ "${PROBES_ACCEPT_COST:-}" = yes ] || die "PROBES_ACCEPT_COST=yes is required: the probe's fee is spent even when refused ('plan' lists it)"
  [ -d "$STORE/tx/$stage" ] || die "sign it first: $0 sign $probe"
  # day1's send exits non-zero when a transaction is not applied: for a probe that is the expected outcome
  tool send --keys "$KEYS" --state "$STATE" --store "$STORE" --stage "$stage" || true
  check_probe
}

check_probe() {
  [ -n "${STORE:-}" ] || setup
  local stage; stage="$(stage_of "$probe")"
  python3 -I - "$STORE/tx/$stage" "$probe" <<'PY'
import json, pathlib, sys
d = pathlib.Path(sys.argv[1]); probe = sys.argv[2]
rs = sorted(d.glob("*.result.json"))
if not rs:
    print(f"{probe}: no result yet (send it)"); sys.exit(2)
r = json.loads(rs[0].read_text())
meta = json.loads(sorted(d.glob("[0-9][0-9].json"))[0].read_text()) if list(d.glob("[0-9][0-9].json")) else {}
line = (f"{probe}: tx {r.get('hash')} block {r.get('block')} status {r.get('status')} exit {r.get('exit_code')} "
        f"reason {r.get('reason')!r}; exec gas {r.get('gas_exec')}, storage gas {r.get('gas_stor')}, fee {r.get('fee_base')} LEZ units")
print(line)
print(f"  expected: {meta.get('label', '')}")
if r.get("status") == "applied":
    print(f"  FINDING: {probe} was APPLIED: the program accepted what it must refuse"); sys.exit(1)
print(f"  refused as required ({r.get('status')})"); sys.exit(0)
PY
}

client_probe() {
  local F="${FERRATA_BIN:?FERRATA_BIN: the ferrata CLI (built for LEZ v0.4.1)}" out rc
  case "$probe" in
    claim-replay)
      out="$("$F" claim --leaf "${CLAIMED_LEAF:?CLAIMED_LEAF: a leaf run-022 claimed}" 2>&1)" && rc=0 || rc=$? ;;
    burn-beyond)
      out="$("$F" burn --amount "${BURN_AMOUNT:?BURN_AMOUNT: a denomination above what account /0 holds}" --recipient 0x00000000000000000000000000000000000B0b00 2>&1)" && rc=0 || rc=$? ;;
    *) die "not a client probe: $probe" ;;
  esac
  echo "$out" | tail -n 5
  case "$probe:$out" in
    claim-replay:*ALREADY_CLAIMED*|burn-beyond:*INSUFFICIENT_BALANCE*) echo "$probe: refused before sending, as required (exit $rc)" ;;
    *) echo "$probe: NOT the expected refusal (exit $rc): look at the output"; exit 1 ;;
  esac
}

case "$cmd" in
  plan) plan ;;
  rehearse) rehearse ;;
  sign) [ -n "$probe" ] || die "usage: $0 sign PROBE"; sign_probe ;;
  send) [ -n "$probe" ] || die "usage: $0 send PROBE"; send_probe ;;
  check) [ -n "$probe" ] || die "usage: $0 check PROBE"; check_probe ;;
  client) [ -n "$probe" ] || die "usage: $0 client PROBE"; client_probe ;;
  *) sed -n '2,/^set -euo/p' "${BASH_SOURCE[0]}" | sed '$d' | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
