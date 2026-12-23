#!/usr/bin/env bash
# RFP-022 Usability #1 and #2 (ADR 0079): the mini-app's NETWORK session inside one headless Logos Basecamp, with Logos
# modules only. No seqnet-chain: it is not started, and not in the tools. The round trip's hook (FERRATA_CI_RT_HOOK)
# when own/run.sh runs cli/v040/ci-roundtrip.sh:
#   fork, zone, vault  scripts/ci/sequencer-roundtrip-hook.sh's own lines up to the verifier's replacement, as
#                      e2e/basecamp041/hook.sh runs them: RISC Zero's Groth16 verifier 3.1.0 kept (real proofs only)
#   phrases            two throwaway 12-word phrases made here (phrase.py: random, BIP-39), files 600 in BC041_KEYS: the
#                      user's and the admin's. Only their public account ids are recorded.
#   roles              the LEZ configuration's admin and freeze authority are the admin phrase's public /1 and /2
#                      (CROWN_ADMIN, CROWN_FREEZE_AUTHORITY: they enter the configuration id); the vault's freeze
#                      authority is anvil's account 4, held by keystore_module (as hook.sh)
#   operator           before the user opens (a network session opens only on a configuration that is Ready): one
#                      deposit of its own to the admin phrase's public /0 (printed by `ferrata deposit --from`, sent from
#                      anvil's unlocked dev account 3: no key is handled), then bridge Init, Register and ImportRoot n=1
#                      (crown-b on capture-0; Register refuses a vault with no deposit: RlpMalformed, run abc-1). The
#                      user's deposits are imported later by own/ops.sh import (crown-b --skip-stages 1)
#   deployment         FERRATA_DEPLOYMENT: this zone's deployment, found by the module through the zone's getZoneId
#   funds              the user's public /0 and private /0, the admin's public /0 (seqnet-fund: the faucet's stand-in)
#   operator's burn    the operator claims its own deposit and burns it (`ferrata claim`, `ferrata burn`), before the user
#                      opens: the zone's first burn is somebody else's, so the user's burns have other places in the
#                      checkpoint's burn tree than their counters (the module reads the places from the zone's blocks)
#   Basecamp 1         own/run.mjs: the user's round trip in the mini-app, then the admin's session
#   Basecamp 2         own/recover.mjs: a new, empty Basecamp; everything found again from the user's phrase
# Inputs (own/run.sh): BC041_BASECAMP, BC041_UI, BC041_ROOT, BC041_SOCKETS, BC041_KEYS, BC041_INSPECTOR_PORT, BC041_R0VM,
# BC041_PROVE, BC041_WRAP, BC041_WORDLIST (BIP-39's English list); CI_RT_ANVIL_PORT for anvil.
set -uo pipefail
REPO="$CI_RT_REPO"
HERE="$REPO/e2e/basecamp041/own"
BC="$REPO/e2e/basecamp041"
stop_early() { echo "basecamp041/own hook: $*" >&2; exit 1; }
BC_DEV="${BC041_BASECAMP:?}"; BC_UI="${BC041_UI:?}"; BC_ROOT="${BC041_ROOT:?}"
LT="${BC041_SOCKETS:?}"; KD="${BC041_KEYS:?}"; INSPECTOR_PORT="${BC041_INSPECTOR_PORT:?}"; FRONT_PORT="${BC041_FRONT_PORT:?}"
R0VM_MOD="${BC041_R0VM:?}"; PROVE="${BC041_PROVE:?}"; WRAP="${BC041_WRAP:?}"; WORDLIST="${BC041_WORDLIST:?}"
[ -x "$BC_DEV/bin/logos-basecamp-dev" ] || stop_early "no logos-basecamp-dev in $BC_DEV"
[ -d "$BC_UI/plugins" ] && [ -d "$BC_ROOT/modules" ] && [ -d "$BC_ROOT/plugins/evm_signer_ui" ] || stop_early "no install root or modules root"
for m in eth_rpc_module fee_module keystore_module signer_manager_module tx_sender_module evm_keystore_cli lez_core \
         ferrata_relayer_module ferrata_bridge_module; do [ -d "$BC_ROOT/modules/$m" ] || stop_early "the modules root has no $m"; done
