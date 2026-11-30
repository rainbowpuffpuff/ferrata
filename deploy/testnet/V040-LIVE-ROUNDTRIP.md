# The bridge's round trip on the v0.4.0 test network, against Sepolia (option 1, for the owner)

**Not run by this project.** Every command that sends a transaction is marked **SENDS**, with who pays and roughly
what it costs in Sepolia ETH; everything else reads. Nothing here was sent to Sepolia or to any public LEZ network. The
Sepolia side was rehearsed on a local anvil fork of Sepolia (anvil reads Sepolia's state over a public endpoint and
keeps every transaction to itself), and the capture's reads against Sepolia's public endpoints (§4).

What this adds to the records: the first round trip whose LEZ-side light client follows **Sepolia's own sync
committee**. The deposit's block would be finalized by Sepolia's validators, and the finality update that proves it,
signed by Sepolia's sync committee, would be applied by the attestation program's Sepolia instance on the v0.4.0 test
network. The rest would be as in the zone runs: [`e2e/runs/zone-bridge-v040/`](../../e2e/runs/zone-bridge-v040/README.md) (anvil, the
driver's own committee) and [`e2e/runs/zone-bridge-v040-realcl/`](../../e2e/runs/zone-bridge-v040-realcl/README.md) (a
local devnet with a real consensus layer: 64 interop validators, not Sepolia's).

## 1. Before you start

- The test network is on v0.4.0 by [`V040-REDEPLOY.md`](V040-REDEPLOY.md) through §3.7 (§3.8 too for a private claim
  whose fee the gas drop pays): the attestation program's Sepolia instance initialised and its updater running (§3.6
  `programs run`, `programs handover`); the v0.4.0 vault deployed on Sepolia with the zone's configuration (§3.7); the
  bridge's units active (`ferrata-bridge-start`: relayer, importer timer, attestors, prover). Do not start before §2's
  gates pass there.
- The `ferrata` CLI of the v0.4.0 build in `cli/results/v040-box-builds-5/SHA256SUMS` (built and tested at `64a93fdc`,
  after `fce182ac`: it writes the release's journal at step 2.8; after `f06af1af`: the release-journal test it passed
  compares the rc3 build's bytes; with internal review C-8, the chain pin, and the relayer's C-18 to C-22; the host gate
  takes only -5's `ferrata`, not -4's, built before C-18 to C-22, -3's, built before C-8, -2's, built before
  `f06af1af`, or -1's, which writes no journal: V040-REDEPLOY.md §2)
  and a wallet made with it (v0.4.0 imports with `--secret`; an rc3 key derives another, empty account).
- The CLI's settings (`cli/src/main.rs`; environment variables or the same flags): `FERRATA_ETH_RPC` (a Sepolia
  endpoint), `FERRATA_CHAIN_ID=11155111`, `FERRATA_VAULT`, `FERRATA_FROM_BLOCK` (the vault's deployment block: without
  it the CLI reads the vault's events from block 0), `FERRATA_SEQUENCER` (the test network's LEZ RPC),
  `FERRATA_BRIDGE_ACCOUNT` (the bridge program's account id on LEZ, from `programs publish`), `FERRATA_SEED` (the seed
  file), `FERRATA_LEZ_WALLET` and `FERRATA_LEZ_PASSWORD_FILE` (the LEZ wallet's home and password file). The CLI reads
  the files; it never prints them.
- Funds: the depositor's address about **0.008 Sepolia ETH** (the deposit's value, 0.001 ETH in the rehearsals, and its
  gas up to 0.0062 ETH at 10 gwei, §3); the relayer's address
  (`ferrata-bridge-keys` made it; `/var/lib/ferrata/bridge/addresses.json`) about **0.03 Sepolia ETH** (the checkpoint's two transactions and the release; the
  vault pays the relay fee back with the release); the LEZ operator's and the updater's accounts funded as §3.6 says
  (LEZ fees, not Sepolia ETH).
- The relayer's gas ceiling for a release: the relayer sends a release with the node's `eth_estimateGas` × 1.3 + 20,000
  as its gas limit and refuses it, for good, when that is above `FERRATA_MAX_GAS` (`cli/src/relayerd.rs`, `with_gas`).
  The estimate cannot be asked before the release's proof exists, so the ceiling is set from what the first release is
  expected to need: it used 908,958 gas on the Amsterdam devnet (§3) with no relay fee; the live one also pays the relay
  fee to the relayer (put at 30,000 gas more); and Sepolia's node estimated releases 2.9% and 4.2% above their gas used
  (`vault/GAS.md`, rows 13-14; put at 5%). That is an estimate of up to 985,906 gas, so a ceiling of at least 1,301,677;
  the relayer's own default, 1,000,000, is below it. The relayer's unit sets 1,400,000
  (`host/systemd/ferrata-bridge-relayer.service`), a `FERRATA_MAX_GAS` line in `/etc/ferrata/bridge.env` replaces that,
  and `ferrata-bridge-start` refuses one below 1,301,677, or no setting at all (an older unit: the relayer's built-in
  1,000,000); its report names the ceiling as `relayer_max_gas` and where it comes from as `relayer_max_gas_from`, read
  from `bridge.env` and the unit's own files only (an `EnvironmentFile=` in a drop-in, or a drop-in outside
  `/etc/systemd/system/<unit>.d/`, is not read there). If the release's real estimate is higher still, §2.8 says how to
  raise the ceiling and put the refused job back. §2.0 reads the ceiling the running relayer took: that reading, not
  the start's report, is the one to trust.
- That CLI writes the release's journal file beside its input (step 2.8); `v040-gates.py --only host-binaries` refuses a
  `ferrata` that does not.
- On the workstation: `D="$(git rev-parse --show-toplevel)/deploy/testnet/deploy.sh"`, set in the repository's clone
  (an absolute path: §2.0 then moves into the run's own directory), `SEPOLIA_RPC_URL` (a public Sepolia
  endpoint), `VAULT` (the vault's address), the depositor's keystore and password files (read by the CLI; never on a
  command line). A shell without `RISC0_DEV_MODE`: the rehearsals' harnesses set it (`e2e/seqnet/common.sh` unsets it
  for its real proofs), and a wallet under it makes fake receipts for the private claim and burn, which the test
  network's sequencer refuses (it runs without dev mode: `ferrata-devmode-check`, V040-REDEPLOY.md §3.5). The claim
  and burn below run under `env -u RISC0_DEV_MODE` all the same. A working directory only the owner can read, under
  `umask 077` (§2.0): every file the steps write goes there, and one of them, `release.input` (§2.8), is private.

## 2. The round trip

