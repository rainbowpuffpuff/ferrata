#!/usr/bin/env bash
# RFP-022 Usability #1 and #2 on LEZ v0.4.1 (e2e/basecamp041/README.md): the mini-app clicked inside ONE headless Logos
# Basecamp, with real proofs, its Ethereum side through Logos's own modules and approval app, the release through
# ferrata_relayer_module. The round trip's hook (FERRATA_CI_RT_HOOK) when e2e/basecamp041/run.sh runs cli/v040/roundtrip.sh:
#   fork, zone, vault  scripts/ci/sequencer-roundtrip-hook.sh's own lines up to the verifier's replacement, which is NOT run:
#                      the vault keeps RISC Zero's Groth16 verifier 3.1.0 that DeployVault deployed, so every checkpoint
#                      and release the vault takes is a real proof
#   roles              the vault's freeze authority an account whose key keystore_module holds (FERRATA_FREEZE_AUTHORITY);
#                      the LEZ configuration's roles the crown's, held at the chain service's role gate
#   chain service      seqnet-chain --user: the zone's history, the session's seed and the LEZ role wallet (counted in
#                      the record: what it still does), no Ethereum key
#   Basecamp           logos-basecamp-dev (standalone mode, offscreen, its QML inspector on BC041_INSPECTOR_PORT) with the
#                      mini-app's install root and a --modules-dir root holding the send stack (eth_rpc_module, fee_module,
#                      keystore_module, signer_manager_module, tx_sender_module), evm_keystore_cli, evm_signer_ui, lez_core,
#                      ferrata_relayer_module and ferrata_bridge_module; e2e/basecamp041/roundtrip.mjs drives it (every user
#                      step a click in the mini-app, every Ethereum send a click in evm_signer_ui), then recover.mjs in a
#                      second Basecamp with an empty user directory (recovery from the seed)
#   between the clicks e2e/basecamp041/ops.sh: the operator's import, the fees, the checkpoint's real proof and its job
#                      for the relayer, the fork's clock, the LEZ role's approval, the chains read directly
# Proofs: real throughout (RISC0_DEV_MODE unset). The modules prove through RISC0_SERVER_PATH (BC041_R0VM: r0vm 3.1.0, on
# this PC's GPU when its lock is free); the checkpoint through BC041_PROVE (STARK, identity_p254, Groth16 wrap, verify).
# Inputs (run.sh): BC041_BASECAMP, BC041_UI, BC041_ROOT, BC041_SEQNET_CHAIN, BC041_SOCKETS (a short directory: Unix socket
# paths hold 107 bytes), BC041_KEYS (a directory 700 outside the repository: the run's key files and passwords),
# BC041_CHAIN_PORT, BC041_INSPECTOR_PORT, BC041_R0VM, BC041_PROVE, BC041_WRAP; CI_RT_ANVIL_PORT for anvil.
set -uo pipefail
REPO="$CI_RT_REPO"
HERE="$REPO/e2e/basecamp041"
stop_early() { echo "basecamp041 hook: $*" >&2; exit 1; }
BC_DEV="${BC041_BASECAMP:?}"; BC_UI="${BC041_UI:?}"; BC_ROOT="${BC041_ROOT:?}"; SEQNET_CHAIN="${BC041_SEQNET_CHAIN:?}"
LT="${BC041_SOCKETS:?}"; KD="${BC041_KEYS:?}"; CHAIN_PORT="${BC041_CHAIN_PORT:?}"; INSPECTOR_PORT="${BC041_INSPECTOR_PORT:?}"
R0VM_MOD="${BC041_R0VM:?}"; PROVE="${BC041_PROVE:?}"; WRAP="${BC041_WRAP:?}"
[ -x "$BC_DEV/bin/logos-basecamp-dev" ] || stop_early "no logos-basecamp-dev in $BC_DEV"
[ -d "$BC_UI/plugins" ] && [ -d "$BC_ROOT/modules" ] && [ -d "$BC_ROOT/plugins/evm_signer_ui" ] || stop_early "no install root or modules root"
for m in eth_rpc_module fee_module keystore_module signer_manager_module tx_sender_module evm_keystore_cli lez_core \
         ferrata_relayer_module ferrata_bridge_module; do [ -d "$BC_ROOT/modules/$m" ] || stop_early "the modules root has no $m"; done