[ -r "$PROVE" ] && [ -x "$WRAP" ] && [ -x "$R0VM_MOD" ] || stop_early "the prover, the wrap or the modules' r0vm missing"
[ ! -e "$CI_RT_TOOLS/seqnet-chain" ] || stop_early "the tools hold seqnet-chain: this run has no chain service"
[ "$(stat -c %a "$KD")" = 700 ] || stop_early "$KD is not a directory of mode 700"
R0VM="${RISC0_SERVER_PATH:-$(command -v r0vm)}"
"$R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "r0vm ($R0VM) is not 3.1.0"
"$R0VM_MOD" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "the modules' r0vm ($R0VM_MOD) is not 3.1.0"
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
MOCK_MARK="# The mock's runtime code"
grep -q "^$MOCK_MARK" "$CI_HOOK" || stop_early "$CI_HOOK has no line '$MOCK_MARK'"

# ---- the phrases and the LEZ roles (before the CI hook: the roles enter the configuration id) ----------------------
( umask 077
  python3 -I "$HERE/phrase.py" "$WORDLIST" "$KD/user.phrase" && python3 -I "$HERE/phrase.py" "$WORDLIST" "$KD/admin.phrase" ) \
  || stop_early "phrase.py"
pub_of() { "$CI_RT_TOOLS/ferrata" --seed "$1" keys --accounts 3 2>/dev/null | awk -v k="/$2" '/^LEZ public accounts/{p=1; next} /^LEZ private accounts/{p=0} p && $1 == k {print $2}'; }
priv_of() { "$CI_RT_TOOLS/ferrata" --seed "$1" keys --accounts 3 2>/dev/null | awk -v k="/$2" '/^LEZ private accounts/{p=1; next} /^kAuth/{p=0} p && $1 == k {print $2}'; }
ADMIN_PUB0="$(pub_of "$KD/admin.phrase" 0)"; ADMIN_ROLE="$(pub_of "$KD/admin.phrase" 1)"; FREEZE_ROLE="$(pub_of "$KD/admin.phrase" 2)"
USER_PUB0="$(pub_of "$KD/user.phrase" 0)"; USER_PRIV0="$(priv_of "$KD/user.phrase" 0)"
for v in ADMIN_PUB0 ADMIN_ROLE FREEZE_ROLE USER_PUB0 USER_PRIV0; do [[ "${!v}" =~ ^0x[0-9a-f]{64}$ ]] || stop_early "$v: no account id from ferrata keys"; done
export CROWN_ADMIN="$ADMIN_ROLE" CROWN_FREEZE_AUTHORITY="$FREEZE_ROLE"

FREEZER=0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65
export FERRATA_FREEZE_AUTHORITY="$FREEZER"
# The CI hook's fork, zone and vault steps, its helpers and its EXIT trap; it stops before the verifier's code is replaced.
eval "$(sed -n "1,/^$MOCK_MARK/p" "$CI_HOOK" | sed '$d')"
[ -n "${G16:-}" ] && [ -n "${REAL_CODEHASH:-}" ] || die "the CI hook's vault step did not run to the verifier"
G16_VERSION="$(cast call "$G16" 'VERSION()(string)' --rpc-url "$RPC" 2>/dev/null | tr -d '"')"
[ "$G16_VERSION" = 3.1.0 ] || die "the vault's verifier $G16 is not RISC Zero's 3.1.0 ($G16_VERSION)"
[ "$(call 'freezeAuthority()(address)' | lower)" = "$(echo "$FREEZER" | lower)" ] || die "the vault's freeze authority is not $FREEZER"
MOCK="$G16"
jq --arg g "$G16" --arg h "$REAL_CODEHASH" '.label = "U.1/U.2 network-session run (no chain service): anvil forking Sepolia; RISC Zero Groth16 verifier 3.1.0 deployed by DeployVault and kept (real proofs)" | .groth16Verifier = $g | .groth16VerifierCodeHash = $h' \
  "$R/identity.json" > "$R/identity.json.tmp" && mv "$R/identity.json.tmp" "$R/identity.json"
ok "vault $VAULT, configId $CID (LEZ admin $ADMIN_ROLE, freeze authority $FREEZE_ROLE: the admin phrase's public /1 and /2); verifier $G16 $G16_VERSION kept; vault freeze authority $FREEZER"