| step | who runs it | sends | Sepolia ETH |
|---|---|---|---|
| 2.0 pre-flight | workstation | nothing | 0 |
| 2.1 deposit | the depositor | **Sepolia: `depositETH`** | the denomination and its fees (back at 2.8, less fees) + gas, ≤ 0.0007 at 1 gwei |
| 2.2 Sepolia finalizes the block | nobody (wait) | nothing | 0 |
| 2.3 the finality update on LEZ | the updater, on its own | LEZ: `Open`, `Miller`, `Finish` | 0 (LEZ fees) |
| 2.4 the deposit root on LEZ | the operator (or the importer timer) | LEZ: `ImportRoot` | 0 (LEZ fees) |
| 2.5 claim | the holder | LEZ: `Claim` or `ClaimPrivately` | 0 |
| 2.6 burn | the holder | LEZ: `Burn` | 0 |
| 2.7 the checkpoint | the host (prover, relayer) | **Sepolia: `submitCandidate`, then `finalizeAttested` after Δ** | ≤ 0.0016 at 1 gwei (the relayer) |
| 2.8 the release | the holder's input, the host's prover and relayer | **Sepolia: `release`** | ≤ 0.00091 at 1 gwei (the relayer; the vault pays it the relay fee) |
| 2.9 check | workstation | nothing | 0 |
| 2.10 keep the record | workstation, host | nothing | 0 |

### 2.0 Pre-flight (reads only)

```sh
umask 077; mkdir -p ~/ferrata-live-v040 && chmod 700 ~/ferrata-live-v040 && cd ~/ferrata-live-v040   # the run's files: the owner's only
cast call "$VAULT" 'delta()(uint256)' --rpc-url "$SEPOLIA_RPC_URL"           # 3600: rule (B)'s wait, Δ
LEAVES0="$(cast call "$VAULT" 'nextLeafIndex()(uint64)' --rpc-url "$SEPOLIA_RPC_URL" | awk '{print $1}')"; echo "$LEAVES0"   # the leaves so far
cast call "$VAULT" 'finalState()(bytes32)' --rpc-url "$SEPOLIA_RPC_URL"       # the configuration's genesis state until a checkpoint is final
"$D" status                                                               # the network's status.json: the LEZ head and the Sepolia instance's records advancing
"$D" sh 'P=$(systemctl show -p MainPID --value ferrata-bridge-relayer); if [ "${P:-0}" -gt 0 ]; then tr "\0" "\n" < /proc/$P/environ | grep "^FERRATA_MAX_GAS=" || echo "no FERRATA_MAX_GAS: the built-in 1000000"; else echo "the relayer is not running"; fi' | tee relayer-max-gas.txt   # at least 1301677 (1400000: the unit's)
ferrata deposit --denomination N --from 0xDEPOSITOR                         # a dry run: the denomination, the fees, the call and its gas
[ -z "${RISC0_DEV_MODE:-}" ] && echo "proving: real (RISC0_DEV_MODE unset)" || echo "STOP: unset RISC0_DEV_MODE"
```

That reads the running relayer's own environment (`/proc/<pid>/environ`), where its ceiling comes from (systemd puts
the unit's `Environment=` and `bridge.env` there; no `FERRATA_MAX_GAS` means the relayer's built-in 1,000,000), not a
log line: the host's logs rotate daily and keep five days. A ceiling below 1,301,677 can refuse the release at step
2.8: fix it before the deposit (§1; then `systemctl restart ferrata-bridge-relayer` and read it again). Keep
`relayer-max-gas.txt`.

`N` is the index of the smallest denomination the vault registered for ETH (the dry run prints its amount; 0.001 ETH in
the rehearsals).

A LEZ send's hash is not its result: the CLI prints `sent: HASH` when the wallet has submitted it, and a transaction can
still be left out or applied as reverted. Every LEZ send below is followed by `wait_lez`, which asks the sequencer for
the transaction's receipt (`getTransactionReceipt`, which the network's gateway serves on v0.4.0) for at most 30 minutes
and goes on only on `"success": true`:

```sh
lez_receipt() { curl -fsS -m 20 -H 'content-type: application/json' --data "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getTransactionReceipt\",\"params\":[\"${1#0x}\"]}" "$FERRATA_SEQUENCER" | jq -c .result; }
wait_lez() {   # HASH LABEL: the receipt within 30 minutes by the clock, then applied or STOP
  [ -n "$1" ] || { echo "STOP: $2: no transaction hash (the command printed no sent: line)"; return 1; }
  local r=null end=$(( $(date +%s) + 1800 ))
  while [ "$(date +%s)" -lt "$end" ]; do r="$(lez_receipt "$1")"; [ -n "$r" ] && [ "$r" != null ] && break; sleep 20; done
  echo "$2 ${1#0x}: $r" | tee -a lez-receipts.txt
  [ "$(printf '%s' "$r" | jq -r .success 2>/dev/null)" = true ] && echo "$2 applied" || { echo "STOP: $2 not applied (no receipt within 30 minutes, or success false)"; return 1; }
}
lez_sent() { sed -n 's/^sent: \(0x\)\{0,1\}\([0-9a-f]\{64\}\)$/\2/p' "$1" | tail -n 1; }   # FILE: the hash a ferrata command printed
```

### 2.1 Deposit: **SENDS on Sepolia** (the depositor pays: the value and about 175,000-620,000 gas)

```sh
ferrata deposit --denomination N --keystore me.json --password-file me.pass --send --yes | tee deposit.txt
DEPOSIT_TX="$(sed -n 's/^sent: \(0x[0-9a-f]\{64\}\) in block [0-9]*$/\1/p' deposit.txt)"
B="$(sed -n 's/^sent: 0x[0-9a-f]\{64\} in block \([0-9]*\)$/\1/p' deposit.txt)"
cast receipt "$DEPOSIT_TX" --json --rpc-url "$SEPOLIA_RPC_URL" > deposit-receipt.json
LEAF="$(jq -r --arg v "$(echo "$VAULT" | tr A-F a-f)" --arg t "$(cast keccak 'Deposit(address,uint64,uint64,address,uint256,bytes32)')" \
  '.logs[] | select(.address == $v and .topics[0] == $t) | .data' deposit-receipt.json \
  | xargs cast abi-decode 'f()(uint64,uint64,uint256,bytes32)' | sed -n 2p | cut -d' ' -f1)"   # without cast's [1.2e4] gloss
echo "deposit $DEPOSIT_TX, block $B, leaf $LEAF, status $(jq -r .status deposit-receipt.json)"   # status 0x1; LEAF at or above LEAVES0
for v in "$B" "$LEAF"; do case "$v" in ''|*[!0-9]*) echo "STOP: B ($B) and LEAF ($LEAF) must both be numbers";; esac; done
printf 'DEPOSIT_TX=%s\nB=%s\nLEAF=%s\n' "$DEPOSIT_TX" "$B" "$LEAF" > vars.env   # a later shell: cd ~/ferrata-live-v040 && . ./vars.env
```

