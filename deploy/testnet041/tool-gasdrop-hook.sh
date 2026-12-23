#!/usr/bin/env bash
# RFP-022 U.5 and Priv.7: the `ferrata` tool's private claim and burn with no gas-drop setting at all, their LEZ fees
# paid by the relayer the network publishes, on a LEZ v0.4.1 standalone sequencer that verifies every proof. The round
# trip's hook (FERRATA_CI_RT_HOOK) when cli/v040/roundtrip.sh runs it; real proofs (RISC0_DEV_MODE unset but for step
# "a dev-mode receipt", whose fake receipt must be refused). Everything up to the mini-app is
# deploy/testnet041/miniapp-gasdrop-hook.sh's, run unchanged (the zone and its programs, the vault on a plain anvil, the
# user's private deposit of 0.01 ETH, the operator's import, the network's gas-drop relayer as gasdrop.sh runs it, the
# test network's gateway in front of the sequencer), with the same settings (MINIAPP_*). Then the user, whose
# --sequencer is the gateway's /rpc:
#   no native LEZ         the user's public /0 and private /0 hold 0 (read by its own wallet from the zone)
#   claim: the dry run    held by the deposit's claim delay; its `fee payer:` line names the network's relayer, read from
#                         the gateway, and what that relayer learns; then the delay passes on anvil's clock
#   the opt-out, sent     claim --no-gas-drop --send --yes: the user's own account would pay and has nothing: it stops,
#                         nothing sent, nothing asked of the relayer
#   a dev-mode receipt    the same claim's gas-drop job made under RISC0_DEV_MODE=1 (a copy of the wallet, a directory for
#                         an inbox): the gateway, whose checker verifies real receipts only, refuses it (400) before it
#                         counts
#   the claim             claim --send --yes: the guest fetched from the gateway and pinned, the receipt proven and
#                         posted, checked by the gateway, the relayer's sealed credit received by a one-time account, the
#                         claim proven with that account paying; applied; the user still holds no native LEZ
#   the job again         the finished job posted again: 409; the checker on it: accepted as it is, refused with another
#                         account's key, with a byte of its journal changed, and for another relayer
#   burn: the dry runs    with no setting the one-time account pays; --no-gas-drop names the user's own account; with the
#                         record of drops set aside the burn stops while a relayer is published
#   the burn              burn --send --yes (0.001 ETH to a fresh address): paid by what the drop left; applied; the user
#                         still holds no native LEZ, and 0.009 ETH of the wrapped token
# Records in CI_RT_OUT: steps.tsv, user/ (every command and what it printed), lez/, tool/ (the terms served, the balances,
# GNU time of the claim and the burn, the checker's answers, facts.json).
set -uo pipefail
MINI="$CI_RT_REPO/deploy/testnet041/miniapp-gasdrop-hook.sh"
for m in '^# ---- the mini-app' '^M="$R/miniapp"'; do
  grep -q -- "$m" "$MINI" || { echo "tool-gasdrop hook: $MINI has no line '$m'" >&2; exit 1; }
done
# TOOLRUN_R0VM: another r0vm 3.1.0 for every proof of this run (one that proves on a GPU, say); unset, the round trip's.
if [ -n "${TOOLRUN_R0VM:-}" ]; then
  "$TOOLRUN_R0VM" --version 2>/dev/null | grep -q -E '(^| )3\.1\.0$' || { echo "tool-gasdrop hook: $TOOLRUN_R0VM is not r0vm 3.1.0" >&2; exit 1; }
  export RISC0_SERVER_PATH="$TOOLRUN_R0VM"
fi
eval "$(sed -n '1,/^# ---- the mini-app/p' "$MINI" | sed 's#^M="$R/miniapp"#M="$R/tool"#')"