M="$R/basecamp"; mkdir -p "$M"
PIDS=()
trap 'cleanup' EXIT

# ---- the operator: Init and Register before any deposit ----------------------------------------------------------------
begin "the operator: a deposit of its own, bridge Init, Register and ImportRoot n=1, the deployment file"
OP=0x90F79bf6EB2c4f870365E785982E1f101E93b906   # anvil's published dev account 3, unlocked on the fork
printed="$("$B/ferrata" --seed "$KD/admin.phrase" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" --sequencer "$SEQ" \
  deposit --denomination 0 --kind public --i-accept-public-account --account 0 --from "$OP" 2> "$W/op-deposit.err")" \
  || { tail -n 5 "$W/op-deposit.err"; die "ferrata deposit --from (the operator's deposit, printed)"; }
line="$(printf '%s\n' "$printed" | grep -m1 '^would send: to ')"
op_to="$(echo "$line" | awk '{print $4}')"; op_value="$(echo "$line" | awk '{print $6}')"; op_data="$(echo "$line" | awk '{print $8}')"
[ "$(echo "$op_to" | lower)" = "$(echo "$VAULT" | lower)" ] && [ -n "$op_value" ] && [[ "$op_data" =~ ^0x[0-9a-fA-F]+$ ]] || die "the printed deposit: $line"
cast send --unlocked --from "$OP" "$VAULT" "$op_data" --value "$op_value" --rpc-url "$RPC" --json > "$W/op-deposit.json" 2>> "$W/op-deposit.err" \
  || { tail -n 5 "$W/op-deposit.err"; die "the operator's deposit (cast send from anvil's dev account 3)"; }
[ "$(jq -r .status "$W/op-deposit.json")" = 0x1 ] || die "the operator's deposit reverted"
mkdir -p "$R/eth" "$R/lez"
jq -c '{tx: .transactionHash, block: .blockNumber, from: .from}' "$W/op-deposit.json" > "$R/eth/operator-deposit.json"
slots="$("$B/crown-driver" capture-slots | jq -r '.slots[].slot')"; sargs=(); for s in $slots; do sargs+=(--slot "$s"); done
python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-0" \
  > "$W/capture-0.log" 2>&1 || { tail -n 20 "$W/capture-0.log"; die "the capture of the vault (no deposit)"; }
"$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-0" --private fake --operator-only yes \
  --session-out "$W/session-b-0.json" --notes-out "$W/notes-0.json" > "$R/lez/crown-b-0.log" 2>&1 \
  || { tail -n 25 "$R/lez/crown-b-0.log"; die "crown-driver crown-b (Init, Register, ImportRoot n=1)"; }
jq -c '[.steps[] | {step, status}]' "$W/session-b-0.json" > "$R/lez/operator-steps-0.json"
[ "$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b-0.json")" = "$(jq '.steps | length' "$W/session-b-0.json")" ] \
  || die "the operator's steps not all applied: $(cat "$R/lez/operator-steps-0.json")"
ZONE="$(curl -fsS -m 10 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getZoneId","params":[]}' "$SEQ" | jq -r .result)"
[[ "$ZONE" =~ ^(0x)?[0-9a-fA-F]{64}$ ]] || die "getZoneId: $ZONE"
b58() { python3 -I -c '
import sys
s = sys.argv[1].strip()
h = s[2:] if s.startswith("0x") else s
if len(h) == 64 and all(c in "0123456789abcdefABCDEF" for c in h):
    b = bytes.fromhex(h); n = int.from_bytes(b, "big"); a = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"; o = ""
    while n: n, r = divmod(n, 58); o = a[r] + o
    print("1" * (len(b) - len(b.lstrip(b"\0"))) + o)
else: print(s)' "$1"; }
DEPLOYMENT="$W/deployment.json"
jq -n --arg p "$(b58 "$BRIDGE")" --arg i "$(jq -r .bridge.imageId "$SA")" --arg c "$CID" --argjson e "$CHAIN" --arg v "$VAULT" \
  --argjson f "$FROM" --arg z "$ZONE" \
  '{name: "the run'"'"'s own zone (anvil fork of Sepolia)", bridge_program: $p, bridge_image_id: $i, config_id: $c, evm_chain_id: $e,
    vault: $v, from_block: $f, zone_id: $z}' > "$DEPLOYMENT"