One transaction, the vault's `depositETH(denomIndex, commitment, index)` with the denomination and its fees as value.
The CLI prints `sent: <transaction> in block <B>` once the receipt is in; the leaf index comes from the receipt's own
`Deposit` event (its data: the depositor's count, the leaf index, the amount, the commitment). `LEAF` is at or above
`LEAVES0`; above it only when another depositor's deposit came first, which changes nothing here (the CLI says so). Keep
`deposit.txt` and `deposit-receipt.json`.

### 2.2 Sepolia finalizes block `B` (reads only)

```sh
case "$B" in ''|*[!0-9]*) echo "STOP: B is not a block number: '$B' (see deposit.txt)" ;;
  *) for i in $(seq 1 60); do F="$(cast block finalized -f number --rpc-url "$SEPOLIA_RPC_URL")"; [ "$F" -ge "$B" ] 2>/dev/null && break; sleep 60; done
     [ "$F" -ge "$B" ] 2>/dev/null && echo "block $B finalized (finalized head $F)" || echo "STOP: Sepolia has not finalized $B within an hour (finalized head: $F)" ;; esac
```

About 13 to 19 minutes (two epochs, when Sepolia finalizes normally). If Sepolia does not finalize, nothing below can
happen: the program applies finality updates only.

### 2.3 Sepolia's finality update on LEZ: **SENDS on LEZ** (the updater, on its own; LEZ fees from its key)

Nothing to run. The updater (V040-REDEPLOY.md §3.6 `handover`) applies Sepolia's newest finality update to the
instance: `Open` with the update, `Miller`, `Finish`. This is the step that uses Sepolia's sync committee: the program
checks the update's aggregate signature by the committee the instance holds. Wait until the instance's newest record
is at or above `B` (`"$D" status`, or the updater's journal).

### 2.4 The deposit root on LEZ: **SENDS on LEZ** (the operator's key; LEZ fees)

`ferrata-bridge-lez-import` reads the vault's slots 0 and 1 with `eth_getProof` at the instance's newest record (public
endpoints), checks them natively as the program will, and sends `ImportRoot` to root(cid, n); with `--fees`, ETH's fees
known up to the vault's leaf count, which the claim needs too. The importer timer (`ferrata-bridge-import.timer`, every
10 minutes, enabled with the bridge's units) runs both on its own. Let it, and wait (at most 55 minutes, inside the host
command's hour) until both cover the deposit's leaf `LEAF` (§2.1):

```sh
case "$LEAF" in ''|*[!0-9]*) echo "STOP: LEAF ($LEAF) is not a number: . ./vars.env (§2.1) first";; esac
"$D" sh 'S=/var/lib/ferrata/bridge/lez-import; n() { for d in $S/$1-n*; do [ -s $d/tx/$1/00.result.json ] && echo "${d##*-n}"; done | grep -E "^[0-9]+$" | sort -n | tail -n 1; }; for i in $(seq 1 55); do r=$(n bridge-import); f=$(n bridge-fees); [ "${r:-0}" -gt '"$LEAF"' ] && [ "${f:-0}" -gt '"$LEAF"' ] && break; sleep 60; done; [ "${r:-0}" -gt '"$LEAF"' ] && [ "${f:-0}" -gt '"$LEAF"' ] && echo "imported: root to leaf count $r, fees to $f" && cat $S/bridge-import-n$r/tx/bridge-import/00.result.json $S/bridge-fees-n$f/tx/bridge-fees/00.result.json || echo "STOP: no import past leaf '"$LEAF"' within 55 minutes (root: ${r:-none}, fees: ${f:-none})"' | tee import-results.txt
[ "$(grep -c '"status": "applied"' import-results.txt)" = 2 ] || echo "STOP: not both results applied (import-results.txt)"
for h in $(grep -o '"hash": *"[0-9a-fx]*"' import-results.txt | grep -o '[0-9a-f]\{64\}'); do wait_lez "$h" import; done
```

The gate reads what the importer keeps for each import it sent and settled, not its log: a store per stage and leaf
count (`bridge-import-n<N>/`, `bridge-fees-n<N>/`) with the transaction's settled result (`tx/<stage>/00.result.json`),
under this zone's `/var/lib/ferrata/bridge` (V040-REDEPLOY.md moves rc3's aside; the log stays, with rc3's `done:` lines
in it until it rotates). `imported:` with both leaf counts above `LEAF`, both results `"status": "applied"` (each names
its LEZ transaction's hash and block; keep `import-results.txt`), and the sequencer's own receipt for both (`wait_lez`,
`import applied` twice): the deposit is importable; §2.5's claim plan then shows it under root(cid, n) with n above
`LEAF`, read from the zone. `STOP`: check that Sepolia finalized `B` (§2.2) and the instance's newest record (§2.3)
before running it again.

To import by hand instead (a demonstration of the step), stop the timer first and let a run of it that is under way end
(it is not killed: a run cut between its send and its record leaves the next one to find out what applied), keep it
stopped through the sends and their results, and start it again after. A run of the service under way is `activating`
for the whole of its two lines (a oneshot unit; `systemctl is-active` then exits non-zero as for a stopped one), so the
first command waits, at most 700 s (the unit's 600 s limit and a margin), until its state is `inactive` or `failed`; if
it still prints `activating`, do not go on:

```sh
"$D" sh 'systemctl stop ferrata-bridge-import.timer; for i in $(seq 1 70); do s=$(systemctl show -p ActiveState --value ferrata-bridge-import.service); case "$s" in inactive|failed) break ;; esac; sleep 10; done; echo "import service: $s"'   # inactive or failed, else stop here
"$D" sh '/opt/ferrata/bin/ferrata-bridge-lez-import --wait 1800'                 # a dry run: every check, nothing sent
"$D" sh '/opt/ferrata/bin/ferrata-bridge-lez-import --send --wait 1800'          # SENDS: the bridge program's ImportRoot to root(cid, n)
"$D" sh '/opt/ferrata/bin/ferrata-bridge-lez-import --fees --send --wait 1800'   # SENDS: ETH's fees known to the leaf count
"$D" sh 'systemctl start ferrata-bridge-import.timer'
```

Each send ends with `done: ... at leaf count n (store ...)` and the store's `tx/*/00.result.json`, as above. The script
holds one lock per host for each run (`/var/lib/ferrata/bridge/lez-import`): a timer run that comes while a run by hand
holds it does nothing, and a run by hand that comes during a timer run waits for it, so two runs never share the
signed-transaction directory or send one root twice under the operator's key.

### 2.5 Claim: **SENDS on LEZ** (the holder)

```sh
env -u RISC0_DEV_MODE ferrata claim --bridge-program bridge.bin | tee claim-plan.txt   # a dry run: the oldest claimable deposit past its delay
CLAIM_FROM="$(sed -n 's/.*from Ethereum block \([0-9]*\).*/\1/p' claim-plan.txt | head -n 1)"; echo "claimable from Sepolia block $CLAIM_FROM"
```

A private deposit waits for its claim delay, 1 to 12 hours drawn per deposit from the seed (`cli/README.md`): while it
holds, the dry run refuses with `held by your claim delay` and names the block `CLAIM_FROM`. Wait until Sepolia's head
is there (at most 13 hours), then run the dry run again: it must go through (the deposit to your private account, under
root(cid, n) with n above `LEAF`) before the send:

```sh
case "$CLAIM_FROM" in ''|*[!0-9]*) echo "STOP: claim-plan.txt names no claim block (read it: not imported yet?)" ;;
  *) for i in $(seq 1 800); do [ "$(cast block-number --rpc-url "$SEPOLIA_RPC_URL")" -ge "$CLAIM_FROM" ] 2>/dev/null && break; sleep 60; done ;; esac
env -u RISC0_DEV_MODE ferrata claim --bridge-program bridge.bin | tee claim-plan-2.txt   # the dry run again: not held now
env -u RISC0_DEV_MODE ferrata claim --bridge-program bridge.bin --send --yes | tee claim.txt   # SENDS: a private claim (its fee in the proof or by a relayer)
wait_lez "$(lez_sent claim.txt)" claim
ferrata recover | tee recover-claim.txt     # leaf LEAF: claimed; its holding on the private account the claim named
```

Do not burn before `claim applied` and `recover` showing leaf `LEAF` claimed and its holding: a burn built from the
state before the claim fails.

### 2.6 Burn: **SENDS on LEZ** (the holder)

The recipient and the amount are bound into the burn's note: once it is applied, the checkpoint and the release pay
exactly that address, and nothing redirects them. So the burn, alone among the holder's sends here, is planned first
with the same arguments and checked against what was meant before it is sent:

```sh
burn_plan_ok() {   # PLAN RECIPIENT: exactly 0.001 ETH from a private account, to RECIPIENT, at FERRATA_BRIDGE_ACCOUNT, proven locally
  printf '%s' "$2" | grep -qiE '^0x[0-9a-f]{40}$' \
    && grep -qE '^  amount       0\.001 ETH \(1000000000000000 base units, 18 decimals\) from your private account /[0-9]+$' "$1" \
    && grep -qiE "^  recipient    $2 on Ethereum \(" "$1" \
    && grep -qiF "  would send   Burn to the bridge program 0x${FERRATA_BRIDGE_ACCOUNT#0x}, proven locally by LEZ's wallet; " "$1" \
    && echo "the plan is the burn meant" || { echo "STOP: $1 is not the burn meant (amount, recipient, private holder or program)"; return 1; }
}
RECIPIENT=0x...   # the Ethereum address the release pays, written down before this step
env -u RISC0_DEV_MODE ferrata burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program bridge.bin | tee burn-plan.txt   # a dry run: nothing proven or sent
burn_plan_ok burn-plan.txt "$RECIPIENT"
BURN_I="$(sed -n 's/.* burn counter \([0-9]*\)$/\1/p' burn-plan.txt)"; echo "burn counter $BURN_I"
```

`burn_plan_ok` reads the plan's lines as the CLI prints them (`cli/src/flow.rs`; amounts through `units::show`, which
adds the base units): `  amount       0.001 ETH (1000000000000000 base units, 18 decimals) from your private account /0`,
`  recipient    <the address, checksummed> on Ethereum (...)` and `  would send   Burn to the bridge program <id>, proven
locally by LEZ's wallet; ...`. A public holder, another amount or token, another recipient or another program is a
STOP. Read the rest of the plan too: the fee payer as meant, and what the recipient receives through a relayer (§2.8
checks that figure). Then the same command with `--send --yes`, and the sent burn must be the planned one:

```sh
env -u RISC0_DEV_MODE ferrata burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program bridge.bin --send --yes | tee burn.txt
diff <(sed -n '/^burn on LEZ/,/^public:/p' burn-plan.txt) <(sed -n '/^burn on LEZ/,/^public:/p' burn.txt) && echo "sent as planned"
wait_lez "$(lez_sent burn.txt)" burn
ferrata recover | tee recover-burn.txt     # burns of this seed: "i BURN_I ... to RECIPIENT  not released"
```

Do not start §2.7 before `burn applied` and the burn in `recover`'s list: a burn included as reverted still puts the
bridge program's id in a block, which `--wait-burn` watches for, but no checkpoint counts it, and the build would wait
for a burn that never comes.

### 2.7 The checkpoint: **SENDS on Sepolia** (the relayer pays: `submitCandidate` about 375,000-730,000 gas, `finalizeAttested` about 220,000-845,000 gas)

```sh
"$D" sh '/opt/ferrata/bin/ferrata-bridge-checkpoint --wait-burn'           # a dry run: the input built at each new attested tip, nothing proven
"$D" sh '/opt/ferrata/bin/ferrata-bridge-checkpoint --wait-burn --prove'   # the input to the prover; the relayer SENDS submitCandidate, then finalizeAttested
"$D" sh 'cat /var/lib/ferrata/bridge/checkpoint/requested.json' | tee checkpoint-request.txt   # the request: its name, its new state, the burns it counts
NEW_STATE="$(grep -o '"state_digest": "0x[0-9a-f]\{64\}"' checkpoint-request.txt | grep -o '0x[0-9a-f]\{64\}')"; echo "$NEW_STATE"
```

The request's summary must count the burn of §2.6 (`new_burns` at least 1, the burn among its `burns`); its
`state_digest` is the state the vault's `finalState` takes when this checkpoint is final. The prover proves
`checkpoint_b_lez040` over the zone's blocks and wraps it to Groth16 (GPU time on the prover's account, no Sepolia ETH);
the relayer sends `submitCandidate` and, Δ = 3,600 s later, `finalizeAttested`. The host's command only queues the
proof, and its exit status says nothing of the chain: wait for each transaction on Sepolia, bounded, and keep both.

```sh
TC="$(cast keccak 'CandidateSubmitted(bytes32,bytes32,bytes32,uint64,uint64,bool,uint256,uint64,bytes32,uint32,uint32)')"
TF="$(cast keccak 'CheckpointFinalized(uint256,bytes32,bytes32,bytes32,uint64,uint64,bool,uint64,bytes32,uint32,uint32)')"
printf '%s' "$NEW_STATE" | grep -qE '^0x[0-9a-f]{64}$' && OK_STATE=1 || { OK_STATE=; echo "STOP: checkpoint-request.txt names no state_digest"; }
case "$B" in ''|*[!0-9]*) OK_STATE=; echo "STOP: B ($B) is not the deposit's block: . ./vars.env (§2.1) first";; esac
for i in $(seq 1 150); do [ -n "$OK_STATE" ] || break; SUBMIT_TX="$(cast logs --json --from-block "$B" --address "$VAULT" "$TC" "$NEW_STATE" --rpc-url "$SEPOLIA_RPC_URL" | jq -r '.[0].transactionHash // empty')"; [ -n "$SUBMIT_TX" ] && break; sleep 60; done
[ -n "$SUBMIT_TX" ] && echo "submitCandidate $SUBMIT_TX, status $(cast receipt "$SUBMIT_TX" --json --rpc-url "$SEPOLIA_RPC_URL" | jq -r .status)" || echo "STOP: no candidate for $NEW_STATE within 150 minutes"
for i in $(seq 1 90); do [ -n "$OK_STATE" ] && [ -n "$SUBMIT_TX" ] || break; [ "$(cast call "$VAULT" 'finalState()(bytes32)' --rpc-url "$SEPOLIA_RPC_URL")" = "$NEW_STATE" ] && break; sleep 60; done
[ -n "$OK_STATE" ] && cast logs --json --from-block "$B" --address "$VAULT" "$TF" --rpc-url "$SEPOLIA_RPC_URL" | jq -c --arg s "$NEW_STATE" '.[] | select(.topics[2] == $s) | {tx: .transactionHash, index: .topics[1], data}' > finalized.json; cat finalized.json
FINALIZE_TX="$(jq -r .tx finalized.json)"; IDX="$(jq -r .index finalized.json)"
[ -n "$FINALIZE_TX" ] && IDX=$((IDX)) && echo "finalizeAttested $FINALIZE_TX, checkpoint $IDX, status $(cast receipt "$FINALIZE_TX" --json --rpc-url "$SEPOLIA_RPC_URL" | jq -r .status)" || echo "STOP: $NEW_STATE not final within 90 minutes"
BURN_ROOT="$(jq -r .data finalized.json | xargs cast abi-decode 'f()(bytes32,bytes32,uint64,uint64,bool,uint64,bytes32,uint32,uint32)' | sed -n 2p)"; echo "burn root $BURN_ROOT"
```

Go on only with both statuses `0x1` and `finalState` equal to `NEW_STATE`: a `finalState` that moved to another state
is another checkpoint's, not this one's. No candidate within 150 minutes: read `/var/log/ferrata/bridge-prover.log` (a
proof that cannot succeed leaves `requests/failed/NAME.json`) and the relayer's `job-refused` lines first. A candidate
but no finalisation within 90 minutes of it: the relayer's `finalize-refused` lines.

### 2.8 The release: **SENDS on Sepolia** (the relayer pays about 390,000-910,000 gas; the vault pays it the relay fee)

The host's prover takes a release as two files: `FILE.input` (the guest's input, private) and `FILE.json` beside it
(`{"kind": "release", "journal": "<hex>"}`, the journal the proof must carry, public); `ferrata-bridge-release` refuses
without the `.json`. The v0.4.0 CLI writes both since `fce182ac` (`cli/src/flow.rs`, `write_release_meta`, the bytes
the rc3 patch's lines write) and prints "its journal written to FILE.json"; use the build in
`cli/results/v040-box-builds-5/` (`v040-box-builds-1`'s `ferrata` predates it: with that one the round trip stops
here, after the burn, with the checkpoint final).

The release delay runs from the checkpoint's finalisation: the vault opens its releases at `finalizedAt` +
`releaseDelayFor(ETH, IDX)`, one second later when that delay equals the revoke window (D11). Read those and wait for
Sepolia's time to pass it (at most a day and an hour: the delay is never above the revoke window, a day by default):

```sh
FIN_AT="$(cast call "$VAULT" 'checkpoints(uint256)(bytes32,bytes32,bytes32,uint64,uint64,bool,bool,uint64,bool,uint64,address)' "$IDX" --rpc-url "$SEPOLIA_RPC_URL" | sed -n 10p | awk '{print $1}')"
DELAY="$(cast call "$VAULT" 'releaseDelayFor(address,uint256)(uint256)' 0x0000000000000000000000000000000000000000 "$IDX" --rpc-url "$SEPOLIA_RPC_URL" | awk '{print $1}')"
WINDOW="$(cast call "$VAULT" 'revokeWindow()(uint256)' --rpc-url "$SEPOLIA_RPC_URL" | awk '{print $1}')"
case "$FIN_AT.$DELAY.$WINDOW" in *[!0-9.]*|.*|*..*|*.|0.*) echo "STOP: a read failed (finalizedAt '$FIN_AT', delay '$DELAY', window '$WINDOW')" ;;
  *) OPENS=$(( FIN_AT + DELAY + (DELAY == WINDOW ? 1 : 0) )); echo "releases against checkpoint $IDX open at Ethereum time $OPENS"
     for i in $(seq 1 1500); do [ "$(cast block latest -f timestamp --rpc-url "$SEPOLIA_RPC_URL")" -ge "$OPENS" ] 2>/dev/null && break; sleep 60; done ;; esac
```

```sh
ferrata release --burn "$BURN_I" --input-out release.input | tee release-plan.txt   # the holder, after the release delay: release.input and release.json (sends nothing)
NOUT="$(sed -n 's/^  NOut *\(0x[0-9a-f]\{64\}\)$/\1/p' release-plan.txt)"; echo "$NOUT"   # the release's nullifier
stat -c '%a %n' release.input release.json   # 600 both: the CLI writes them with the shell's umask (§2.0's 077)
BUCKET="$(aws cloudformation describe-stacks --stack-name "${STACK:-ferrata-testnet}" --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucketName'].OutputValue" --output text)"; K="hotfix/release-v040-1-$(openssl rand -hex 16)"   # a key no host process can guess (the role cannot list)
aws s3 cp --only-show-errors release.input "s3://$BUCKET/$K/release.input" && aws s3 cp --only-show-errors release.json "s3://$BUCKET/$K/release.json"
"$D" sh "set -e; umask 077; d=/root/release-v040; mkdir -p \$d; trap 'rm -f \$d/release.input' EXIT; aws s3 cp --only-show-errors s3://$BUCKET/$K/release.input \$d/; aws s3 cp --only-show-errors s3://$BUCKET/$K/release.json \$d/; echo '$(sha256sum < release.input | cut -c1-64)  '\$d/release.input | sha256sum -c --quiet; /opt/ferrata/bin/ferrata-bridge-release \$d/release.input --name release-v040-1; rm -f \$d/release.input"
for q in Versions DeleteMarkers; do aws s3api list-object-versions --bucket "$BUCKET" --prefix "$K/" --query "$q[].[Key,VersionId]" --output text; done \
  | while read -r k v; do [ "$k" = None ] || aws s3api delete-object --bucket "$BUCKET" --key "$k" --version-id "$v" > /dev/null; done
aws s3api list-object-versions --bucket "$BUCKET" --prefix "$K/" --query '[length(Versions || `[]`), length(DeleteMarkers || `[]`)]' --output text   # 0 0: no copy left in the bucket
```

`release.input` is private: it holds the burn's index, path, `sOut` and `r`, so whoever reads it learns which burn this
release spends, the link the private claim and burn are there to hide (no key or seed is in it). The CLI writes it with
`std::fs::write`, under the shell's umask: with an ordinary 022 it would be readable by every local user, hence §2.0's
077. It travels as a file, never as a command's argument (a process's arguments are readable by every local user in
`/proc/<pid>/cmdline`) and never inside the host command (the account's command history would keep it): `aws s3 cp`
reads it into the stack's artifact bucket (private, encrypted at rest, TLS only; the host may read its `bundle/` and
`hotfix/` only: `stack.yaml`, as `SITE-DEPLOY-1127.md` uses it), the host fetches it into a root-only directory and
checks its SHA-256, `ferrata-bridge-release` installs the prover's copies mode 600 for `ferrata-prover`, the temporary
copy goes on every exit of the host command (a trap: a refused digest or request leaves none behind), and every
version of both objects is deleted (the bucket keeps versions; the last command must print `0 0`). The object's key
ends in 16 random bytes: while it exists any process on the host could read it through the instance role, but the
role cannot list the bucket, so only a process that knows the key can. The host command names only the object and
the digest. The prover client hands the input to the GPU prover,
which must read it to prove. Keep every copy at mode 600, delete the workstation's once the release is final, and never
put it in a record (§2.10): the public `release.json` (the journal) and the seal suffice to verify the proof.