[ -x "$SEQNET_CHAIN" ] && [ -r "$PROVE" ] && [ -x "$WRAP" ] && [ -x "$R0VM_MOD" ] || stop_early "seqnet-chain, the prover, the wrap or the modules' r0vm missing"
[ "$(stat -c %a "$KD")" = 700 ] || stop_early "$KD is not a directory of mode 700"
R0VM="${RISC0_SERVER_PATH:-$(command -v r0vm)}"
"$R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "r0vm ($R0VM) is not 3.1.0"
"$R0VM_MOD" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || stop_early "the modules' r0vm ($R0VM_MOD) is not 3.1.0"
CI_HOOK="$REPO/scripts/ci/sequencer-roundtrip-hook.sh"
MOCK_MARK="# The mock's runtime code"
grep -q "^$MOCK_MARK" "$CI_HOOK" || stop_early "$CI_HOOK has no line '$MOCK_MARK'"
# The accounts the run's keystore_module holds (anvil's published dev mnemonic, indexes 1 to 4): the relayer and the
# depositor are the CI hook's; the vault's freeze authority (DeployVault: FERRATA_FREEZE_AUTHORITY) the fourth.
FREEZER=0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65
export FERRATA_FREEZE_AUTHORITY="$FREEZER"
# The CI hook's fork, zone and vault steps, its helpers and its EXIT trap; it stops before the verifier's code is replaced.
eval "$(sed -n "1,/^$MOCK_MARK/p" "$CI_HOOK" | sed '$d')"
[ -n "${G16:-}" ] && [ -n "${REAL_CODEHASH:-}" ] || die "the CI hook's vault step did not run to the verifier"
G16_VERSION="$(cast call "$G16" 'VERSION()(string)' --rpc-url "$RPC" 2>/dev/null | tr -d '"')"
[ "$G16_VERSION" = 3.1.0 ] || die "the vault's verifier $G16 is not RISC Zero's 3.1.0 ($G16_VERSION)"
[ "$(call 'freezeAuthority()(address)' | lower)" = "$(echo "$FREEZER" | lower)" ] || die "the vault's freeze authority is not $FREEZER"
# seqnet-chain's stand-in prover (module.prove_release) is never asked in this run: the release is proven by the module.
MOCK="$G16"
jq --arg g "$G16" --arg h "$REAL_CODEHASH" '.label = "U.1/U.2 run: anvil forking Sepolia; RISC Zero Groth16 verifier 3.1.0 deployed by DeployVault and kept (real proofs)" | .groth16Verifier = $g | .groth16VerifierCodeHash = $h' \
  "$R/identity.json" > "$R/identity.json.tmp" && mv "$R/identity.json.tmp" "$R/identity.json"
ok "vault $VAULT (rule B, FerrataVaultV040), configId $CID, genesisState $GS; RISC Zero's Groth16 verifier $G16 (VERSION $G16_VERSION, code hash $REAL_CODEHASH) kept: real proofs only; freeze authority $FREEZER; checkpoint guest $CPB_ID, release guest $REL_ID"