cp "$DEPLOYMENT" "$R/lez/deployment.json"
ok "the operator's deposit $(jq -r .tx "$R/eth/operator-deposit.json"); Init, Register and ImportRoot n=1 applied ($(jq -r '[.[].step] | join("; ")' "$R/lez/operator-steps-0.json")); zone $ZONE; FERRATA_DEPLOYMENT $(jq -c . "$DEPLOYMENT")"

# ---- the run's keys and native LEZ ---------------------------------------------------------------------------------
begin "keys (files 600 in the key directory) and native LEZ for the user and the admin"
# Every LEZ wallet made from a phrase (seqnet-fund's, lez_core's) and its password stay in the key directory (700).
U="$KD/user"; AD="$KD/admin"; ( umask 077; mkdir -p "$U" "$AD" )
( umask 077
  for i in 1 2 4; do cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index "$i" | sed 's/^0x//' | tr -d '\n' > "$KD/eth-$i.key"; done
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$KD/keystore.pass"
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$KD/lezcore.pass"
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$U/lez.pass"; cp "$U/lez.pass" "$AD/lez.pass" )
for i in 1 2 4; do
  a="$(cast wallet address --private-key "0x$(cat "$KD/eth-$i.key")")"
  case $i in 1) [ "$a" = "$RELAYER" ] ;; 2) [ "$a" = "$DEPOSITOR" ] ;; 4) [ "$(echo "$a" | lower)" = "$(echo "$FREEZER" | lower)" ] ;; esac \
    || die "key $i is not the run's account ($a)"
done
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$KD/user.phrase" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
  --faucet-home "$W/faucet" > "$W/fund-user.out" 2> "$W/fund-user.err" || { tail -n 20 "$W/fund-user.err"; die "seqnet-fund (the user)"; }
grep '^{' "$W/fund-user.out" > "$R/lez/fund-user.jsonl"
"$B/seqnet-fund" --sequencer "$SEQ" --seed "$KD/admin.phrase" --lez-wallet "$AD/lez-wallet" --lez-password-file "$AD/lez.pass" \
  --faucet-home "$W/faucet" --public-only > "$W/fund-admin.out" 2> "$W/fund-admin.err" || { tail -n 20 "$W/fund-admin.err"; die "seqnet-fund --public-only (the admin)"; }
grep '^{' "$W/fund-admin.out" > "$R/lez/fund-admin.jsonl"
[ -s "$U/lez-wallet/wallet_config.json" ] || die "no LEZ wallet configuration from seqnet-fund"
jq -c -n --arg u0 "$USER_PUB0" --arg up0 "$USER_PRIV0" --arg a0 "$ADMIN_PUB0" --arg a1 "$ADMIN_ROLE" --arg a2 "$FREEZE_ROLE" \
  '{user: {public_0: $u0, private_0: $up0}, admin: {public_0: $a0, public_1_admin: $a1, public_2_freeze_authority: $a2}}' > "$M/public-accounts.json"
ok "the keystore's keys (relayer $RELAYER, depositor $DEPOSITOR, vault freeze authority $FREEZER); native LEZ: user $(jq -c -s '[.[] | {step, amount}]' "$R/lez/fund-user.jsonl"), admin $(jq -c -s '[.[] | {step, amount}]' "$R/lez/fund-admin.jsonl")"