The prover proves `release_31` and wraps it to Groth16 (GPU time on the prover's account); the relayer checks the call
with `eth_call` and sends `release`. The recipient gets the denomination less the checkpoint fee (0.1 %) and the relay
fee.

`ferrata release` checks the root and the delay itself and refuses before writing anything (`BurnRootNotAccepted`,
`ReleaseDelayNotElapsed` with the time it opens). The host's command only queues the proof. Wait (at most 55 minutes,
inside the host command's hour; again if it ends with none) for the job's file to reach the relayer's `state/done/` or
`state/refused/`, or the prover's `requests/failed/`, then print the relayer's line for it (from the log and the one
rotated before it); the transaction itself is read from the chain, the vault's `Release` event for `NOUT`:

```sh
"$D" sh 'J=release-v040-1; R=/var/lib/ferrata/bridge/relayer/state; P=/var/lib/ferrata/bridge/prover/requests; L=/var/log/ferrata/bridge-relayer.log; for i in $(seq 1 55); do for f in $R/done/$J.json $R/refused/$J.json $P/failed/$J.json; do [ -e $f ] && break 2; done; sleep 60; done; found=; for f in $R/done/$J.json $R/refused/$J.json $P/failed/$J.json; do [ -e $f ] && found=$f; done; echo "${found:-none yet}"; sleep 5; cat $L.1 $L 2>/dev/null | grep -F "\"job\":\"$J.json\"" | grep -E "\"event\":\"job-(done|refused)\"" | tail -n 1; cat $P/failed/$J.json 2>/dev/null' | tee release-relayer.txt
TR="$(cast keccak 'Release(bytes32,address,address,uint256,address,uint256,bytes32)')"
for i in $(seq 1 30); do [ -n "$NOUT" ] || break; RELEASE_TX="$(cast logs --json --from-block "$B" --address "$VAULT" "$TR" "$NOUT" --rpc-url "$SEPOLIA_RPC_URL" | jq -r '.[0].transactionHash // empty')"; [ -n "$RELEASE_TX" ] && break; sleep 20; done
echo "release ${RELEASE_TX:-STOP: no Release event for NOUT on the vault}"
```

`state/done/` with a `job-done` line (`"kind":"release"`, the nullifier `NOUT`), and the vault's `Release` event for
`NOUT`: §2.9 reads that transaction's receipt (status 1) and `nullifierUsed(NOUT)`. `state/refused/`: the `job-refused`
line's reason says why (for `gas ceiling exceeded`, below). A file in the prover's `requests/failed/`: the proof could
not be made; nothing was sent. Waiting on the job's file rather than on a log line means a refusal from before a
requeue (below) is not taken for the new outcome: the requeue moves that file back to the inbox.

If the relayer refuses the release with `gas ceiling exceeded` (its `job-refused` line names the estimate and the
padded limit it needed, and the job's file moves to `state/refused/`), nothing was sent and the proof is still good.
Raise the ceiling to that padded limit rounded up to the next 100,000 (keep it a bound: the recipient the proof names is
called with all the gas the transaction has), restart the relayer, read its new ceiling, and put the job back in the
inbox only while no transaction of the relayer is in flight (`state/inflight.json` absent):

```sh
"$D" sh 'grep -F "gas ceiling exceeded" /var/log/ferrata/bridge-relayer.log | tail -n 1'   # the job's NAME, the estimate and the padded limit L
"$D" sh 'sed -i "/^FERRATA_MAX_GAS=/d" /etc/ferrata/bridge.env && echo FERRATA_MAX_GAS=NEW >> /etc/ferrata/bridge.env && systemctl restart ferrata-bridge-relayer && sleep 5 && P=$(systemctl show -p MainPID --value ferrata-bridge-relayer) && tr "\0" "\n" < /proc/$P/environ | grep "^FERRATA_MAX_GAS="'
"$D" sh 'S=/var/lib/ferrata/bridge/relayer; test ! -e $S/state/inflight.json && mv $S/state/refused/NAME $S/inbox/NAME && echo requeued'
```

Then wait for it again with the two commands above (the job's file, then the `Release` event).

Without the host's relayer, the holder sends it. The journal must then name no relayer and a relay fee of 0, and
the vault holds the seal to exactly that journal. The files above name the registered relay fee (0.2 % of each
denomination in `vault/script/DeployVault.s.sol`'s defaults), so make them with `--self-send` instead:
`ferrata release --self-send --input-out release.input` (with the same five lines, the `.json` beside it). Prove and
wrap the release elsewhere from those two files, as the zone runs made theirs (`checkpoint/attestor/zone-bridge.sh`
stages `releases` and `wraps`: `ferrata-e2e prove` with the `.json` as `--meta`, `p254`, `e2e/crown/wrap.py`,
`groth16`). Then send `ferrata release --self-send --seal seal.hex --keystore me.json --password-file me.pass --send --yes`
(**SENDS on Sepolia**: the holder pays the gas, no relay fee; the CLI checks the call with `eth_call` first).

### 2.9 Check (reads only)

`RELEASE_TX` is the release's Ethereum transaction (the vault's `Release` event for `NOUT`, §2.8; with `--self-send`,
the hash `ferrata release ... --send` printed).

```sh
cast call "$VAULT" 'nextLeafIndex()(uint64)' --rpc-url "$SEPOLIA_RPC_URL"         # above LEAF (by more only if others deposited since)
cast receipt "$RELEASE_TX" --json --rpc-url "$SEPOLIA_RPC_URL" > release-receipt.json; jq -r .status release-receipt.json   # 0x1
T="$(cast keccak 'Release(bytes32,address,address,uint256,address,uint256,bytes32)')"; V="$(echo "$VAULT" | tr A-F a-f)"
jq -r --arg v "$V" --arg t "$T" '.logs[] | select(.address == $v and .topics[0] == $t) | .topics[1:][]' release-receipt.json   # NOut, the token, the recipient (32-byte words)
jq -r --arg v "$V" --arg t "$T" '.logs[] | select(.address == $v and .topics[0] == $t) | .data' release-receipt.json \
  | xargs cast abi-decode 'f()(uint256,address,uint256,bytes32)'                  # the amount, the relay fee's payee, the relay fee, the burn root
cast call "$VAULT" 'nullifierUsed(bytes32)(bool)' "$NOUT" --rpc-url "$SEPOLIA_RPC_URL"   # true
RB="$(jq -r .blockNumber release-receipt.json)"; python3 -I -c 'import sys; print(int(sys.argv[2].split()[0]) - int(sys.argv[1].split()[0]))' \
  "$(cast balance "$RECIPIENT" --block $((RB - 1)) --rpc-url "$SEPOLIA_RPC_URL")" "$(cast balance "$RECIPIENT" --block $((RB)) --rpc-url "$SEPOLIA_RPC_URL")"   # wei the recipient gained in that block
cast call "$VAULT" --data "$(cast tx "$RELEASE_TX" input --rpc-url "$SEPOLIA_RPC_URL")" --rpc-url "$SEPOLIA_RPC_URL" > replay.txt 2>&1; cat replay.txt
grep -q -e "$(cast sig 'NullifierAlreadyUsed()')" -e NullifierAlreadyUsed replay.txt && echo "replay refused: NullifierAlreadyUsed" || echo "STOP: the replay did not fail with NullifierAlreadyUsed"
```

What each must show (a status-1 receipt alone does not say that this burn paid this recipient): exactly one `Release`
event of the vault, with the nullifier `NOUT` (§2.8's plan), the token 0 (ETH) and `RECIPIENT`, each as a 32-byte word;
the amount the denomination, the payee the host relayer's address (`addresses.json`, §1; the holder's own with
`--self-send`), the relay fee the plan's (0 with `--self-send`), and the burn root `BURN_ROOT` (§2.7, from the
checkpoint's own `CheckpointFinalized` event); `nullifierUsed(NOUT)` true; the recipient's gain in that block what the plan said it receives (more or
less only if something else paid it in the same block: then say so in the record). The replay sends the mined
transaction's own calldata again (`cast tx ... input`; not `release.input`, which is the guest's input, not Ethereum
calldata): only a `NullifierAlreadyUsed` revert (selector `0xcad2ae02`) is the expected result, any other error is not.

### 2.10 What to keep: no check reads this run yet

No checker for this run exists in this repository. `scripts/verify.py lez040-run-zone-bridge-realcl` reads only the
devnet record `e2e/runs/zone-bridge-v040-realcl/` (its directory is fixed in the check, which holds the pre-F-1 image,
a 17-word journal and exactly two releases), and `scripts/verify-live-roundtrip.py` reads only the rc3 run of 24
November (its vault, `ferrata_bridge_b1`'s interface and its transactions are fixed in the script). Neither checks a
v0.4.0 run, and a record laid out like theirs is not checked by them. Until a checker for this run is written (for one
release, the post-F-1 journal of 18 words with the prover in word 17), what the run shows rests on what is kept, so keep
all of it, as files, with a `SHA256SUMS` of them beside them:

1. **What ran:** the build record of the tools used (`cli/results/v040-box-builds-5/`) and the SHA-256 of each host tool
   used (`/opt/ferrata/bin`); the vault's address, deployment block and `lezConfigId`; the zone's
   `/var/lib/ferrata/bridge/config.json`, `identity.json` and `params.json`; the site's `/programs.json`; every endpoint
   used, without credentials.
2. **Sepolia:** for the deposit, `submitCandidate`, `finalizeAttested` and the release (and the relayer's `claimOwed`,
   if it ran): `cast tx --json` (the full calldata), `cast receipt --json` and `cast block --json` of its block; the
   vault's events from its deployment block (`cast logs --json`); the reads of §2.0, §2.7 and §2.9 (`finalState`,
   `nextLeafIndex`, `checkpoints(IDX)`, `nullifierUsed(NOUT)`, the recipient's balances).
3. **The light client on LEZ:** the day-one kit's state (`/var/lib/ferrata/day1/state/`: the instance's Init and the
   updater's directory) and `/var/log/ferrata/updater.log`, with the updater's transactions and their receipts up to
   the record that covers `B`.
4. **The root import:** the stores `/var/lib/ferrata/bridge/lez-import/bridge-import-n<N>/` and `bridge-fees-n<N>/` whole
   (fetch and sign logs, the signed transactions, `tx/*/00.result.json`), `lez-import/fetch/` (the `eth_getProof`
   answers at the record's block) and `/var/log/ferrata/bridge-import.log`.
5. **LEZ:** for the imports, the claim and the burn, `getTransaction` and `getTransactionReceipt` (`lez-receipts.txt`
   holds the receipts), and the raw blocks (`getBlock`) from the instance's Init to the checkpoint's tip.
6. **The checkpoint:** its directory `/var/lib/ferrata/bridge/checkpoint/zone-<parent>-<tip>/` whole (the node's
   answers, the attestations, the input's meta and journal, `burns.json`, `state.json`, `summary.json`,
   `realblocks-crown.txt`), `requested.json`, the attestors' `rounds/tip-<tip>.json`, and the prover's result
   (`/var/lib/ferrata/bridge/prover/requests/done/zone-<parent>-<tip>.json`: the journal and the seal).
7. **The release:** `release.json`, the prover's result for `release-v040-1` (its journal and seal), the relayer's
   `state/done/` job files and its log's `job-done`, `finalized` and `fees-collected` lines, the ceiling it ran with
   (`relayer-max-gas.txt`, §2.0), and `release-plan.txt`. The host's logs rotate daily and keep five (compressed after
   the first): copy them, and every file above, within days of the run.
8. **The holder's side:** `deposit.txt`, `deposit-receipt.json`, `claim-plan.txt`, `claim-plan-2.txt`, `claim.txt`,
   `burn-plan.txt`, `burn.txt`, the `recover-*.txt` files, `checkpoint-request.txt`, `finalized.json`,
   `release-relayer.txt`, `release-receipt.json` and `replay.txt`. Never `release.input`, a seed, a keystore, a password
   or a wallet's home.

Public data cannot show which deposit a private claim consumed: the record shows the deposit, the claim applied, and
the burn and the release that followed, not the link between the deposit and the claim, which is what the private path
hides.

## 3. What it costs in Sepolia ETH

Gas of each transaction, as the rehearsal on the fork used it, and as the devnet of the real-consensus-layer run used
it (reth v2.11.0 under Amsterdam's rules, which raise the vault's gas; `e2e/runs/zone-bridge-v040-realcl/manifest.json`).
**Sepolia executes Amsterdam's rules now:** the block the rehearsal's capture read (12,231,715) has Amsterdam's header
fields (`blockAccessListHash`, `slotNumber`), while anvil 1.5.1 executes earlier rules. So the Amsterdam column is the
one to budget with; the fork column shows only what the same calls cost before Amsterdam.

| transaction | sender | gas, fork (anvil 1.5.1) | gas, Amsterdam (reth) | at 1 gwei | at 10 gwei |
|---|---|---|---|---|---|
| `depositETH` (the vault's first; a later one) | depositor | 229,766; 175,576 | 618,146; 306,520 | 0.00062 | 0.0062 |
| `submitCandidate` | relayer | 375,245 | 729,385 | 0.00073 | 0.0073 |
| `finalizeAttested` | relayer | 218,373 | 844,361 | 0.00084 | 0.0084 |
| `release` (the vault's first; a later one) | relayer | 427,110; 387,862 | 908,958; 519,842 | 0.00091 | 0.0091 |
| **one round trip** | | 1,250,494 | 3,100,850 | **0.0031** | **0.031** |

Prices when rehearsed (28 Nov 2026, 18:50Z, Sepolia blocks 12,231,798 to 12,231,817, `eth_feeHistory`:
[`fee-history.json`](results/v040-live-roundtrip-dryrun/fee-history.json)): base fee 16 wei, the 50th and 90th
percentile priority fees at most 1 gwei; so about 1 gwei per gas is what a wallet pays today. Besides the gas, the deposit sends the
denomination and its registered fees to the vault (0.001 ETH in the rehearsals), and the release pays the denomination
back to the burn's recipient less the 0.1 % checkpoint fee and the relay fee (0.000999 ETH of 0.001 in the rehearsals,
the relay fee there 0). The vault's deployment (V040-REDEPLOY.md §3.7, eight transactions) used 12,703,902 gas on the
fork (0.0127 ETH at 1 gwei).

## 4. The rehearsal (28 Nov 2026; nothing sent to Sepolia)

The record: [`results/v040-live-roundtrip-dryrun/`](results/v040-live-roundtrip-dryrun/README.md).

1. **The pre-F-1 Sepolia side on a fork (historical record)**: `vault/script/fork-rehearsal-31.sh` with the v0.4.0
   zone run's real proofs (`FERRATA_REHEARSAL_RUN=../e2e/runs/zone-bridge-v040`, fixture
   `test/real/fixtures/zone-bridge-v040.json`): anvil forked from a public Sepolia endpoint at block 12,231,782, the
   vault deployed by `script/deploy.sh` as the owner runs it (eight transactions, impersonated deployer), the deposits,
   the checkpoint submitted with its real `checkpoint_b_lez040` seal and final after Δ, both releases paid with their
   real `release_31` seals, a replay refused, and the watcher's and freeze authority's controls against a forged seal:
   **FORK REHEARSAL 31 OK**. These are the Sepolia transactions of §2.1, 2.7 and 2.8 (the CLI and the relayer send the
   same calls), on Sepolia's state, but executed by anvil 1.5.1 under rules earlier than Amsterdam's, which Sepolia now
   runs: its gas is not Sepolia's (§3).

   This run used the old ids `0xfb78cb93…`/`0x04a6ba29…`, `FerrataVault`, and 17-word two-argument submission. It did
   not rehearse the post-F-1 deployment. Its recipe now fails at id resolution. `vault/test/real/ZoneBridgeV040F1.t.sol`
   is the post-F-1 real-proof test, but it is not a fork rehearsal. The post-F-1 fork rehearsal with `FerrataVaultV040`,
   the new pair `0x250c31ce…`/`0x839ee9f3…`, and three-argument `submitCandidate(c, prover, seal)` is
   `vault/results/fork-rehearsal-v040-f1/` (30 November, `vault/script/fork-rehearsal-v040-f1.sh`: FORK REHEARSAL 31 OK;
   a record the redeploy's `post-f1-rehearsal` gate checks, not a rerun).
2. **The capture against Sepolia itself (reads only)**: `lez/scripts/fetch-attest-fixture.py --network sepolia` fetched
   Sepolia's newest finality update (Gloas layout), the execution block it finalizes, `eth_getProof` of an existing
   Sepolia vault's slots 0 and 1 there and its deposits, and the period update that gives the signing committee
   (period 1424's, naming period 1425's committee). `check-capture.py` in the record checks them offline: the
   committee's branch and the period update's finality branch, the finality update's branches and the block bound by
   keccak, the finalized root and block hash as a second provider serves them, and the aggregate signature by 474 of
   512 members of that committee, verified by FastAggregateVerify (`scripts/verifylib/bls12381.py`, the code that
   checks the devnet run's): **CAPTURE OK**. It does not chain that committee to a trusted Sepolia checkpoint (the
   period update's own signature is not checked; on LEZ the instance does that chaining, from its Init), nor
   re-verify the vault's proofs. These are the reads behind steps 2.3 and 2.4.
3. **Not rehearsed here**: the LEZ side on the public test network (it does not run v0.4.0 yet; the same LEZ
   transactions ran on zones of four v0.4.0 sequencers in the two zone records above), the host's bridge units on a
   v0.4.0 host (V040-REDEPLOY.md §6), and the CLI's `deposit` and `release` against the fork (the rehearsal's forge
   script sent the same calls). A review of this runbook found the release's gap (step 2.8) by reading the CLI and the
   host's script; a rehearsal of the CLI's release on v0.4.0 would have stopped there.