M="$R/basecamp"; mkdir -p "$M"
CHAIN_URL="http://127.0.0.1:$CHAIN_PORT/"; CHAIN_PID=""
PIDS=()   # the gas drop's relayer and gateway (BC041_GASDROP=1)
bc041_finish() {
  curl -fsS -m 5 -d '{"method":"module.stop","params":{}}' "$CHAIN_URL" > /dev/null 2>&1 || true
  if [ -n "$CHAIN_PID" ]; then sleep 1; kill "$CHAIN_PID" 2>/dev/null; wait "$CHAIN_PID" 2>/dev/null; fi
  local p
  for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done
  for p in "${PIDS[@]}"; do wait "$p" 2>/dev/null; done
  if [ -n "${GD:-}" ]; then
    grep '^{' "$GD/relayer.out" > "$R/lez/gasdrop-relayer.jsonl" 2>/dev/null || true
    tail -n 40 "$GD/relayer.err" > "$R/lez/gasdrop-relayer-stderr-tail.txt" 2>/dev/null || true
    cp "$W/gateway.out" "$R/lez/gateway.log" 2>/dev/null || true
  fi
  return 0
}
trap 'bc041_finish; cleanup' EXIT

# ---- the run's keys and the chain service --------------------------------------------------------------------------
begin "keys and the chain service"
U="$W/user"; mkdir -p "$U"
printf '%s\n' "$PHRASE" > "$U/seed.txt"; printf 'ci-user\n' > "$U/lez.pass"; chmod 600 "$U/seed.txt" "$U/lez.pass"
# The Ethereum keys keystore_module will hold (imported by evm_keystore_cli inside Basecamp): files of mode 600 in KD,
# never in the records; the keystore's password and the LEZ role password random, made here.
( umask 077
  for i in 1 2 4; do cast wallet private-key --mnemonic "$ANVIL_MNEMONIC" --mnemonic-index "$i" | sed 's/^0x//' | tr -d '\n' > "$KD/eth-$i.key"; done
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$KD/keystore.pass"
  od -An -N16 -tx1 /dev/urandom | tr -d ' \n' > "$KD/lez-role.pass" )
for i in 1 2 4; do
  a="$(cast wallet address --private-key "0x$(cat "$KD/eth-$i.key")")"
  case $i in 1) [ "$a" = "$RELAYER" ] ;; 2) [ "$a" = "$DEPOSITOR" ] ;; 4) [ "$(echo "$a" | lower)" = "$(echo "$FREEZER" | lower)" ] ;; esac \
    || die "key $i is not the run's account ($a)"