# ---- somebody else's burn, the zone's first ------------------------------------------------------------------------
begin "the operator's own claim and burn: the zone's first burn is not the user's"
mkdir -p "$R/user"
F=("$B/ferrata" --seed "$KD/admin.phrase" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" --sequencer "$SEQ" \
   --lez-wallet "$AD/lez-wallet" --lez-password-file "$AD/lez.pass" --bridge-account "$BRIDGE")
OC=(claim --plaintext --i-accept-plaintext-links-deposit --leaf 0 --payer "$ADMIN_PUB0")
if ! u op-1-claim "${F[@]}" "${OC[@]}" --send --yes; then
  until="$(grep -o -E 'from Ethereum block [0-9]+' "$R/user/op-1-claim.txt" | head -n 1 | awk '{print $NF}')"
  [ -n "$until" ] || { tail -n 5 "$R/user/op-1-claim.txt"; die "the operator's claim (user/op-1-claim.txt)"; }
  n=$(( until - $(cast block-number --rpc-url "$RPC") + 1 )); [ "$n" -lt 1 ] && n=1
  cast rpc anvil_mine "$(printf '0x%x' "$n")" --rpc-url "$RPC" > /dev/null || die "anvil_mine"
  say "the claim's delay let pass on the fork's clock: $n blocks"
  u op-2-claim "${F[@]}" "${OC[@]}" --send --yes || { tail -n 5 "$R/user/op-2-claim.txt"; die "the operator's claim (user/op-2-claim.txt)"; }
  OP_CLAIM="$(wait_tx "$R/user/op-2-claim.txt")" || die "the operator's claim was not applied"
else
  OP_CLAIM="$(wait_tx "$R/user/op-1-claim.txt")" || die "the operator's claim was not applied"
fi
OP_FRESH="$(cast to-check-sum-address "0x$(od -An -N20 -tx1 /dev/urandom | tr -d ' \n')")"
u op-3-burn "${F[@]}" burn --from public --i-accept-public-account --account 0 --amount 0.001 --recipient "$OP_FRESH" --payer "$ADMIN_PUB0" --send --yes \
  || { tail -n 5 "$R/user/op-3-burn.txt"; die "the operator's burn (user/op-3-burn.txt)"; }
OP_BURN="$(wait_tx "$R/user/op-3-burn.txt")" || die "the operator's burn was not applied"
ok "the operator's claim $OP_CLAIM and burn $OP_BURN applied (0.001 ETH to $OP_FRESH): the zone's burn 0"

# ---- Basecamp ------------------------------------------------------------------------------------------------------
begin "Basecamp: the user's round trip and the admin's session in the mini-app, then the recovery in a second, empty Basecamp"
# Logos Core's Ethereum endpoint: anvil, and the block a LEZ record binds by its hash (eth-front.py: a fork writes a zero
# state root, so the attested block is the capture's). The admin's Freeze and Tick read that block's time.
ETH_FRONT="http://127.0.0.1:$FRONT_PORT"
python3 -I "$HERE/eth-front.py" "$FRONT_PORT" "$RPC" "$W/capture-*/header.rlp" > "$M/eth-front.log" 2>&1 &
FRONT=$!
trap 'kill "$FRONT" 2>/dev/null; cleanup' EXIT
for _ in $(seq 50); do [ "$(cast chain-id --rpc-url "$ETH_FRONT" 2>/dev/null)" = "$CHAIN" ] && break; sleep 0.2; done
[ "$(cast chain-id --rpc-url "$ETH_FRONT" 2>/dev/null)" = "$CHAIN" ] || die "the run's Ethereum front does not answer ($(tail -n 2 "$M/eth-front.log"))"
mkdir -p "$W/relayer-inbox" "$W/relayer-state" "$W/basecamp-home-1" "$W/basecamp-home-2" "$M/recover"
CHAIN_URL=""
{
  for v in REPO R W B M U RPC CHAIN SEQ VAULT FROM CID GS G16 CPB_ID REL_ID BRIDGE ATTEST SA DEPLOYER RELAYER DEPOSITOR FREEZER \
           FRESH CHAIN_URL ETH_FRONT KD PROVE WRAP R0VM LT ZONE DEPLOYMENT CROWN_ADMIN CROWN_FREEZE_AUTHORITY ADMIN_PUB0 USER_PUB0 USER_PRIV0; do
    printf '%s=%q\n' "$v" "${!v}"; done
  printf 'GSEQ=\nGD=\nRL=\nGWP=\n'
  printf 'D=(%s)\n' "$(printf '%q ' "${D[@]}")"
  printf 'CI_RT_LEZ_HOME=%q\nCI_RT_R0VM31=%q\nPROVER_IN_JOURNAL=%q\n' "${CI_RT_LEZ_HOME:-}" "${CI_RT_R0VM31:-}" "${PROVER_IN_JOURNAL:-}"
  printf 'export CROWN_ADMIN CROWN_FREEZE_AUTHORITY\n'
} > "$W/bc041.env"
RELAYER_ARGS="$(jq -c -n --arg rpc "$RPC" --arg v "$VAULT" --arg c "$CHAIN" --arg f "$FROM" --arg st "$W/relayer-state" --arg me "$RELAYER" \
  --arg wrap "$WRAP" --arg inbox "$W/relayer-inbox" \
  '{args: ["--eth-rpc", $rpc, "--vault", $v, "--chain-id", $c, "--from-block", $f, "--state", $st, "--send-via", "logos", "--from", $me,
           "--approval-timeout", "3600", "--confirmations", "1", "--wrap-command", $wrap, "run", "--inbox", $inbox, "--poll-secs", "5"]}')"
