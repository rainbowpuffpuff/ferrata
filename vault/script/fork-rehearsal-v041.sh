#!/usr/bin/env bash
# The LEZ v0.4.1 redeployment's vault (deploy/testnet/V041-REDEPLOY.md §3.7, ADR 0067: LEZ v0.4.1 is a selector tag of
# v0.4.0's generation) rehearsed on an anvil fork of Sepolia with real proofs: FerrataVaultV040 pinning the post-F-1
# checkpoint_b_lez040 and checkpoint_lez040 and release_31 — v0.4.0's programs, kept on v0.4.1 — deployed by
# script/deploy_core.py (the code deploy_sepolia.py runs) from a configuration naming v0.4.1's bridge build
# (deploy_core.py's LEZ041_BRIDGES), then on that vault the three-argument submission naming its prover,
# finalisation, the releases, the prover's claimOwed and a refused replay, as script/fork-rehearsal-v040-f1.sh
# rehearses the v0.4.0 redeploy's. The proofs are the v0.4.1 zone round trip's own
# (e2e/runs/zone-bridge-v041: four v0.4.1 sequencers on Logos Blockchain 0.4.0, every signature bound to the chain's
# zone; its checkpoint was proven once, in the run itself, by the run's deployer — the journal's word 17), its vault
# fixture test/real/fixtures/zone-bridge-v041.json. No key is used and nothing is sent to Sepolia: anvil reads
# Sepolia's state over RPC and keeps every transaction to itself; the accounts are impersonated on the fork. Its
# record is vault/results/fork-rehearsal-v041-f1/ (deploy/testnet/v040-gates.py --tag v0.4.1, its post-f1-rehearsal
# gate, reads it).
#
#   script/fork-rehearsal-v041.sh <log directory>       FERRATA_FORK_URL: a public Sepolia RPC (default publicnode);
#                                                       FERRATA_FORK_PORT (default 8545)
#
#   1. The parameters, filled as V041-REDEPLOY.md §3.7 fills script/params/sepolia-v040.template.json (the template
#      is v0.4.0's, kept), from the recorded v0.4.1 zone e2e/runs/zone-bridge-v041: its bridge configuration
#      (lezConfig, from session A; its hash is the run's configId) naming the vault its identity records and v0.4.1's
#      bridge build, its genesis state, nMin 4, tMin 3, its LEZ definitions; the template's post-F-1 programs.
#   2. script/fork_deploy.py: deploy_core.py's own checks against the endpoint, then its --dry deployment on its anvil
#      fork of the endpoint (rule (B), gas rule eip8037, capped defaults, RISC Zero's Groth16 verifier 3.1.0 behind its
#      emergency stop with the owner renounced, a freeze authority and a watcher, FERRATA_VAULT_CONTRACT=FerrataVaultV040,
#      the vault on --expect-vault) and its read-back. The fork stays up for what follows. The deployer is the zone
#      run's (a keyless label's address, nonce 0 on Sepolia), so the vault lands at the address the zone's
#      configuration and proofs bind; it is funded on the fork only.
#   3. The round trip on that fork (script/RehearsalV041F1.s.sol, fixture test/real/fixtures/zone-bridge-v041.json):
#      the binding checked (an 18-word journal whose word 17 names the prover, the run's own deployer — the fixture
#      has no prover field, so the journal is where the script takes it from, after the shell held it equal to the
#      run's identity); the run's two deposits; the two-argument form and another prover refused;
#      submitCandidate(c, prover, seal) sent by a relayer that is not the prover; internal review F-1's sequence: a
#      watcher cancels it and sends the same seal again, naming itself (refused) and the proof's prover (accepted);
#      final after Δ = 1 h (finalizeAttested); releases frozen by the freeze authority and a release refused;
#      unfrozen; both releases paid with their release_31 seals (the fixture's amounts), each fee owed to the prover and
#      nothing to the relayer or the watcher; a replay refused (NullifierAlreadyUsed); the prover's claimOwed, its
#      balance checked on the fork.
#   4. Decision D1 (a) against a forgery (the verifier's code replaced on the fork by STOP, which accepts every seal):
#      a watcher's pause refuses a forged checkpoint; a freeze refuses a forged release; lifted, the forgery is paid.
# Prints FORK REHEARSAL 31 OK at the end; <log directory>/transcript.txt has every step with its gas, transactions and
# time; run.json the tools, the fork's block and the sha256 of the files it names. The record vault/results/
# fork-rehearsal-v041-f1/ is params.json, deploy.txt, deployment.json, transcript.txt and run.json of a run, the deploy
# tool's network journal (deploy-logs/*/*/net/journal.jsonl, events.jsonl), and a README.md written from that run.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
cd "$here"
export FOUNDRY_DISABLE_NIGHTLY_WARNING=1
[ $# = 1 ] || { echo "usage: script/fork-rehearsal-v041.sh <log directory>" >&2; exit 2; }
mkdir -p "$1"
logs="$(cd "$1" && pwd)"
run=../e2e/runs/zone-bridge-v041
fixture=test/real/fixtures/zone-bridge-v041.json
template=script/params/sepolia-v040.template.json
fork_url="${FERRATA_FORK_URL:-https://ethereum-sepolia-rpc.publicnode.com}"
port="${FERRATA_FORK_PORT:-8545}"
rpc="http://127.0.0.1:$port"
name=fork-v041-f1
T="$logs/transcript.txt"; : > "$T"; started="$(date -u +%FT%TZ)"; t0="$(date +%s)"
mkdir -p deployments
say() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$T"; }
die() { say "STOP: $*"; exit 1; }
pidfile="$logs/anvil.pid"; rm -f "$pidfile"
cleanup() {
  local pid; [ -s "$pidfile" ] || return 0; pid="$(cat "$pidfile")"
  kill "$pid" 2>/dev/null || return 0
  for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || return 0; sleep 0.5; done
  kill -9 "$pid" 2>/dev/null || true
}
trap cleanup EXIT
! cast chain-id --rpc-url "$rpc" > /dev/null 2>&1 || die "something already answers on $rpc"
for t in jq cast forge anvil python3; do command -v "$t" > /dev/null || die "no $t"; done
py() { python3 -I "$@"; }

# 1. The parameters, and what the proofs bind
[ "$(jq -r '.seal[0:10]' "$fixture")" = 0xe71e6620 ] || die "$fixture is not proven under RISC Zero 3.1"
ids="$(py -c 'import sys; sys.path.insert(0, "script"); import deploy_core as c
print(c.IDS_31["checkpoint_b_lez040"], c.IDS_31["checkpoint_lez040"], c.IDS_31["release"])')"
read -r idb ida idr <<< "$ids"
[ "$(jq -r .checkpointImageIdB "$template")" = "$idb" ] && [ "$(jq -r .checkpointImageIdA "$template")" = "$ida" ] &&
  [ "$(jq -r .releaseImageId "$template")" = "$idr" ] || die "$template does not pin deploy_core.py's post-F-1 programs"
[ "$(jq -r .imageId "$fixture")" = "$idb" ] || die "the fixture is not a proof of the post-F-1 checkpoint_b_lez040 $idb"
[ "$(jq -r .releaseImageId "$fixture")" = "$idr" ] || die "the fixture's releases are not release_31's"
vault_expected="$(jq -r .vault "$run/identity.json")"
deployer="$(jq -r .deployer "$run/identity.json")"
jq --arg vault "$vault_expected" --slurpfile s "$run/lez/session-a/session-a.json" --slurpfile p "$run/params.json" \
  --arg src "fork-rehearsal-v041.sh: script/params/sepolia-v040.template.json filled from e2e/runs/zone-bridge-v041 (lezConfig from lez/session-a/session-a.json, the vault from identity.json; genesisState, nMin, tMin, postingTimeframe and the LEZ definitions from params.json)" '
  ._source = $src
  | .lezConfig = {bedrockGenesisId: $s[0].bedrockGenesisId, channelId: $s[0].channel.id,
                  bridgeHeader: $s[0].bridge.header, bridgeImageId: $s[0].bridge.imageId,
                  evmChainId: $s[0].evmChainId, vault: $vault, attestationRootId: $s[0].attestationRootId,
                  salt: $s[0].salt}
  | .lezConfigId = $p[0].lezConfigId | .genesisState = $p[0].genesisState | .nMin = $p[0].nMin | .tMin = $p[0].tMin
  | .postingTimeframe = $p[0].postingTimeframe | .ethLezDefinition = $p[0].ethLezDefinition
  | .tokenLezDefinition = $p[0].tokenLezDefinition' "$template" > "$logs/params.json"
cid="$(py -c 'import json, sys; sys.path.insert(0, "script"); import deploy_core as c
print(c.config_id(json.load(open(sys.argv[1]))["lezConfig"]))' "$logs/params.json")"
[ "$cid" = "$(jq -r .lezConfigId "$logs/params.json")" ] || die "lezConfig's hash $cid is not the run's configId"
bridge="$(jq -r .lezConfig.bridgeImageId "$logs/params.json")"
py -c 'import sys; sys.path.insert(0, "script"); import deploy_core as c
sys.exit(0 if sys.argv[1] in c.LEZ041_BRIDGES else 1)' "$bridge" ||
  die "lezConfig names $bridge, not a recorded LEZ v0.4.1 bridge build (deploy_core.py's LEZ041_BRIDGES): this rehearsal is of a v0.4.1 zone"
journal="$(jq -r .journal "$fixture")"
[ "${#journal}" = $((2 + 18 * 64)) ] || die "the fixture's journal is not 18 words"
word() { echo "0x${journal:$((2 + $1 * 64)):64}"; }
[ "$(word 1)" = "$(printf '0x%064x' 11155111)" ] || die "the journal names another chain"
[ "$(word 2)" = "0x000000000000000000000000$(echo "${vault_expected:2}" | tr 'A-F' 'a-f')" ] || die "the journal names another vault"
[ "$(word 3)" = "$cid" ] || die "the journal names another configuration"
[ "$(word 17 | cut -c3-26)" = 000000000000000000000000 ] || die "the journal's word 17 is not twelve zero bytes and an address"
prover="$(cast to-check-sum-address "0x$(word 17 | cut -c27-66)")"
[ "$(echo "$prover" | tr 'A-F' 'a-f')" = "$(jq -r '.prover // .deployer' "$run/identity.json" | tr 'A-F' 'a-f')" ] ||
  die "the journal's prover is not the run's identity's"
say "parameters: $template filled from ${run#../} (lezConfig names v0.4.1's bridge build $bridge; its hash is the run's configId $cid; the vault $vault_expected); the post-F-1 checkpoint_b_lez040 $idb, checkpoint_lez040 $ida, release_31 $idr (v0.4.0's programs, kept on v0.4.1); the fixture's 18-word journal names this chain, vault and configuration, and word 17 the prover $prover (the run's own deployer, which proved the checkpoint itself)"

# Fork-only addresses (keccak of public labels: nobody holds their keys)
addr() { local h; h="$(cast keccak "$1")"; cast to-check-sum-address "0x${h:26:40}"; }
freeze="$(addr 'ferrata fork rehearsal v0.4.1 F-1: freeze authority')"
watcher="$(addr 'ferrata fork rehearsal v0.4.1 F-1: watcher')"
relayer="$(addr 'ferrata fork rehearsal v0.4.1 F-1: relayer')"
recipient="$(jq -r '.releases[0].recipient' "$fixture")"

# 2. The deployment: deploy_core.py's checks and its --dry deployment on its fork of the endpoint, kept running
py ../scripts/vault_libs.py check > "$logs/vault-libs.txt" 2>&1 || { cat "$logs/vault-libs.txt"; die "vault/lib is not as vault/lib.lock pins it"; }
# The contracts (DeployVault.s.sol reads the vault's and the library's artifacts); each forge script adds its own file.
forge build --skip test --skip script > "$logs/forge-build.txt" 2>&1 || { tail -n 20 "$logs/forge-build.txt"; die "forge build failed"; }
[ -s out/FerrataVaultV040.sol/FerrataVaultV040.json ] || die "no FerrataVaultV040 artifact after forge build"
rm -f "deployments/$name-fork.json"
s=$(date +%s)
py script/fork_deploy.py --verifier 3.1.0 --params "$logs/params.json" --freeze-authority "$freeze" --watchers "$watcher" \
  --expect-vault "$vault_expected" --deployer "$deployer" --rpc "$fork_url" --port "$port" --name "$name" \
  --logs "$logs/deploy-logs" --record "deployments/$name-fork.json" --pid-file "$pidfile" \
  --fund-wei 1000000000000000000000 2>&1 | sed "s#$fork_url#<rpc>#g" > "$logs/deploy.txt" ||
  { tail -n 30 "$logs/deploy.txt"; die "fork_deploy.py failed"; }
grep -q '^STOP' "$logs/deploy.txt" && { tail -n 30 "$logs/deploy.txt"; die "deploy_core.py stopped"; }
grep -Eq '^\s*vault contract\s+FerrataVaultV040\s*$' "$logs/deploy.txt" || die "the read-back names no FerrataVaultV040"
grep -q -- '--dry: 9 of 9 checks hold' "$logs/deploy.txt" || die "deploy_core.py's read-back did not hold"
cp "deployments/$name-fork.json" "$logs/deployment.json"
grep -E '^  FERRATA_SENT' "$logs/deploy.txt" | sed 's/^  //' | tee -a "$T" > /dev/null
say "deployed by deploy_core.py (checks against the endpoint, then its --dry deployment and read-back on its fork) in $(( $(date +%s) - s )) s: $(grep -c '^  FERRATA_SENT' "$logs/deploy.txt") transactions; the read-back: vault contract FerrataVaultV040, 9 of 9 checks hold"
chain="$(cast chain-id --rpc-url "$rpc")"
[ "$chain" = 11155111 ] || die "the fork is of chain $chain, not Sepolia"
blk="$(grep -o "fork of the endpoint at block [0-9]*" "$logs/deploy.txt" | head -n 1 | grep -o '[0-9]*$')"
[ -n "$blk" ] || die "deploy.txt names no fork block"
say "the fork: Sepolia at block $blk ($(cast block --rpc-url "$rpc" -f timestamp "$blk" | xargs -I{} date -u -d @{} +%FT%TZ)), as deploy_core.py chose it; now at block $(cast block-number --rpc-url "$rpc")"
vault="$(jq -r .vault "$logs/deployment.json")"; stop="$(jq -r .emergencyStop "$logs/deployment.json")"
g16="$(jq -r .groth16Verifier "$logs/deployment.json")"
c() { cast call --rpc-url "$rpc" "$@"; }
[ "$vault" = "$vault_expected" ] || die "vault at $vault, not $vault_expected"
[ "$(jq -r .complete "$logs/deployment.json")" = true ] && [ "$(jq -r .chainId "$logs/deployment.json")" = 11155111 ] || die "the record is not complete on Sepolia"
[ "$(c "$g16" 'VERSION()(string)')" = '"3.1.0"' ] || die "verifier version"
[ "$(c "$stop" 'owner()(address)')" = 0x0000000000000000000000000000000000000000 ] || die "the stop has an owner"
[ "$(c "$vault" 'verifier()(address)')" = "$stop" ] || die "the vault's verifier is not the stop"
[ "$(c "$vault" 'checkpointImageId()(bytes32)')" = "$idb" ] || die "the vault pins another rule (B) program"
[ "$(c "$vault" 'freezeAuthority()(address)')" = "$freeze" ] || die "freeze authority"
for a in "$deployer" "$freeze" "$watcher" "$relayer" "$prover"; do
  cast rpc --rpc-url "$rpc" anvil_impersonateAccount "$a" > /dev/null
  cast rpc --rpc-url "$rpc" anvil_setBalance "$a" 0x3635c9adc5dea00000 > /dev/null # 1000 ETH, on the fork only
done
say "deployer $deployer (the zone run's; nonce 0 on Sepolia), vault $vault (FerrataVaultV040, pins checkpoint_b_lez040), verifier $g16 3.1.0 behind the stop $stop (owner renounced); freeze authority $freeze, watcher $watcher, relayer $relayer, prover $prover (the run's own deployer, which proved the checkpoint; each impersonated and given 1000 ETH on the fork only)"

# 3. The round trip
step() { # <signature> <sender> <send: 1|0> [args...]
  local sig="$1" from="$2" send="$3" fn log b s bj msgs extra=""; shift 3
  fn="$(echo "$sig" | cut -d'(' -f1)"; log="$logs/$fn-$(date +%s%N).log"
  bj="broadcast/RehearsalV041F1.s.sol/$chain/$fn-latest.json"; rm -f "$bj"
  b=(); [ "$send" = 1 ] && b=(--broadcast)
  s=$(date +%s.%N)
  if ! env -u ETH_FROM forge script script/RehearsalV041F1.s.sol:RehearsalV041F1 --sig "$sig" "$@" --rpc-url "$rpc" \
      --unlocked --sender "$from" --skip-simulation --slow ${b[@]+"${b[@]}"} -vv > "$log" 2>&1; then
    tail -n 25 "$log"; die "$sig failed (log $log)"
  fi
  msgs="$(grep -h -o 'FERRATA_OK.*' "$log" | tr '\n' ' ' || true)"
  [ -n "$msgs" ] || die "$sig printed no FERRATA_OK line (log $log)"
  if [ "$send" = 1 ]; then
    [ -s "$bj" ] && [ "$(jq '.receipts | length' "$bj")" -ge 1 ] || die "$sig sent no transaction (log $log)"
    jq -e '[.receipts[] | .status | tostring | ascii_downcase] | all(. == "0x1" or . == "1")' "$bj" > /dev/null ||
      die "$sig: a transaction it sent failed ($bj)"
    extra=", gas $(jq -r '[.receipts[] | (.gasUsed | tostring)] | join(",")' "$bj" \
      | py -c 'import sys; print(",".join(str(int(x, 16) if x.startswith("0x") else int(x)) for x in sys.stdin.read().strip().split(",") if x))'), tx $(jq -r '[.receipts[] | .transactionHash] | join(",")' "$bj")"
  fi
  say "$msgs($(py -c "print(round($(date +%s.%N) - $s, 1))") s$extra)"
}
warp() { cast rpc --rpc-url "$rpc" evm_increaseTime "$1" > /dev/null && cast rpc --rpc-url "$rpc" evm_mine > /dev/null; say "fork clock +$1 s"; }
owed() { c "$vault" 'owed(address,address)(uint256)' "$1" 0x0000000000000000000000000000000000000000 | awk '{print $1}'; }
export FERRATA_FIXTURE="$fixture" FERRATA_OUT="deployments/$name-fork.json"

step "checkBinding()" "$relayer" 0
step "deposits()" "$deployer" 1
step "refusedSubmissions()" "$relayer" 0
step "submit()" "$relayer" 1
step "cancel()" "$watcher" 1
step "resubmit()" "$watcher" 1
warp 3601
step "finalize()" "$relayer" 1
warp 121
step "setReleasesFrozen(bool)" "$freeze" 1 true
step "refused(uint256,bytes4,string)" "$relayer" 0 0 "$(cast sig 'ReleasesAreFrozen()')" ReleasesAreFrozen
step "setReleasesFrozen(bool)" "$freeze" 1 false
before="$(cast balance "$recipient" --rpc-url "$rpc")"
step "release(uint256)" "$relayer" 1 0
step "release(uint256)" "$relayer" 1 1
step "refused(uint256,bytes4,string)" "$relayer" 0 0 "$(cast sig 'NullifierAlreadyUsed()')" NullifierAlreadyUsed
after="$(cast balance "$recipient" --rpc-url "$rpc")"
owed_prover="$(owed "$prover")"; owed_relayer="$(owed "$relayer")"; owed_watcher="$(owed "$watcher")"
[ "$owed_relayer" = 0 ] || die "the relayer that submitted and finalised is owed $owed_relayer wei"
[ "$owed_watcher" = 0 ] || die "the watcher that cancelled and resubmitted is owed $owed_watcher wei"
want="$(jq '[.releases[0].paidOnAnvil, .releases[1].paidOnAnvil] | add' "$fixture")"
[ "$(py -c "print($after - $before)")" = "$want" ] || die "the recipient received $(py -c "print($after - $before)") wei, not the fixture's $want"
[ "$owed_prover" != 0 ] || die "nothing is owed to the prover"
say "recipient $recipient received $(py -c "print($after - $before)") wei for the two releases (the fixture's amounts); owed to the prover $owed_prover wei, to the relayer that submitted and finalised 0, to the watcher that cancelled and resubmitted 0"
# The prover is the run's keyless deployer, an address whose key nobody holds, so on Sepolia it should hold no code.
# A public-label account may still hold code (an EIP-7702 delegation to a contract that forwards whatever it
# receives), which would take the payout on. The prover's code, if any, is removed on the fork first, and said so.
pcode="$(cast code "$prover" --rpc-url "$rpc")"
if [ "$pcode" != 0x ]; then
  say "the prover $prover holds code on Sepolia at the fork's block (${pcode:0:8}…, $(( ${#pcode} - 2 )) hex digits$([ "${pcode:0:8}" = 0xef0100 ] && echo ": an EIP-7702 delegation to 0x${pcode:8:40}")): its code removed on the fork so that the payout stays in the account, as it would with a fee recipient only the operator holds"
  cast rpc --rpc-url "$rpc" anvil_setCode "$prover" 0x > /dev/null
  [ "$(cast code "$prover" --rpc-url "$rpc")" = 0x ] || die "the prover's code is still there"
fi
bal0="$(cast balance "$prover" --rpc-url "$rpc")"; vbal0="$(cast balance "$vault" --rpc-url "$rpc")"
step "claimOwed()" "$prover" 1
tx="$(jq -r '.receipts[0].transactionHash' "broadcast/RehearsalV041F1.s.sol/$chain/claimOwed-latest.json")"
[ "$(cast receipt "$tx" status --rpc-url "$rpc" | awk '{print $1}')" = 1 ] || die "claimOwed's transaction $tx failed"
fee="$(py -c 'import sys; print(int(sys.argv[1], 0) * int(sys.argv[2], 0))' "$(cast receipt "$tx" gasUsed --rpc-url "$rpc" | awk '{print $1}')" "$(cast receipt "$tx" effectiveGasPrice --rpc-url "$rpc" | awk '{print $1}')")"
bal1="$(cast balance "$prover" --rpc-url "$rpc")"; vbal1="$(cast balance "$vault" --rpc-url "$rpc")"
[ "$(owed "$prover")" = 0 ] || die "the prover is still owed after claimOwed"
claimed="$(cast receipt "$tx" --json --rpc-url "$rpc" | jq '.logs' | jq -r --arg t0 "$(cast keccak 'OwedClaimed(address,address,uint256)')" \
  --arg t1 "0x000000000000000000000000$(echo "${prover:2}" | tr 'A-F' 'a-f')" --arg v "$(echo "$vault" | tr 'A-F' 'a-f')" \
  '[.[] | select((.address | ascii_downcase) == $v and .topics[0] == $t0 and .topics[1] == $t1
     and .topics[2] == "0x0000000000000000000000000000000000000000000000000000000000000000") | .data] | if length == 1 then .[0] else "none" end')"