done
# ---- BC041_GASDROP=1: the network's gas-drop relayer and the test network's gateway (RFP-022 U.5, Priv.7) -------------
# deploy/testnet041/miniapp-gasdrop-hook.sh's section "the network: its gas-drop relayer and its gateway", run unchanged
# by eval: gasdrop.sh's relayer (fresh keys under KEYROOT, its public /0 paid by the zone's faucet, its private /0 by
# gasdrop.sh fund), the gateway in front of the sequencer (/rpc, /relayer/gas-drop). The chain service and lez_core then
# read the zone through the gateway's /rpc (GSEQ), where the module finds the relayer; the user is funded by nobody.
GSEQ=""; GD=""; RL=""; GWP=""
if [ "${BC041_GASDROP:-0}" = 1 ]; then
  MINI="$REPO/deploy/testnet041/miniapp-gasdrop-hook.sh"
  for m in '^# ---- the network: its gas-drop relayer and its gateway' '^# ---- the mini-app'; do grep -q -- "$m" "$MINI" || die "$MINI has no line '$m'"; done
  GUEST="${BC041_GASDROP_GUEST:?BC041_GASDROP_GUEST: the ELF of gasdrop_31}"
  MB="${BC041_GASDROP_BIN:?BC041_GASDROP_BIN: a directory holding ferrata-gasdrop, the receipt checker of the gateway}"
  KEYROOT="$KD/gasdrop"; [ ! -e "$KEYROOT" ] || die "$KEYROOT exists"
  DROP="${BC041_DROP_AMOUNT:-50000000}"
  for f in ferrata ferrata-relayer seqnet-fund; do [ -x "$B/$f" ] || die "the tools lack $f (gasdrop.sh needs it)"; done
  "$MB/ferrata-gasdrop" check-job --help > /dev/null 2>&1 || die "$MB/ferrata-gasdrop has no check-job"
  free_port() { python3 -I -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
  eval "$(sed -n '/^# ---- the network: its gas-drop relayer and its gateway/,/^# ---- the mini-app/p' "$MINI")"
  [ -n "${GSEQ:-}" ] && [ -n "${RL:-}" ] || die "the gas drop's section set no gateway or relayer"
fi
SEQ_USER="${GSEQ:-$SEQ}"

# The chain service: the zone's history (imported roots, published burns), the session's seed (the bridge seed the module
# opens with), the LEZ role wallet behind its approval step; with --user it holds no Ethereum key. Its log names the
# user's keys: it stays in the work directory. FERRATA_RPC_PACE_MS=0 (here and in Basecamp): the zone's reads go to this
# run's own sequencer, not to a shared endpoint, so they are not paced (cli/src/lez.rs rpc_pace).
mkdir -p "$W/chain-inbox"
FERRATA_RPC_PACE_MS=0 "$SEQNET_CHAIN" --listen "127.0.0.1:$CHAIN_PORT" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" --from-block "$FROM" \
  --user "$DEPOSITOR" --sequencer "$SEQ_USER" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
  --bridge-account "$BRIDGE" --bridge-program "$B/ferrata_bridge.bin" --relayer-bin "$B/ferrata-relayer" --relayer "$RELAYER" \
  --relayer-state "$W/chain-relayer" --relayer-inbox "$W/chain-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
  --release-image-id "$REL_ID" --log "$W/chain-calls.raw.jsonl" --proofs real ${GSEQ:+--gas-drop-wait 3600} \
  --lez-role-key crown/admin --lez-role-key crown/freeze-authority --lez-role-password-file "$KD/lez-role.pass" > "$W/seqnet-chain.log" 2>&1 &
CHAIN_PID=$!
for _ in $(seq 180); do
  curl -fsS -m 2 -d '{"method":"module.info","params":{"lez_only":true}}' "$CHAIN_URL" > /dev/null 2>&1 && break
  kill -0 "$CHAIN_PID" 2>/dev/null || break; sleep 1
done
kill -0 "$CHAIN_PID" 2>/dev/null || { tail -n 20 "$W/seqnet-chain.log"; die "seqnet-chain did not start"; }
curl -fsS -m 10 -d '{"method":"module.session","params":{}}' "$CHAIN_URL" | jq -c '{holds_eth_key: .result.holds_eth_key, depositor: .result.depositor}' > "$M/chain-keys.json"
curl -fsS -m 10 -d '{"method":"module.role_gate","params":{}}' "$CHAIN_URL" | jq -c .result >> "$M/chain-keys.json"
[ "$(head -n 1 "$M/chain-keys.json" | jq -r .holds_eth_key)" = false ] || die "seqnet-chain holds an Ethereum key"
ok "keystore keys for the relayer $RELAYER, the depositor $DEPOSITOR and the freeze authority $FREEZER (files in the key directory); seqnet-chain: $(head -n 1 "$M/chain-keys.json")"

# ---- Basecamp ------------------------------------------------------------------------------------------------------
begin "Basecamp: the mini-app's round trip, then the recovery in a second, empty Basecamp"
mkdir -p "$W/relayer-inbox" "$W/relayer-state" "$W/basecamp-home-1" "$W/basecamp-home-2" "$M/recover"
lez_params() {  # a copy of the user's LEZ wallet (made from the seed by the chain service) for lez_core
  rm -rf "$1"; cp -r "$U/lez-wallet" "$1"
  jq -c -n --arg c "$1/wallet_config.json" --arg s "$1/storage.json" --arg p "$U/lez.pass" --arg b "$B/ferrata_bridge.bin" \
    '{via: "lez_core", wallet: {config: $c, storage: $s, password_file: $p}, program_bin: $b, probe_unauthorized: false}'
}
LEZ_PARAMS="$(lez_params "$W/lezcore-wallet")"
# What ops.sh and the tests read (no secret: the key and password files are named, never read into it).
{
  for v in REPO R W B M U RPC CHAIN SEQ VAULT FROM CID GS G16 CPB_ID REL_ID BRIDGE ATTEST SA DEPLOYER RELAYER DEPOSITOR FREEZER \
           FRESH CHAIN_URL KD PROVE WRAP R0VM LT GSEQ GD RL GWP; do printf '%s=%q\n' "$v" "${!v}"; done
  printf 'D=(%s)\n' "$(printf '%q ' "${D[@]}")"
  printf 'CI_RT_LEZ_HOME=%q\nCI_RT_R0VM31=%q\nPROVER_IN_JOURNAL=%q\n' "${CI_RT_LEZ_HOME:-}" "${CI_RT_R0VM31:-}" "${PROVER_IN_JOURNAL:-}"
} > "$W/bc041.env"
RELAYER_ARGS="$(jq -c -n --arg rpc "$RPC" --arg v "$VAULT" --arg c "$CHAIN" --arg f "$FROM" --arg st "$W/relayer-state" --arg me "$RELAYER" \
  --arg wrap "$WRAP" --arg inbox "$W/relayer-inbox" \
  '{args: ["--eth-rpc", $rpc, "--vault", $v, "--chain-id", $c, "--from-block", $f, "--state", $st, "--send-via", "logos", "--from", $me,
           "--approval-timeout", "3600", "--confirmations", "1", "--wrap-command", $wrap, "run", "--inbox", $inbox, "--poll-secs", "5"]}')"