unset FERRATA_GAS_DROP_INBOX FERRATA_GASDROP_ELF FERRATA_NO_GAS_DROP
BR="$B/ferrata_bridge.bin"
F0=("${FE[@]}" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE")
F=("${F0[@]}" --sequencer "$GSEQ")
RECIPIENT=0x00000000000000000000000000000000000B0B02
own_line='^fee payer: your private account that proves'
balances() { # the user's own native LEZ, read by its own wallet from the zone: {"public_0", "private_0"}
  "$B/seqnet-fund" --balances --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$U/lez-wallet" --lez-password-file "$U/lez.pass" \
    2> "$W/balances.err" | grep '^{' | tail -n 1
}
holds_none() { # NAME WHEN: the user's own native LEZ is 0 and 0
  local b; b="$(balances)"; echo "${b:-null}" > "$M/user-native-$1.json"
  [ "$(echo "$b" | jq -r '.public_0 + "/" + .private_0' 2>/dev/null)" = "0/0" ] || die "the user's own native LEZ $2: '${b:-unread}' $(tail -n 2 "$W/balances.err" | tr '\n' ' ')"
}
private_txs() { "$B/seqnet-txs" --sequencer "$SEQ" --home "$W/txs-gd" --bridge-account "$BRIDGE" --attest-account "$ATTEST" 2>/dev/null \
  | awk -F'\t' 'NR > 1 && $6 == "private"' | wc -l; }
jobs_seen() { grep '^{' "$GD/relayer.out" 2>/dev/null | jq -s '[.[] | select(.event == "job-done" or .event == "job-refused")] | length'; }
post_job() { curl -s -o "$2" -w '%{http_code}' -H 'content-type: application/json' --data-binary @"$1" "http://127.0.0.1:$GWP/relayer/gas-drop"; }
payer_line() { grep -m1 '^fee payer:' "$R/user/$1.txt"; }

begin "no native LEZ"
holds_none before "before its claim"
u 02-scan "${F[@]}" scan || die "scan"
ok "the user's public /0 and private /0 hold 0 native LEZ"

begin "claim: the dry run"
if u 03-claim-held "${F[@]}" claim --bridge-program "$BR"; then die "the claim was not held by its delay"; fi
case "$(payer_line 03-claim-held)" in
  "fee payer: a fresh one-time private account, credited (sealed) by the network's gas-drop relayer $RL (published at http://127.0.0.1:$GWP/relayer/gas-drop"*"relay fee"*) ;;
  *) die "the dry run does not name the network's relayer: $(payer_line 03-claim-held | cut -c1-300) $(tail -n 2 "$R/user/03-claim-held.txt" | tr '\n' ' ' | cut -c1-300)" ;;
esac
until="$(grep -o -E 'from Ethereum block [0-9]+' "$R/user/03-claim-held.txt" | head -n 1 | awk '{print $NF}')"
[ -n "$until" ] || die "the held claim names no first block (user/03-claim-held.txt)"
now="$(cast block-number --rpc-url "$RPC")"; n=$(( until - now + 1 )); [ "$n" -lt 1 ] && n=1
cast rpc anvil_mine "$(printf '0x%x' "$n")" --rpc-url "$RPC" > /dev/null || die "anvil_mine"
ok "with no setting the fee payer is a one-time account credited by the network's relayer $RL, read from the gateway; held by the claim delay ($n blocks, then let pass on anvil)"

begin "the opt-out, sent"
before="$(private_txs)"
if u 04-claim-opt-out "${F[@]}" claim --bridge-program "$BR" --no-gas-drop --send --yes; then die "the opt-out claim went through with no native LEZ of the user's own"; fi
grep -q "$own_line" "$R/user/04-claim-opt-out.txt" || die "the opt-out does not name the user's own account: $(payer_line 04-claim-opt-out | cut -c1-200)"
[ "$(private_txs)" = "$before" ] && [ -z "$(ls -A "$GD/inbox")" ] && [ "$(jobs_seen)" = 0 ] || die "the opt-out sent or asked something"
ok "--no-gas-drop names the user's own account, which holds nothing: stopped ($(grep -m1 -o -i 'fee reserve.\{0,80\}\|holds.\{0,60\}' "$R/user/04-claim-opt-out.txt" | head -n 1)); nothing sent, nothing asked of the relayer"

begin "a dev-mode receipt"
cp -a "$U/lez-wallet" "$W/fake-wallet"; mkdir -p "$W/fake-inbox"
u 05-claim-dev-receipt env RISC0_DEV_MODE=1 timeout 300 "${FE[@]}" --lez-wallet "$W/fake-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
  --sequencer "$SEQ" claim --bridge-program "$BR" --gas-drop-inbox "$W/fake-inbox" --relayer "$RL" --gas-drop-elf "$GUEST" --gas-drop-wait 1 --send --yes \
  && die "the claim with a dev-mode receipt and no relayer went through"
FAKE="$(find "$W/fake-inbox" -name 'gas-drop-*.json' | head -n 1)"
[ -n "$FAKE" ] && jq -e '.receipt.inner.Fake' "$FAKE" > /dev/null || die "no dev-mode job was written: $(tail -n 2 "$R/user/05-claim-dev-receipt.txt" | tr '\n' ' ' | cut -c1-300)"
code="$(post_job "$FAKE" "$M/dev-receipt-answer.json")"
curl -fsS -m 5 "http://127.0.0.1:$GWP/relayer/gas-drop" > "$M/terms-after-dev-receipt.json" 2>/dev/null
[ "$code" = 400 ] && grep -q 'does not check' "$M/dev-receipt-answer.json" && [ -z "$(ls -A "$GD/inbox")" ] \
  && jq -e '.pending == 0 and .accepting' "$M/terms-after-dev-receipt.json" > /dev/null || die "the gateway's answer to a dev-mode receipt: $code $(head -c 300 "$M/dev-receipt-answer.json")"