[ "$claimed" != none ] && [ "$(cast to-dec "$claimed")" = "$owed_prover" ] || die "no single OwedClaimed(prover, ETH, $owed_prover) from the vault in $tx"
[ "$(py -c 'import sys; print(int(sys.argv[1]) - int(sys.argv[2]))' "$vbal0" "$vbal1")" = "$owed_prover" ] || die "the vault's balance did not fall by $owed_prover ($vbal0 -> $vbal1)"
[ "$(py -c 'import sys; print(int(sys.argv[2]) - int(sys.argv[1]) + int(sys.argv[3]))' "$bal0" "$bal1" "$fee")" = "$owed_prover" ] ||
  die "the prover's balance did not rise by what it was owed ($bal0 -> $bal1, gas $fee wei, owed $owed_prover)"
say "on the fork: claimOwed (status 1) emitted OwedClaimed(prover, ETH, $owed_prover); the vault's balance fell by $owed_prover wei and the prover's rose by $(py -c "print($bal1 - $bal0)") wei, plus $fee wei of gas = the $owed_prover wei owed; owed now 0"

# 4. Decision D1 (a) against the advisory's forgery, stood in for on the fork as fork-rehearsal-31.sh does
step "depositOne(bytes32)" "$deployer" 1 "$(cast keccak 'fork rehearsal v0.4.1 F-1: one more deposit')"
cast rpc --rpc-url "$rpc" anvil_setCode "$g16" 0x00 > /dev/null
say "the verifier's code replaced on the fork by STOP (the forgery stood in for: every seal accepted)"
step "pauseCheckpoints()" "$watcher" 1
step "forgedCheckpointRefused(bytes4)" "$relayer" 0 "$(cast sig 'CheckpointsAreFrozen()')"
forged="$(cast keccak 'fork rehearsal v0.4.1 F-1: a burn nobody made')"
step "setReleasesFrozen(bool)" "$freeze" 1 true
step "forgedRefused(bytes32,bytes4)" "$relayer" 0 "$forged" "$(cast sig 'ReleasesAreFrozen()')"
step "setReleasesFrozen(bool)" "$freeze" 1 false
step "forgedRelease(bytes32)" "$relayer" 1 "$forged"