RELAYER_CFG="$(jq -c -n --arg a "$RELAYER" --arg inbox "$W/relayer-inbox" --arg p "$B/release.bin" \
  '{module: "ferrata_relayer_module", address: $a, inbox: $inbox, release_program: $p, wait_s: 5400}')"
( cd "$BC_ROOT" && find modules plugins -maxdepth 2 -name manifest.json | sort | while read -r f; do printf '%s %s\n' "$f" "$(jq -c '{name, version}' "$f")"; done; cat VERSIONS ) > "$M/modules-root.txt" 2>&1
CORE1="keystore_module signer_manager_module eth_rpc_module fee_module tx_sender_module evm_keystore_cli lez_core ferrata_relayer_module ferrata_bridge_module"
# basecamp N HOME OUT TEST [VAR=VALUE...]: one headless Basecamp (its own user directory: the launcher's mktemp in TMPDIR).
basecamp() {
  local n="$1" home="$2" out="$3" t="$4"; shift 4
  # The gas drop's section exports the network relayer's settings (FERRATA_SEQUENCER and the others): not Basecamp's. Inherited,
  # ferrata_relayer_module, which has no LEZ wallet in this build, refuses to start (bc041-gd-1).
  ( cd "$HERE" && env -u RISC0_DEV_MODE -u FERRATA_SEQUENCER -u FERRATA_ETH_RPC -u FERRATA_VAULT -u FERRATA_FROM_BLOCK \
      -u FERRATA_BRIDGE_ACCOUNT RISC0_SERVER_PATH="$R0VM_MOD" PATH="$(dirname "$R0VM"):$PATH" RAYON_NUM_THREADS=5 FERRATA_RPC_PACE_MS=0 \
      TMPDIR="$LT" HOME="$home" QML_INSPECTOR_PORT="$INSPECTOR_PORT" LOGOS_TEST_TIMEOUT="${BC041_TEST_TIMEOUT:-36000}" \
      FERRATA_DEPLOYMENTS="$CHAIN:$VAULT" BASECAMP_OUT="$out" BC041_ENV="$W/bc041.env" BC041_OPS="bash $HERE/ops.sh" \
      BC041_RELAYER_CFG="$RELAYER_CFG" "$@" \
      "$BC_DEV/bin/logos-basecamp-dev" --module "$BC_UI" --modules-dir "$BC_ROOT" --width 1440 --height 1300 --test "$HERE/$t" ) > "$out/basecamp-run.log" 2>&1
}
say "Basecamp: $(readlink -f "$BC_DEV" | cut -c1-80); the round trip in it (inspector port $INSPECTOR_PORT)"
t0=$(date +%s)
basecamp 1 "$W/basecamp-home-1" "$M" roundtrip.mjs BASECAMP_CORE="$CORE1" BASECAMP_APPS=evm_signer_ui \
  BC041_LEZ_PARAMS="$LEZ_PARAMS" BC041_RELAYER_ARGS="$RELAYER_ARGS" \
  BC041_KEYFILES="$KD/eth-1.key $KD/eth-2.key $KD/eth-4.key" BC041_PASSWORD_FILE="$KD/keystore.pass"