ok "the same claim's job with a dev-mode receipt: the gateway answers 400 ($(jq -r .error "$M/dev-receipt-answer.json" | cut -c1-160)); its inbox stays empty"

begin "the claim"
t0=$(date +%s)
for try in 1 2 3; do  # the tool waits 600 s for the credit by default; run again it resumes the same drop
  n6=06-claim; [ "$try" = 1 ] || n6="06-claim-again-$try"
  u "$n6" /usr/bin/time -v -o "$M/time-claim-$try.txt" "${F[@]}" claim --bridge-program "$BR" --send --yes && break
  grep -q 'no credit to the one-time account' "$R/user/$n6.txt" && [ "$try" -lt 3 ] || die "the claim: $(tail -n 4 "$R/user/$n6.txt" | tr '\n' ' ' | cut -c1-500); relayer: $(tail -n 3 "$GD/relayer.err" | tr '\n' ' ' | cut -c1-300)"
done
CLAIM_TX="$(wait_tx "$R/user/$n6.txt")" || die "the claim was not applied"
CLAIM_S=$(( $(date +%s) - t0 ))
ONE_TIME="$(cat "$R"/user/06-claim*.txt | grep -o -E 'gas drop: one-time account 0x[0-9a-f]{64}' | awk '{print $NF}' | sort -u)"
JOB="$(cat "$R"/user/06-claim*.txt | grep -o -E 'went to http://127.0.0.1:[0-9]+/relayer/gas-drop \(job gas-drop-[0-9a-f]{64}\.json\)' | head -n 1)"
DROP="$(grep '^{' "$GD/relayer.out" | jq -s -c '[.[] | select(.event == "job-done" and .result.kind == "gas-drop") | .result] | first // empty')"
[[ "$ONE_TIME" =~ ^0x[0-9a-f]{64}$ ]] && [ -n "$JOB" ] && [ -n "$DROP" ] && [ "$(echo "$DROP" | jq -r .oneTimeAddress)" = "$ONE_TIME" ] \
  || die "the claim's drop: one-time '$ONE_TIME', job '$JOB', relayer '$DROP'"
holds_none after-claim "after its claim"
PRIV="$(holding private 07-recover)" || die "the holding after the claim could not be read"
[ "$PRIV" = 10000000000000000 ] || die "the user's private /0 holds $PRIV after the claim, not 0.01 ETH"
ok "LEZ tx $CLAIM_TX applied $CLAIM_S s after the command; its fee paid by one-time account $ONE_TIME from the relayer's sealed credit ($(echo "$DROP" | jq -c '{tx, amount, sealed, sends}')); the job checked and taken by the gateway; the user holds 0.01 ETH, private, and still no native LEZ"

begin "the job again"
DONE_JOB="$(find "$GD/state/done" -name 'gas-drop-*.json' 2>/dev/null | head -n 1)"
[ -n "$DONE_JOB" ] || die "no finished job in the relayer's state/done"
seen="$(jobs_seen)"; code="$(post_job "$DONE_JOB" "$M/repost-answer.json")"; sleep 8
[ "$code" = 409 ] && grep -q 'taken already' "$M/repost-answer.json" && [ -z "$(ls -A "$GD/inbox")" ] && [ "$(jobs_seen)" = "$seen" ] \
  || die "the finished job posted again: $code $(head -c 300 "$M/repost-answer.json")"
check() { # NAME RELAYER < JOB: the gateway's checker, its answer one line of checker.jsonl; status 0 accepted
  local a rc
  a="$("$MB/ferrata-gasdrop" check-job --image-id "$GUEST_ID" --relayer "$2" --chain-id "$CHAIN" --vault "$VAULT" 2>/dev/null)"; rc=$?
  jq -n -c --arg job "$1" --argjson a "${a:-null}" --argjson rc "$rc" '{job: $job, exit: $rc, answer: $a}' >> "$M/checker.jsonl"; return "$rc"
}
check "as the user made it" "$RL" < "$DONE_JOB" || die "the checker refuses the real job: $(tail -n 1 "$M/checker.jsonl")"
jq -c --arg k "0x$(printf 'ab%.0s' $(seq 32))" '.oneTimeNpk = $k' "$DONE_JOB" > "$W/job-key.json"
jq -c '.receipt.journal.bytes[40] = ((.receipt.journal.bytes[40] + 1) % 256)' "$DONE_JOB" > "$W/job-journal.json"
check "the one-time account's key replaced" "$RL" < "$W/job-key.json" && die "the checker takes a job whose key is another account's"
check "a byte of the receipt's journal changed" "$RL" < "$W/job-journal.json" && die "the checker takes a changed journal"
check "for another relayer" "0x$(printf '11%.0s' $(seq 32))" < "$DONE_JOB" && die "the checker takes a job that names another relayer"
ok "posted again: 409, nothing checked or handed over; the checker accepts the job as made and refuses it with another account's key, with a changed journal and for another relayer ($(jq -s -c '[.[1:][].answer.reason // "no answer" | .[0:70]]' "$M/checker.jsonl"))"

