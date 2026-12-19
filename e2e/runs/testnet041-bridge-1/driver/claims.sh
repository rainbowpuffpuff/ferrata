#!/usr/bin/env bash
# run022 I8-I11, T1, B1, B2 (RUN-ORDER), in tmux t041-run022-claims, once inbound.sh's I4-I7 applied:
#   I8  the user's scan; I9 the ETH claim (leaf 0) and I10 the TUSD claim (leaf 1): private, --no-delay, real proofs
#       on this PC, each LEZ fee paid by a drop of our own relayer (gasdrop.sh user-flags); I11 leaf 0 again: refused;
#   T1  0.001 ETH from the user's private /0 to the recipient's public /0 (its fee from the drop's remainder);
#   B1  a private burn of 0.001 ETH to burn1; B2 the recipient's public /0 funded with 50,000,000 native LEZ by
#       payer-022 (ferrata-day1 transfer --to-pk), then its public burn of 0.001 ETH to burn2.
# Each send is followed by `recheck.py wait` (getTransaction until the transaction is in a block). Stops at the first
# failure. FROM=<step> starts at that step (i9, i10, i11, t1, b1, b2) when an earlier one is done already.
set -uo pipefail
. $W/out/run022/bin/lib.sh
cd "$O" || exit 1
unset RISC0_DEV_MODE
say() { echo "$(date -u +%FT%TZ) claims: $*" | tee -a "$O/raw/claims.log"; }
die() { say "STOP: $*"; exit 1; }
# Sepolia reads from publicnode (scripts/fetch-sepolia-gloas.py's EXECUTION list), not the relayer's ethpandaops: on
# 19 Dec 00:18Z ethpandaops refused I9's first eth_chainId ("rate-limit exceeded", rule method:eth_chainId, right
# after the dry run's), before anything was asked or sent. The relayer keeps ethpandaops: the two no longer share it.
export FERRATA_ETH_RPC="${CLAIMS_ETH_RPC:-https://ethereum-sepolia-rpc.publicnode.com}"
# An endpoint's transient refusals: a rate limit; a load-balanced endpoint whose backends' heads differ by a block (00:38Z:
# publicnode's eth_getLogs "block range extends beyond current head block: requested 12366210, head 12366209").
TRANSIENT='HTTP error 429|rate-limit|too many requests|beyond current head|header not found|unknown block|block not found'
rstep() { # rstep NAME CMD...: `step`, made again (up to 5 times, 30 s apart) only while it fails on an endpoint's
  #          transient refusal before anything was asked of a relayer or sent (no "gas drop:" or "sent:" line in that try)
  local name="$1" i n tail_; shift
  for i in 1 2 3 4 5; do
    n=$(cat "$O/raw/steps/$name.log" 2>/dev/null | wc -l)
    step "$name" "$@" && return 0
    tail_="$(tail -n +$((n + 1)) "$O/raw/steps/$name.log")"
    echo "$tail_" | grep -q -E '^(sent|gas drop): ' && return 1
    echo "$tail_" | grep -q -i -E "$TRANSIENT" || return 1
    say "$name: an endpoint's transient refusal before anything was asked or sent (attempt $i): $(echo "$tail_" | grep -i -m1 -E "$TRANSIENT" | cut -c1-160); again in 30 s"
    sleep 30
  done
  return 1
}
FROM="${FROM:-i8}"
order="i8 i9 i10 i11 t1 b1 b2"
todo() { # todo STEP: STEP comes at or after FROM in the order
  local x seen=0
  for x in $order; do [ "$x" = "$FROM" ] && seen=1; [ "$x" = "$1" ] && return $((1 - seen)); done
  return 1
}

UFS="$(GASDROP_BIN=$BIN GASDROP_HOME=$W/gasdrop bash $WT/deploy/testnet041/gasdrop.sh user-flags)" || die "gasdrop.sh user-flags"
read -r -a UF <<< "$UFS"
RPUB0=0x475363e317ed98cd0190d29ca5f02168fbd3dc9803ca30d070e54f21196b0280      # the recipient's public /0
RPUB0_B58=5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno
RPK=006cce1765b3d6562aac2c5c5c576e1fe3121b8a884d3beeb7614ceb499720cad3       # its typed initial key
BURN1=0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301; BURN2=0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75
C=(claim --bridge-program $BRIDGE_BIN --no-delay "${UF[@]}")