brc=$?
say "Basecamp 1 (round trip): exit $brc in $(( $(date +%s) - t0 )) s: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$M/basecamp-run.log" | tr '\n' ' ')"
grep -E '✓|✗|check failed|not run:' "$M/basecamp-run.log" | cut -c1-300 | head -80 >> "$R/basecamp-steps.txt"
# Kept and resumed (BC041_KEEP=1): a step that fails late does not cost the whole run again. The zone, the fork, the
# chain service, the relayer's state and the proofs stay as they are; this hook waits for $W/resume.request (its first
# line: the first step to run again, a prefix of its title) or $W/stop.request, then runs the test again in a new
# Basecamp from that step (roundtrip.mjs: BC041_RESUME_FROM, the state the last Basecamp saved after its last passing
# step). Each resumed Basecamp's records are in basecamp/resume-N/, with RESUMED.txt: what failed before, the step it
# started from, the tree and the test's hashes.
last_out="$M"; n=0
while [ "$brc" != 0 ] && [ "${BC041_KEEP:-0}" = 1 ]; do
  n=$((n + 1)); [ "$n" -le "${BC041_KEEP_TRIES:-3}" ] || break
  failed_step="$(grep -o '"step":"[^"]*","ok":false' "$last_out/events.jsonl" 2>/dev/null | tail -n 1 | sed 's/^"step":"//; s/","ok":false$//')"
  [ -s "$last_out/state.json" ] || { say "not kept: no step passed in $last_out"; break; }
  rm -f "$W/resume.request" "$W/stop.request"
  printf '%s\n' "kept: Basecamp failed at \"$failed_step\" ($last_out)" \
    "to run it again: the first step to run (a prefix of its title) as the first line of $W/resume.request; to end: touch $W/stop.request" > "$W/KEPT"
  say "kept after \"$failed_step\" failed: the zone, the fork and the chain service stay up; waiting for $W/resume.request or $W/stop.request"
  waited=0
  while [ ! -f "$W/resume.request" ] && [ ! -f "$W/stop.request" ] && [ "$waited" -lt "${BC041_KEEP_WAIT_S:-14400}" ]; do sleep 10; waited=$((waited + 10)); done
  [ -f "$W/resume.request" ] || { say "not resumed (stop asked, or ${BC041_KEEP_WAIT_S:-14400} s passed)"; break; }
  from="$(head -n 1 "$W/resume.request")"; rm -f "$W/resume.request" "$W/KEPT"
  out="$M/resume-$n"; mkdir -p "$out"
  { echo "resumed $(date -u +%FT%TZ): \"$failed_step\" had failed in ${last_out#"$M"}/ (basecamp${last_out#"$M"})"
    echo "first step run again: $from"
    echo "tree: $(git -C "$REPO" rev-parse HEAD); changed since: $(git -C "$REPO" status --short -- e2e/basecamp041 modules | tr '\n' ' ')"
    ( cd "$HERE" && sha256sum roundtrip.mjs ops.sh hook.sh ); } > "$out/RESUMED.txt"
  say "resume $n: from \"$from\" (records in basecamp/resume-$n/)"
  basecamp 1 "$W/basecamp-home-1" "$out" roundtrip.mjs BASECAMP_CORE="$CORE1" BASECAMP_APPS=evm_signer_ui \
    BC041_LEZ_PARAMS="$LEZ_PARAMS" BC041_RELAYER_ARGS="$RELAYER_ARGS" \
    BC041_KEYFILES="$KD/eth-1.key $KD/eth-2.key $KD/eth-4.key" BC041_PASSWORD_FILE="$KD/keystore.pass" \
    BC041_RESUME_FROM="$from" BC041_RESUME_STATE="$last_out/state.json"
  brc=$?
  say "Basecamp 1, resume $n: exit $brc: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$out/basecamp-run.log" | tr '\n' ' ')"
  grep -E '✓|✗|check failed|not run:' "$out/basecamp-run.log" | cut -c1-300 | head -80 | sed "s/^/resume $n: /" >> "$R/basecamp-steps.txt"
  last_out="$out"