RELAYER_CFG="$(jq -c -n --arg a "$RELAYER" --arg inbox "$W/relayer-inbox" --arg p "$B/release.bin" \
  '{module: "ferrata_relayer_module", address: $a, inbox: $inbox, release_program: $p, wait_s: 5400}')"
# lez_core's wallet: made in Basecamp (lez_core create_new, then restore_storage from the phrase) with this
# configuration (the zone's sequencer: seqnet-fund's), a fresh storage path and a random password of the host's.
lezcore_dir() { rm -rf "$1"; ( umask 077; mkdir -p "$1" ); cp "$U/lez-wallet/wallet_config.json" "$1/wallet_config.json"; printf '%s' "$1"; }
( cd "$BC_ROOT" && find modules plugins -maxdepth 2 -name manifest.json | sort | while read -r f; do printf '%s %s\n' "$f" "$(jq -c '{name, version}' "$f")"; done; cat VERSIONS ) > "$M/modules-root.txt" 2>&1
CORE1="keystore_module signer_manager_module eth_rpc_module fee_module tx_sender_module evm_keystore_cli lez_core ferrata_relayer_module ferrata_bridge_module"
basecamp() {   # basecamp N HOME OUT TEST [VAR=VALUE...]
  # FERRATA_DEPLOYMENTS: the vault the person running Logos Core lets the module send to (send.rs, as ../hook.sh sets it;
  # without it deposit 1 was refused before anything was asked, abc-3). FERRATA_DEPLOYMENT: the zone's deployment.
  # The test framework waits 15 s for Basecamp to open its inspector; a busy machine may need more. Nothing has been done
  # by then: it is started again, with an empty home.
  local n="$1" home="$2" out="$3" t="$4" try rc; shift 4
  for try in 1 2 3 4 5 6; do
  rm -rf "$home"; mkdir -p "$home"
  ( cd "$HERE" && env -u RISC0_DEV_MODE -u FERRATA_SEQUENCER -u FERRATA_ETH_RPC -u FERRATA_VAULT -u FERRATA_FROM_BLOCK \
      -u FERRATA_BRIDGE_ACCOUNT RISC0_SERVER_PATH="$R0VM_MOD" PATH="$(dirname "$R0VM"):$PATH" RAYON_NUM_THREADS=5 FERRATA_RPC_PACE_MS=0 \
      TMPDIR="$LT" HOME="$home" QML_INSPECTOR_PORT="$INSPECTOR_PORT" LOGOS_TEST_TIMEOUT="${BC041_TEST_TIMEOUT:-36000}" \
      FERRATA_DEPLOYMENTS="$CHAIN:$VAULT" FERRATA_DEPLOYMENT="$DEPLOYMENT" BASECAMP_OUT="$out" BC041_ENV="$W/bc041.env" BC041_OPS="bash $HERE/ops.sh" \
      BC041_RELAYER_CFG="$RELAYER_CFG" BC041_LEZCORE_PASSWORD_FILE="$KD/lezcore.pass" BC041_USER_PHRASE_FILE="$KD/user.phrase" "$@" \
      "$BC_DEV/bin/logos-basecamp-dev" --module "$BC_UI" --modules-dir "$BC_ROOT" --width 1440 --height 1300 --test "$HERE/$t" ) > "$out/basecamp-run.log" 2>&1
  rc=$?
  grep -q '^Inspector not available' "$out/basecamp-run.log" || return $rc
  say "Basecamp $n was not up within the test framework's 15 s (start $try)"; sleep 5
  done
  return $rc
}
say "Basecamp: $(readlink -f "$BC_DEV" | cut -c1-80); the round trip in it (inspector port $INSPECTOR_PORT)"
t0=$(date +%s)
basecamp 1 "$W/basecamp-home-1" "$M" run.mjs BASECAMP_CORE="$CORE1" BASECAMP_APPS=evm_signer_ui \
  BC041_LEZCORE_DIR="$(lezcore_dir "$KD/lezcore-1")" BC041_RELAYER_ARGS="$RELAYER_ARGS" BC041_ADMIN_PHRASE_FILE="$KD/admin.phrase" \
  BC041_KEYFILES="$KD/eth-1.key $KD/eth-2.key $KD/eth-4.key" BC041_PASSWORD_FILE="$KD/keystore.pass"
