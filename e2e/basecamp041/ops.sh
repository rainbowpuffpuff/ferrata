#!/usr/bin/env bash
# The steps around the user's in the U.1/U.2 run inside Logos Basecamp (e2e/basecamp041/hook.sh): roundtrip.mjs calls
# them between its clicks. The run's values come from $BC041_ENV (written by the hook: addresses, URLs, directories; no
# secret). Each prints its result as the last line of its output (one JSON line where it has one).
#   ops.sh import              the operator's import after the user's deposit: capture-anvil.py, crown-driver check,
#                              crown-driver crown-b --operator-only (the stand-in committee's finality update, bridge Init,
#                              Register ETH, ImportRoot n=1)
#   ops.sh fund                native LEZ for the user's private account /0 (seqnet-fund: the gas drop's stand-in)
#   ops.sh checkpoint-prove    the checkpoint over every transaction the sequencer applied (seqnet-txs, ci_zone checkpoint,
#                              its checks), then its REAL proof started in the background (BC041_PROVE: the rule (B) guest
#                              checkpoint_b_lez040 proven, identity_p254, the Groth16 wrap, verified against the image id)
#   ops.sh checkpoint-status   {done, rc, steps}: whether the proof has ended, and its step lines
#   ops.sh checkpoint-job      the proven checkpoint as a job in ferrata_relayer_module's inbox ({kind: checkpoint, journal,
#                              seal}); the relayer submits it and later finalizes it, each send approved in evm_signer_ui
#   ops.sh pass-time S WHAT    anvil's clock moved on S seconds
#   ops.sh chain [ADDR]        the chains' own state as one JSON line, read here (cast on anvil; seqnet-txs and the
#                              sequencer's RPC on LEZ), not through Basecamp, the modules or the view
#   ops.sh approve-lez NAME [reject]   the person at the LEZ role's wallet (its stand-in: seqnet-chain's role gate): waits
#                              for the role message the module asked for, records it, approves exactly that message (its
#                              SHA-256) with the role password (read from its file here, sent on stdin), or rejects it
#   ops.sh replay TX           the release transaction TX's calldata called again on the vault: it must revert with
#                              NullifierAlreadyUsed()
#   ops.sh records             the zone's transactions (seqnet-txs) into the record
#   ops.sh env                 the run's public values as JSON (for the test)
#   ops.sh time-record         the slots and execution header a LEZ Freeze, Pause or Tick may read its time from
#   ops.sh balances            the user's own native LEZ, public /0 and private /0 (BC041_GASDROP=1: nobody funds it)
#   ops.sh gasdrop-lines       the network's gas-drop relayer's own lines: its drops done and the jobs it refused
set -uo pipefail
. "${BC041_ENV:?BC041_ENV, the values of the run (hook.sh writes them)}"
say() { echo "[ops $(date -u +%T)] $*" >&2; }
die() { echo "ops: $*" >&2; exit 1; }
lower() { tr 'A-F' 'a-f'; }
call() { cast call "$VAULT" "$@" --rpc-url "$RPC"; }
eth_now() { cast block --rpc-url "$RPC" latest --json | jq -r '.timestamp' | xargs printf '%d\n'; }
head_block() { curl -fsS -m 10 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$SEQ" | jq -r .result; }
ci_zone() {
  if [ -n "${CI_RT_LEZ_HOME:-}" ]; then env -u RISC0_SERVER_PATH RISC0_HOME="$CI_RT_LEZ_HOME" "$B/ci_zone" "$@"; else "$B/ci_zone" "$@"; fi
}
A="$M/approver"; mkdir -p "$A" "$R/lez" "$R/eth" "$R/checkpoint"
CPD="$W/checkpoint"

case "${1:-}" in
  import)
    slots="$("$B/crown-driver" capture-slots | jq -r '.slots[].slot')"
    sargs=(); for s in $slots; do sargs+=(--slot "$s"); done
    rm -rf "$W/capture-1"
    python3 -I "$REPO/lez/crown/capture-anvil.py" --rpc "$RPC" --vault "$VAULT" --from-block "$FROM" "${sargs[@]}" "$W/capture-1" \
      > "$W/capture-1.log" 2>&1 || { tail -n 20 "$W/capture-1.log" >&2; die "the capture of the vault"; }
    "$B/crown-driver" check --chain stand-in --program-bin "$B/ferrata_lez.bin" --bridge-bin "$B/ferrata_bridge.bin" \
      --capture "$W/capture-1" --identity "$SA" --operator-only yes > "$W/check.log" 2>&1 || { tail -n 20 "$W/check.log" >&2; die "crown-driver check"; }
    "$B/crown-driver" crown-b --chain stand-in "${D[@]}" --identity "$SA" --capture "$W/capture-1" --private fake --operator-only yes \
      --session-out "$W/session-b.json" --notes-out "$W/notes.json" > "$R/lez/crown-b-operator.log" 2>&1 \
      || { tail -n 25 "$R/lez/crown-b-operator.log" >&2; die "crown-driver crown-b --operator-only"; }
    jq '{blocks, configId, vault, steps: [.steps[] | {step, status, block, tx_hash: (.tx_hash // .tx)}]}' "$W/session-b.json" > "$R/lez/operator-steps.json" 2>/dev/null \
      || cp "$W/session-b.json" "$R/lez/operator-steps.json"
    n_applied="$(jq '[.steps[] | select(.status == "applied")] | length' "$W/session-b.json")"
    n_steps="$(jq '.steps | length' "$W/session-b.json")"
    [ "$n_steps" -ge 3 ] && [ "$n_applied" = "$n_steps" ] || die "the operator's steps: $n_applied of $n_steps applied"
    cp "$W/capture-1/fixture.json" "$R/lez/capture-1-fixture.json" 2>/dev/null || true
    jq -c -n --argjson block "$(jq '.block // null' "$W/capture-1/fixture.json" 2>/dev/null || echo null)" \
      --argjson steps "$(jq -c '[.steps[] | {step, status}]' "$W/session-b.json")" '{import: "applied", fixture_block: $block, steps: $steps}'
    ;;
  fund)
    "$B/seqnet-fund" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
      --faucet-home "$W/faucet" > "$W/fund.out" 2> "$W/fund.err" || { tail -n 20 "$W/fund.err" >&2; die "seqnet-fund"; }
    grep '^{' "$W/fund.out" > "$R/lez/fund.jsonl"
    jq -c -s '{fund: [.[] | {step, tx, amount, fee_paid_in_the_proof}]}' "$R/lez/fund.jsonl"
    ;;
  checkpoint-prove)
    [ ! -f "$CPD/prove.pid" ] || die "a checkpoint proof was started already ($CPD/prove.pid)"
    "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-all" --bridge-account "$BRIDGE" --attest-account "$ATTEST" \
      --txs-json "$W/txs.json" > "$R/lez/transactions-at-checkpoint.tsv" 2> "$W/txs.err" || { tail -n 5 "$W/txs.err" >&2; die "seqnet-txs"; }
    mkdir -p "$CPD"
    # The checkpoint's prover (the post-F-1 guest's journal word 17, the checkpoint-fee recipient): the relayer, which
    # submits the candidate.
    ci_zone checkpoint --identity "$W/ci-identity.json" --txs "$W/txs.json" --out-dir "$CPD" \
      ${PROVER_IN_JOURNAL:+--prover "$RELAYER"} > "$W/ci-zone.log" 2>&1 || { tail -n 10 "$W/ci-zone.log" >&2; die "ci_zone checkpoint"; }
    CP="$CPD/cp-ci-b.json"
    cp "$CP" "$R/checkpoint/"
    [ "$(jq -r .burnCount "$CP")" = 1 ] || die "the checkpoint counts $(jq -r .burnCount "$CP") burns, not 1"
    [ "$(jq -r .parentState "$CP" | lower)" = "$(echo "$GS" | lower)" ] || die "the checkpoint does not start at the vault's genesis state"
    WORD17="$(python3 -I -c 'import sys; j = bytes.fromhex(sys.argv[1].removeprefix("0x")); print(len(j) // 32, j[544:].hex())' "$(jq -r .journal "$CP")")"
    if [ -n "${PROVER_IN_JOURNAL:-}" ]; then
      [ "$WORD17" = "18 000000000000000000000000$(echo "${RELAYER#0x}" | lower)" ] || die "the checkpoint's journal is not 18 words naming the relayer as its prover ($WORD17)"
    fi
    # The real proof, in the background (its steps in cp-ci-b.steps.txt; the GPU only through its lock, and only when
    # nobody holds it: GPU_WAIT 5 s, else the CPU, 5 threads). Its output is not this call's: the test reads this call's
    # output to its end, which a background job holding it would put off until the proof is done.
    mkdir -p "$W/prove-tmp"
    rm -f "$CPD/prove.rc"
    ( trap '' HUP
      nice -n 15 env PROGRAM="$B/checkpoint_b.bin" IMAGE="$CPB_ID" THREADS=5 GPU_WAIT=5 PROVE_TMP="$W/prove-tmp" \
        bash "$PROVE" "$CPD" cp-ci-b > "$CPD/prove.log" 2>&1
      echo $? > "$CPD/prove.rc.tmp" && mv "$CPD/prove.rc.tmp" "$CPD/prove.rc" ) < /dev/null > /dev/null 2>&1 &
    echo $! > "$CPD/prove.pid"
    say "the checkpoint's proof started (pid $(cat "$CPD/prove.pid")): $(jq '[.blocks[] | length] | add' "$W/txs.json") zone transactions in $(jq '.blocks | length' "$W/txs.json") blocks"
    jq -c --argjson txs "$(jq '[.blocks[] | length] | add' "$W/txs.json")" --argjson blocks "$(jq '.blocks | length' "$W/txs.json")" \
      '{burnCount, burnRoot, parentState, newState, zone_txs: $txs, zone_blocks: $blocks, proving: true}' "$CP"
    ;;
  checkpoint-status)
    [ -f "$CPD/prove.pid" ] || die "no checkpoint proof was started"
    rc="$(cat "$CPD/prove.rc" 2>/dev/null || echo "")"
    jq -c -n --arg rc "$rc" --arg steps "$(cat "$CPD/cp-ci-b.steps.txt" 2>/dev/null)" \
      '{done: ($rc != ""), rc: (if $rc == "" then null else ($rc | tonumber) end), steps: ($steps | split("\n") | map(select(length > 0)))}'
    ;;
  checkpoint-job)
    [ "$(cat "$CPD/prove.rc" 2>/dev/null)" = 0 ] || die "the checkpoint's proof has not succeeded (rc $(cat "$CPD/prove.rc" 2>/dev/null || echo none))"
    X="$CPD/cp-ci-b.prove/receipts"
    [ -s "$X/seal.hex" ] && [ -s "$X/receipt-groth16.bin" ] || die "no Groth16 seal in $X"
    cp "$CPD/cp-ci-b.steps.txt" "$R/checkpoint/prove-steps.txt"
    sha256sum "$X"/receipt-succinct.bin "$X"/receipt-groth16.bin "$X"/seal.hex | sed "s#$X/##" > "$R/checkpoint/receipts-sha256.txt"
    cp "$X/seal.hex" "$R/checkpoint/seal.hex"
    journal="$(jq -r .journal "$CPD/cp-ci-b.json")"; journal="0x${journal#0x}"
    seal="$(tr -d ' \n' < "$X/seal.hex")"; seal="0x${seal#0x}"
    mkdir -p "$W/relayer-inbox"
    jq -n --arg j "$journal" --arg s "$seal" '{kind: "checkpoint", journal: $j, seal: $s}' > "$W/relayer-inbox/.checkpoint.json.tmp"
    mv "$W/relayer-inbox/.checkpoint.json.tmp" "$W/relayer-inbox/checkpoint.json"
    jq -c -n --arg s "${seal:0:10}" --argjson n "$(( (${#seal} - 2) / 2 ))" '{job: "checkpoint.json", seal_selector: $s, seal_bytes: $n}'
    ;;
  pass-time)
    shift; s="${1:?pass-time S WHAT}"; shift
    cast rpc evm_increaseTime "$s" --rpc-url "$RPC" > /dev/null && cast rpc evm_mine --rpc-url "$RPC" > /dev/null || die "evm_increaseTime"
    say "anvil's clock moved on $s s: $* (Ethereum time now $(eth_now))"
    jq -c -n --argjson s "$s" --argjson now "$(eth_now)" '{passed_s: $s, eth_time: $now}'
    ;;
  chain)
    shift; fresh="${1:-}"
    ETH0=0x0000000000000000000000000000000000000000
    j="$(jq -n -c --argjson b "$(cast block-number --rpc-url "$RPC")" --argjson now "$(eth_now)" --arg d "$DEPOSITOR" \
      --arg u "$(cast balance "$DEPOSITOR" --rpc-url "$RPC")" --arg v "$(cast balance "$VAULT" --rpc-url "$RPC")" \
      --arg r "$(cast balance "$RELAYER" --rpc-url "$RPC")" --arg f "$(cast balance "$FREEZER" --rpc-url "$RPC")" \
      --arg fs "$(call 'finalState()(bytes32)')" --arg fz "$(call 'tokenDepositsFrozenUntil(address)(uint256)' "$ETH0" | awk '{print $1}')" \
      --arg nl "$(call 'nextLeafIndex()(uint64)' | awk '{print $1}')" \
      '{eth: {block: $b, time: $now, user: $d, user_balance_wei: $u, vault_balance_wei: $v, relayer_balance_wei: $r, freezer_balance_wei: $f,
              final_state: $fs, eth_deposits_frozen_until: $fz, next_leaf_index: $nl}}')"
    for ev in 'Deposit(address,uint64,uint64,address,uint256,bytes32)' \
              'Release(bytes32,address,address,uint256,address,uint256,bytes32)' \
              'CandidateSubmitted(bytes32,bytes32,bytes32,uint64,uint64,bool,uint256,uint64,bytes32,uint32,uint32)' \
              'CheckpointFinalized(uint256,bytes32,bytes32,bytes32,uint64,uint64,bool,uint64,bytes32,uint32,uint32)' \
              'TokenDepositsFrozenSet(address,bool,uint256)' 'OwedCredited(address,address,uint256)' \
              'CheckpointsRevoked(uint256,uint256,bytes32)'; do
      topic="$(cast keccak "$ev")"
      logs="$(cast logs --rpc-url "$RPC" --address "$VAULT" --from-block "$FROM" "$topic" --json 2>/dev/null \
        | jq -c '[.[] | {block: .blockNumber, tx: .transactionHash, topics: .topics[1:], data: .data}]' 2>/dev/null)"
      j="$(echo "$j" | jq -c --arg k "${ev%%(*}" --argjson l "${logs:-[]}" '.eth.logs[$k] = $l')"
    done
    if [ -n "$fresh" ]; then j="$(echo "$j" | jq -c --arg a "$fresh" --arg b "$(cast balance "$fresh" --rpc-url "$RPC")" '.eth.fresh = {address: $a, balance_wei: $b}')"; fi
    "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-check" --bridge-account "$BRIDGE" --attest-account "$ATTEST" \
      > "$W/chain-txs.tsv" 2> "$W/chain-txs.err"
    # The zone's transactions, without its per-block system transactions: a program with a transaction in at least 9 of
    # 10 blocks that hold any, and at least 20 (LEZ v0.4.1 adds two to every block; their ids and counts are kept in
    # per_block). Read through a file: the list outgrows one argument (128 KiB).
    tail -n +2 "$W/chain-txs.tsv" | jq -R -s -c 'split("\n") | map(select(length > 0) | split("\t")
      | {block: (.[0] | tonumber), tx: .[4], kind: .[5], reverted: (.[6] == "true"), program: .[7], variant: .[8], visible: .[9]})
      | (map(.block) | unique | length) as $nb
      | (group_by(.program) | map({p: .[0].program, n: length}) | map(select(.n >= 20 and .n * 10 >= $nb * 9))) as $sys
      | {blocks: $nb, per_block: ($sys | map({(.p): .n}) | add // {}),
         txs: map(select(.program as $p | ($sys | map(.p) | index($p)) == null))}' > "$W/chain-txs.json"
    echo "$j" | jq -c --argjson h "$(head_block)" --slurpfile t "$W/chain-txs.json" \
      '.lez = {head: $h, blocks_with_txs: $t[0].blocks, per_block: $t[0].per_block, txs: $t[0].txs}'
    ;;
  approve-lez)
    shift; name="${1:?approve-lez NAME}"; decision="${2:-approve}"
    gate() { curl -fsS -m 600 --data-binary @- "$CHAIN_URL" <<< "$1"; }   # the body on stdin: no password in argv
    p=""
    for _ in $(seq 240); do
      pend=$(gate '{"method":"module.role_pending","params":{}}'); p=$(jq -c '.result.pending | last // empty' <<< "$pend" 2>/dev/null)
      [ -n "$p" ] && break; sleep 0.5
    done
    [ -n "$p" ] || die "approve-lez $name: no role message is held at the role wallet"
    echo "$p" > "$A/lez-$name.held.json"
    id=$(jq -r .approval_id <<< "$p"); sha=$(jq -r .message_sha256 <<< "$p")
    if [ "$decision" = reject ]; then
      gate "$(jq -c -n --arg id "$id" '{method: "module.reject_role", params: {approval_id: $id}}')" > "$A/lez-$name.decision.json"
    else
      gate "$(jq -c -n --arg id "$id" --arg sha "$sha" --rawfile pw "$KD/lez-role.pass" \
        '{method: "module.approve_role", params: {approval_id: $id, message_sha256: $sha, password: $pw}}')" > "$A/lez-$name.decision.json"
    fi
    jq -e '.ok == true' "$A/lez-$name.decision.json" > /dev/null || die "approve-lez $name: $(head -c 400 "$A/lez-$name.decision.json")"
    say "role wallet: $decision $name ($id: $(jq -r .what <<< "$p"))"
    jq -c --arg d "$decision" '{decision: $d, approval_id, what, role, message_sha256}' <<< "$p"
    ;;
  replay)
    shift; tx="${1:?replay TX}"
    input="$(cast tx "$tx" input --rpc-url "$RPC")"
    from="$(cast tx "$tx" from --rpc-url "$RPC")"
    rc=0
    cast call "$VAULT" "$input" --from "$from" --rpc-url "$RPC" > "$R/eth/replay.txt" 2>&1 || rc=$?
    want="$(cast sig 'NullifierAlreadyUsed()')"
    sel="$(grep -o -i -- "$want" "$R/eth/replay.txt" | head -n 1 | lower)"
    jq -c -n --arg tx "$tx" --arg from "$from" --argjson rc "$rc" --arg want "$want" --arg sel "$sel" --arg out "$(head -c 300 "$R/eth/replay.txt")" \
      '{tx: $tx, from: $from, exit: $rc, reverted: ($rc != 0), selector: $sel, nullifier_already_used: ($sel == $want), out: $out}'
    ;;
  records)
    "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-wallet-records" --bridge-account "$BRIDGE" --attest-account "$ATTEST" \
      > "$R/lez/transactions.tsv" 2> "$W/txs-records.err" || true
    echo "{\"records\": \"$(wc -l < "$R/lez/transactions.tsv") lines\"}"
    ;;
  env)
    # The run's public values for the test (no secret: key and password files are named by the hook, never read here).
    jq -c -n --arg rpc "$RPC" --arg chain "$CHAIN" --arg vault "$VAULT" --arg from "$FROM" --arg dep "$DEPOSITOR" --arg rel "$RELAYER" \
      --arg fz "$FREEZER" --arg adm "$DEPLOYER" --arg url "$CHAIN_URL" --arg cid "$CID" --arg gs "$GS" --arg g16 "$G16" --arg seq "$SEQ" \
      --arg rl "${RL:-}" --arg gseq "${GSEQ:-}" --arg gwp "${GWP:-}" \
      '{rpc: $rpc, chain_id: ($chain | tonumber), vault: $vault, from_block: ($from | tonumber), depositor: $dep, relayer: $rel,
        freeze_authority: $fz, admin: $adm, chain_url: $url, config_id: $cid, genesis_state: $gs, groth16_verifier: $g16, sequencer: $seq,
        gasdrop: (if $rl == "" then null else {relayer: $rl, gateway_rpc: $gseq, terms: ("http://127.0.0.1:" + $gwp + "/relayer/gas-drop")} end)}'
    ;;
  balances)
    # The user's own native LEZ (public /0 and private /0), read by its own wallet from the zone, as the gas drop's hooks
    # read it (seqnet-fund --balances, a wallet of its own): {"public_0", "private_0"}.
    b="$("$B/seqnet-fund" --balances --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$W/balances-wallet" \
      --lez-password-file "$U/lez.pass" 2> "$W/balances.err" | grep '^{' | tail -n 1)"
    [ -n "$b" ] || { tail -n 5 "$W/balances.err" >&2; die "seqnet-fund --balances"; }
    echo "$b"
    ;;
  time-record)
    # What a LEZ Freeze, Pause or Tick reads its time from, besides the record's slot (the import's, which the module's
    # registry names): the execution block the stand-in committee finalized for the operator's import, its RLP header
    # (the capture's header.rlp, whose hash is the stand-in's: anvil's fork writes a zero state root) and its timestamp
    # in seconds (the record's attested time).
    hdr="$(xxd -p "$W/capture-1/header.rlp" 2>/dev/null | tr -d '\n')"
    [ -n "$hdr" ] || die "no header.rlp in the capture"
    jq -c --arg h "0x$hdr" '{header: $h, block: .block, timestamp: .timestamp}' "$W/capture-1/fixture.json"
    ;;
  gasdrop-lines)
    # The network's gas-drop relayer, in its own words (gasdrop.sh run's stdout, the lines the gas drop's hooks read).
    [ -n "${GD:-}" ] && [ -r "$GD/relayer.out" ] || die "no gas-drop relayer in this run"
    grep '^{' "$GD/relayer.out" | jq -s -c '{done: ([.[] | select(.event == "job-done" and .result.kind == "gas-drop")] | length),
      refused: ([.[] | select(.event == "job-refused")] | length),
      deferred: ([.[] | select(.event == "job-deferred")] | length),
      drops: [.[] | select(.event == "job-done" and .result.kind == "gas-drop") | .result
        | {amount, applied, sealed, nullifier, oneTimeAddress, tx, sends}]}'
    ;;
  *) sed -n '2,27p' "${BASH_SOURCE[0]}"; exit 2 ;;
esac