done
rrc=skipped
# BC041_GASDROP=1 (rows U.5, Priv.7): the run ends after the burn; no recovery in a second Basecamp.
# Kept as Basecamp 1 is (BC041_KEEP=1): a failed recovery runs again, on request, in another new, empty Basecamp
# (basecamp/recover-N/, with RESUMED.txt); the zone and the fork stay as they are.
rec_out="$M/recover"
if [ "$brc" = 0 ] && [ "${BC041_GASDROP:-0}" != 1 ]; then
  t1=$(date +%s)
  basecamp 2 "$W/basecamp-home-2" "$rec_out" recover.mjs BASECAMP_CORE="eth_rpc_module lez_core ferrata_bridge_module" \
    BC041_LEZ_PARAMS="$(lez_params "$W/lezcore-wallet-2")"
  rrc=$?
  say "Basecamp 2 (recovery, empty): exit $rrc in $(( $(date +%s) - t1 )) s: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$rec_out/basecamp-run.log" | tr '\n' ' ')"
  grep -E '✓|✗|check failed|not run:' "$rec_out/basecamp-run.log" | cut -c1-300 | head -40 >> "$R/basecamp-steps.txt"
  n2=1
  while [ "$rrc" != 0 ] && [ "${BC041_KEEP:-0}" = 1 ] && [ "$n2" -le "${BC041_KEEP_TRIES:-3}" ]; do
    n2=$((n2 + 1))
    rm -f "$W/resume.request" "$W/stop.request"
    printf '%s\n' "kept: the recovery's Basecamp failed (${rec_out#"$M"/})" \
      "to run it again in another new, empty Basecamp: touch $W/resume.request; to end: touch $W/stop.request" > "$W/KEPT"
    say "kept after the recovery failed; waiting for $W/resume.request or $W/stop.request"
    waited=0
    while [ ! -f "$W/resume.request" ] && [ ! -f "$W/stop.request" ] && [ "$waited" -lt "${BC041_KEEP_WAIT_S:-14400}" ]; do sleep 10; waited=$((waited + 10)); done
    [ -f "$W/resume.request" ] || { say "the recovery not run again (stop asked, or ${BC041_KEEP_WAIT_S:-14400} s passed)"; break; }
    rm -f "$W/resume.request" "$W/KEPT"
    prev="$rec_out"; rec_out="$M/recover-$n2"; mkdir -p "$rec_out" "$W/basecamp-home-2-$n2"
    { echo "recovery run again $(date -u +%FT%TZ) in another new, empty Basecamp: the one before failed (${prev#"$M"/})"
      echo "tree: $(git -C "$REPO" rev-parse HEAD); changed since: $(git -C "$REPO" status --short -- e2e/basecamp041 modules | tr '\n' ' ')"
      ( cd "$HERE" && sha256sum recover.mjs ops.sh hook.sh ); } > "$rec_out/RESUMED.txt"
    t1=$(date +%s)
    basecamp 2 "$W/basecamp-home-2-$n2" "$rec_out" recover.mjs BASECAMP_CORE="eth_rpc_module lez_core ferrata_bridge_module" \
      BC041_LEZ_PARAMS="$(lez_params "$W/lezcore-wallet-2-$n2")"
    rrc=$?
    say "Basecamp 2 (recovery, try $n2): exit $rrc in $(( $(date +%s) - t1 )) s: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$rec_out/basecamp-run.log" | tr '\n' ' ')"
    grep -E '✓|✗|check failed|not run:' "$rec_out/basecamp-run.log" | cut -c1-300 | head -40 | sed "s/^/recovery try $n2: /" >> "$R/basecamp-steps.txt"
  done