brc=$?
say "Basecamp 1 (round trip): exit $brc in $(( $(date +%s) - t0 )) s: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$M/basecamp-run.log" | tr '\n' ' ')"
grep -E '✓|✗|check failed|not run:' "$M/basecamp-run.log" | cut -c1-300 | head -80 >> "$R/basecamp-steps.txt"
# Kept and resumed (BC041_KEEP=1), as e2e/basecamp041/hook.sh does: the zone, the fork and the proofs stay; this hook
# waits for $W/resume.request (its first line: the first step to run again, a prefix of its title) or $W/stop.request,
# then runs the test again in a new Basecamp from that step (run.mjs: BC041_RESUME_FROM; its first five steps, the
# set-up and the user's open, run every time) with the state the last Basecamp saved. Records in basecamp/resume-N/.
last_out="$M"; n=0
while [ "$brc" != 0 ] && [ "${BC041_KEEP:-0}" = 1 ]; do
  n=$((n + 1)); [ "$n" -le "${BC041_KEEP_TRIES:-3}" ] || break
  failed_step="$(grep -o '"step":"[^"]*","ok":false' "$last_out/events.jsonl" 2>/dev/null | tail -n 1 | sed 's/^"step":"//; s/","ok":false$//')"
  [ -s "$last_out/state.json" ] || { say "not kept: no step passed in $last_out"; break; }
  rm -f "$W/resume.request" "$W/stop.request"
  printf '%s\n' "kept: Basecamp failed at \"$failed_step\" ($last_out)" \
    "to run it again: the first step to run (a prefix of its title) as the first line of $W/resume.request; to end: touch $W/stop.request" > "$W/KEPT"
  say "kept after \"$failed_step\" failed: waiting for $W/resume.request or $W/stop.request"
  waited=0
  while [ ! -f "$W/resume.request" ] && [ ! -f "$W/stop.request" ] && [ "$waited" -lt "${BC041_KEEP_WAIT_S:-7200}" ]; do sleep 10; waited=$((waited + 10)); done
  [ -f "$W/resume.request" ] || { say "not resumed (stop asked, or the wait passed)"; break; }
  from="$(head -n 1 "$W/resume.request")"; rm -f "$W/resume.request" "$W/KEPT"
  out="$M/resume-$n"; mkdir -p "$out" "$W/basecamp-home-1-$n"
  { echo "resumed $(date -u +%FT%TZ): \"$failed_step\" had failed in basecamp${last_out#"$M"}"
    echo "first step run again: $from"
    echo "tree: $(git -C "$REPO" rev-parse HEAD); changed since: $(git -C "$REPO" status --short -- e2e/basecamp041 modules | tr '\n' ' ')"
    ( cd "$HERE" && sha256sum run.mjs ops.sh hook.sh ); } > "$out/RESUMED.txt"
  say "resume $n: from \"$from\" (records in basecamp/resume-$n/)"
  basecamp 1 "$W/basecamp-home-1-$n" "$out" run.mjs BASECAMP_CORE="$CORE1" BASECAMP_APPS=evm_signer_ui \
    BC041_LEZCORE_DIR="$(lezcore_dir "$KD/lezcore-1-$n")" BC041_RELAYER_ARGS="$RELAYER_ARGS" BC041_ADMIN_PHRASE_FILE="$KD/admin.phrase" \
    BC041_KEYFILES="$KD/eth-1.key $KD/eth-2.key $KD/eth-4.key" BC041_PASSWORD_FILE="$KD/keystore.pass" \
    BC041_RESUME_FROM="$from" BC041_RESUME_STATE="$last_out/state.json"
  brc=$?
  say "Basecamp 1, resume $n: exit $brc: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$out/basecamp-run.log" | tr '\n' ' ')"
  grep -E '✓|✗|check failed|not run:' "$out/basecamp-run.log" | cut -c1-300 | head -80 | sed "s/^/resume $n: /" >> "$R/basecamp-steps.txt"
  last_out="$out"