# run.json: what ran, where, how long, on which inputs (sha256 of the recipe's files, the records it read, foundry.toml,
# lib.lock, scripts/vault_libs.py and every source under vault/src; the libraries checked against lib.lock by that
# script, their trees not hashed here), the deployed vault's code hash;
# the endpoint as scheme and host only
py - "$logs/run.json" "$blk" "$started" "$(forge --version | head -n 1)" "$(anvil --version | head -n 1)" "$fork_url" \
  "$(( $(date +%s) - t0 ))" "$(cast keccak "$(cast code "$vault" --rpc-url "$rpc")")" <<'PYEOF'
import hashlib, json, os, sys, time, urllib.parse
out, blk, started, forge, anvil, url, seconds, code_hash = sys.argv[1:9]
u = urllib.parse.urlsplit(url)
files = ["script/fork-rehearsal-v041.sh", "script/fork_deploy.py", "script/RehearsalV041F1.s.sol",
         "script/deploy_core.py", "script/deploy.sh", "script/DeployVault.s.sol", "src/FerrataVaultV040.sol",
         "src/FerrataVault.sol", "src/FerrataRegistry.sol", "script/params/sepolia-v040.template.json",
         "test/real/fixtures/zone-bridge-v041.json", "../scripts/pubnet.sh", "../scripts/pubnet.py",
         "../e2e/runs/zone-bridge-v041/identity.json", "../e2e/runs/zone-bridge-v041/params.json",
         "../e2e/runs/zone-bridge-v041/lez/session-a/session-a.json", "foundry.toml", "lib.lock",
         "../scripts/vault_libs.py"]
files += sorted(os.path.join(d, f) for d, _, fs in os.walk("src") for f in fs if f.endswith(".sol") and os.path.join(d, f) not in files)
inputs = {}
for f in files:
    with open(f, "rb") as h:
        inputs["vault/" + f if not f.startswith("../") else f[3:]] = hashlib.sha256(h.read()).hexdigest()
with open(out, "w") as h:
    json.dump({"started": started, "ended": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "seconds": int(seconds), "forkOf": f"{u.scheme}://{u.hostname}", "forkBlock": int(blk), "forge": forge,
               "anvil": anvil, "vaultCodeKeccak": code_hash,
               "libraries": "vault/lib as vault/lib.lock pins it (scripts/vault_libs.py check, before the build)",
               "inputs": inputs}, h, indent=2)
    h.write("\n")
PYEOF
say "FORK REHEARSAL 31 OK"