fi

# ---- the records ---------------------------------------------------------------------------------------------------
"$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-end" --bridge-account "$BRIDGE" --attest-account "$ATTEST" > "$R/lez/transactions.tsv" 2> "$W/txs-end.err" || true
python3 -I "$REPO/e2e/seqnet/ethtxs.py" --rpc "$RPC" --vault-out "$REPO/vault/out" --from "$((FORK_BLOCK + 1))" \
  --names "deployer=$DEPLOYER,relayer=$RELAYER,user=$DEPOSITOR,vault=$VAULT,freeze authority=$FREEZER,Groth16 verifier=$G16" \
  > "$R/eth/transactions.tsv" 2> "$W/ethtxs.err" || say "ethtxs.py failed: $(tail -n 3 "$W/ethtxs.err")"
# The chain service's calls, its log's key material left out (it names the user's keys: kept in the work directory).
jq -c 'del(.params.password?, .params.phrase?, .result.bridge_seed?)' "$W/chain-calls.raw.jsonl" > "$M/chain-calls.jsonl" 2>/dev/null || true
# No machine paths, no key directory in the records.
find "$R" -type f \( -name '*.log' -o -name '*.json' -o -name '*.jsonl' -o -name '*.txt' -o -name '*.tsv' \) -exec sed -i \
  -e "s#$LT/#<short-tmp>/#g" -e "s#$KD/#<key-dir>/#g" -e "s#$W/#<work>/#g" -e "s#$B/#<tools>/#g" -e "s#$REPO/#<repo>/#g" \
  -e "s#$BC_ROOT/#<modules-root>/#g" -e "s#$(getent passwd "$(id -u)" | cut -d: -f6)/#<home>/#g" {} + 2>/dev/null || true
# No key and no password in the records: each secret file's content searched for (only file names are printed).
leaks=""; searched=0
for f in "$KD"/eth-1.key "$KD"/eth-2.key "$KD"/eth-4.key "$KD"/keystore.pass "$KD"/lez-role.pass "$U"/seed.txt "$U"/lez.pass \
         "$KD"/gasdrop/seed.txt "$KD"/gasdrop/lez.pass; do
  [ -s "$f" ] || continue
  searched=$(( searched + 1 ))
  l="$(grep -rlF -f <(grep -v '^[[:space:]]*$' "$f") "$R" 2>/dev/null)"; [ -z "$l" ] || leaks="$leaks $l"   # no empty pattern
done
[ -z "$leaks" ] || die "a secret is in the records:$leaks"
echo "no key, seed or password of the run found in the records ($searched secret files searched, $(find "$R" -type f | wc -l) files)" > "$R/secrets-check.txt"
[ "$brc" = 0 ] || die "the round trip in Basecamp failed (basecamp/basecamp-run.log, basecamp/events.jsonl)"
if [ "${BC041_GASDROP:-0}" = 1 ]; then
  ok "$(grep -c '✓' "$last_out/basecamp-run.log") steps passed in the Basecamp of the gas drop's run (basecamp${last_out#"$M"}) (it ends after the burn: no checkpoint, no release, no recovery)"
else
  [ "$rrc" = 0 ] || die "the recovery in the second Basecamp failed (basecamp/${rec_out#"$M"/}/basecamp-run.log)"
  ok "$(grep -c '✓' "$last_out/basecamp-run.log") steps passed in the round trip's Basecamp (basecamp${last_out#"$M"}), $(grep -c '✓' "$rec_out/basecamp-run.log") in the recovery's (basecamp/${rec_out#"$M"/})"
fi
say "hook done"