begin "burn: the dry runs"
u 08-burn-dry-run "${F[@]}" burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program "$BR" || die "the burn's dry run"
case "$(payer_line 08-burn-dry-run)" in "fee payer: the one-time account $ONE_TIME of a gas drop"*) ;; *) die "the burn's fee payer: $(payer_line 08-burn-dry-run | cut -c1-300)" ;; esac
LEFT="$(payer_line 08-burn-dry-run | grep -o -E 'from the [0-9]+ native LEZ' | grep -o -E '[0-9]+')"
u 09-burn-dry-run-opt-out "${F[@]}" burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program "$BR" --no-gas-drop || die "the burn's dry run with --no-gas-drop"
grep -q "$own_line" "$R/user/09-burn-dry-run-opt-out.txt" || die "the opt-out's fee payer: $(payer_line 09-burn-dry-run-opt-out | cut -c1-300)"
REC="$U/lez-wallet/ferrata-gas-drops.json"; mv "$REC" "$REC.aside" || die "no record of drops beside the wallet"
if u 10-burn-no-drop "${F[@]}" burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program "$BR"; then die "the burn went on with no drop left while a relayer is published"; fi
grep -q 'add --no-gas-drop to confirm' "$R/user/10-burn-no-drop.txt" || die "the burn with no drop left: $(tail -n 2 "$R/user/10-burn-no-drop.txt" | tr '\n' ' ' | cut -c1-300)"
mv "$REC.aside" "$REC"
ok "with no setting the drop's one-time account pays, from the $LEFT native LEZ the claim left; --no-gas-drop names the user's own account; with no drop left the burn stops until --no-gas-drop confirms it"

begin "the burn"
t0=$(date +%s)
u 11-burn /usr/bin/time -v -o "$M/time-burn.txt" "${F[@]}" burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program "$BR" --send --yes \
  || die "the burn: $(tail -n 4 "$R/user/11-burn.txt" | tr '\n' ' ' | cut -c1-500)"
BURN_TX="$(wait_tx "$R/user/11-burn.txt")" || die "the burn was not applied"
BURN_S=$(( $(date +%s) - t0 ))
[ "$(payer_line 11-burn | grep -o -E 'the one-time account 0x[0-9a-f]{64}' | awk '{print $NF}')" = "$ONE_TIME" ] || die "the burn's fee payer: $(payer_line 11-burn | cut -c1-300)"
holds_none after-burn "after its burn"
PRIV="$(holding private 12-recover)" || die "the holding after the burn could not be read"
[ "$PRIV" = 9000000000000000 ] || die "the user's private /0 holds $PRIV after the burn, not 0.009 ETH"
u 13-burn-dry-run "${F[@]}" burn --amount 0.001 --recipient "$RECIPIENT" --bridge-program "$BR" || true
LEFT2="$(payer_line 13-burn-dry-run | grep -o -E 'from the [0-9]+ native LEZ' | grep -o -E '[0-9]+')"
ok "LEZ tx $BURN_TX applied $BURN_S s after the command; its fee paid by the same one-time account ($LEFT native LEZ before, ${LEFT2:-unread} after); the user holds 0.009 ETH, private, and still no native LEZ"
jq -n --arg d "$DEPOSIT_TX" --arg r "$RL" --arg g "$GUEST_ID" --arg o "$ONE_TIME" --argjson drop "$DROP" --arg c "$CLAIM_TX" --arg b "$BURN_TX" \
  --argjson cs "$CLAIM_S" --argjson bs "$BURN_S" --argjson fs "$FUND_S" --arg l "$LEFT" --arg l2 "${LEFT2:-}" \
  '{deposit_tx: $d, relayer: $r, guest: $g, one_time: $o, drop: $drop, claim_tx: $c, claim_s: $cs, burn_tx: $b, burn_s: $bs, relayer_fund_s: $fs,
    left_after_claim: $l, left_after_burn: $l2}' > "$M/facts.json"