done
rrc=skipped
rec_out="$M/recover"
if [ "$brc" = 0 ]; then
  t1=$(date +%s)
  basecamp 2 "$W/basecamp-home-2" "$rec_out" recover.mjs BASECAMP_CORE="eth_rpc_module lez_core ferrata_bridge_module" \
    BC041_LEZCORE_DIR="$(lezcore_dir "$KD/lezcore-2")" BC041_STATE="$last_out/state.json"
  rrc=$?
  say "Basecamp 2 (recovery, empty): exit $rrc in $(( $(date +%s) - t1 )) s: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$rec_out/basecamp-run.log" | tr '\n' ' ')"
  grep -E '✓|✗|check failed|not run:' "$rec_out/basecamp-run.log" | cut -c1-300 | head -40 >> "$R/basecamp-steps.txt"
fi

# ---- the records ---------------------------------------------------------------------------------------------------
"$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-end" --bridge-account "$BRIDGE" --attest-account "$ATTEST" > "$R/lez/transactions.tsv" 2> "$W/txs-end.err" || true
python3 -I "$REPO/e2e/seqnet/ethtxs.py" --rpc "$RPC" --vault-out "$REPO/vault/out" --from "$((FORK_BLOCK + 1))" \
  --names "deployer=$DEPLOYER,relayer=$RELAYER,user=$DEPOSITOR,vault=$VAULT,freeze authority=$FREEZER,Groth16 verifier=$G16" \
  > "$R/eth/transactions.tsv" 2> "$W/ethtxs.err" || say "ethtxs.py failed: $(tail -n 3 "$W/ethtxs.err")"
# No process of a chain service ran (the run's own check, beside the module's call record).
{ echo "seqnet-chain in the tools: $([ -e "$B/seqnet-chain" ] && echo yes || echo no)"; echo "seqnet-chain processes at the end: $(pgrep -c -x seqnet-chain || true)"; } > "$M/no-chain-service.txt"
find "$R" -type f \( -name '*.log' -o -name '*.json' -o -name '*.jsonl' -o -name '*.txt' -o -name '*.tsv' \) -exec sed -i \
  -e "s#$LT/#<short-tmp>/#g" -e "s#$KD/#<key-dir>/#g" -e "s#$W/#<work>/#g" -e "s#$B/#<tools>/#g" -e "s#$REPO/#<repo>/#g" \
  -e "s#$BC_ROOT/#<modules-root>/#g" -e "s#$(getent passwd "$(id -u)" | cut -d: -f6)/#<home>/#g" {} + 2>/dev/null || true
leaks=""; searched=0
for f in "$KD"/eth-1.key "$KD"/eth-2.key "$KD"/eth-4.key "$KD"/keystore.pass "$KD"/lezcore.pass "$KD"/user.phrase "$KD"/admin.phrase "$U"/lez.pass; do
  [ -s "$f" ] || continue
  searched=$(( searched + 1 ))
  l="$(grep -rlF -f <(grep -v '^[[:space:]]*$' "$f") "$R" 2>/dev/null)"; [ -z "$l" ] || leaks="$leaks $l"
done
[ -z "$leaks" ] || die "a secret is in the records:$leaks"
echo "no key, phrase or password of the run found in the records ($searched secret files searched, $(find "$R" -type f | wc -l) files)" > "$R/secrets-check.txt"
[ "$brc" = 0 ] || die "the round trip in Basecamp failed (basecamp/basecamp-run.log, basecamp/events.jsonl)"
[ "$rrc" = 0 ] || die "the recovery in the second Basecamp failed (basecamp/recover/basecamp-run.log)"
ok "$(grep -c '✓' "$M/basecamp-run.log") steps passed in the round trip's Basecamp, $(grep -c '✓' "$rec_out/basecamp-run.log") in the recovery's"
say "hook done"