lezwait() { # lezwait NAME FROM-STEP: the hash after "sent: " in raw/steps/FROM-STEP.log, waited for
  local h; h="$(grep -o -E 'sent: [0-9a-fA-Fx]+' "$O/raw/steps/$2.log" | tail -n 1 | awk '{print $2}')"
  [ -n "$h" ] || { say "no 'sent:' line in raw/steps/$2.log"; return 1; }
  step "$1" python3 -I bin/recheck.py wait $URL "$h" 3600
}

if todo i8; then
  rstep i8-scan fer "${FU[@]}" scan || die "scan"
fi
for x in "i9|0|eth" "i10|1|tusd"; do
  n="${x%%|*}"; r="${x#*|}"; leaf="${r%%|*}"; tok="${r#*|}"
  todo "$n" || continue
  rstep $n-claim-$tok-dry-run fer "${FU[@]}" "${C[@]}" --leaf $leaf || die "$n: the claim's dry run"
  grep -q "^fee payer: " raw/steps/$n-claim-$tok-dry-run.log || die "$n: the dry run names no fee payer"
  sleep 10; rstep $n-claim-$tok fer "${FU[@]}" "${C[@]}" --leaf $leaf --send --yes || die "$n: the claim"
  lezwait $n-claim-$tok-wait $n-claim-$tok || die "$n: the claim was not applied"
  rstep $n-recover fer "${FU[@]}" --json recover
done
if todo i11; then
  if rstep i11-claim-again fer "${FU[@]}" claim --bridge-program $BRIDGE_BIN --no-delay --leaf 0 "${UF[@]}" --send --yes; then
    die "i11: a second claim of leaf 0 was not refused"
  fi
  grep -q -i -E 'claimed|nullifier|spent' raw/steps/i11-claim-again.log || die "i11: refused for another reason"
  say "i11: refused: $(grep -i -m1 -E 'claimed|nullifier|spent' raw/steps/i11-claim-again.log | cut -c1-200)"
fi
if todo t1; then
  T=(transfer --amount 0.001 --to $RPUB0 --bridge-program $BRIDGE_BIN)
  rstep t1-transfer-dry-run fer "${FU[@]}" "${T[@]}" || die "t1: dry run"
  grep -q "^fee payer: the one-time account" raw/steps/t1-transfer-dry-run.log || die "t1: the fee payer is not a drop's one-time account"
  sleep 10; rstep t1-transfer fer "${FU[@]}" "${T[@]}" --send --yes || die "t1: the transfer"
  lezwait t1-transfer-wait t1-transfer || die "t1: not applied"
  rstep t1-recover fer "${FU[@]}" --json recover
fi
if todo b1; then
  BR=(burn --amount 0.001 --recipient $BURN1 --bridge-program $BRIDGE_BIN)
  rstep b1-burn-dry-run fer "${FU[@]}" "${BR[@]}" || die "b1: dry run"
  grep -q "^fee payer: the one-time account" raw/steps/b1-burn-dry-run.log || die "b1: the fee payer is not a drop's one-time account"
  sleep 10; rstep b1-burn fer "${FU[@]}" "${BR[@]}" --send --yes || die "b1: the private burn"
  lezwait b1-burn-wait b1-burn || die "b1: not applied"
  rstep b1-recover fer "${FU[@]}" --json recover
fi
if todo b2; then
  if [ ! -f "$O/raw/B2-fund.json" ]; then
    FERRATA_TESTNET_SEND=yes step b2-fund-recipient bin/d1 transfer --from-key $LK/payer.key --to $RPUB0_B58 --to-pk $RPK \
      --amount 50000000 --state $S --record $O/raw/B2-fund.json || die "b2: the recipient's public /0 not funded"
  fi
  BP=(burn --from public --i-accept-public-account --account 0 --amount 0.001 --recipient $BURN2 --payer $RPUB0)
  rstep b2-burn-dry-run fer "${FR[@]}" "${BP[@]}" || die "b2: dry run"
  sleep 10; rstep b2-burn fer "${FR[@]}" "${BP[@]}" --send --yes || die "b2: the public burn"
  lezwait b2-burn-wait b2-burn || die "b2: not applied"
  rstep b2-recover fer "${FR[@]}" --json recover
fi
say "done (from $FROM)"
