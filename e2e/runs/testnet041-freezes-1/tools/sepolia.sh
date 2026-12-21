#!/usr/bin/env bash
# freezes (wave 5): the vault's freezes on Sepolia (FerrataVaultV040 0x1f4ee38C..., the bridge run's). Every refused
# action is an eth_call (never sent), pinned to a block and named by the vault's custom error; the only transactions
# are the freeze authority's setters and a watcher's pauseCheckpoints, signed with the keystores the return-leg driver
# uses, the same way (cast send --keystore FILE --password-file FILE; both by path only). FERRATA_SEPOLIA_SEND=yes to send.
#   sepolia.sh probe NAME EXPECTED FROM [cast call args...]   an eth_call (EXPECTED: accepted, or the error's name)
#   sepolia.sh send NAME ROLE SIG ARGS...                       ROLE freeze or watcher1; its eth_call first
#   sepolia.sh state NAME                                        the vault's freeze words (one JSON line)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; . "$HERE/env.sh"
S=$RUN/sepolia; mkdir -p "$S/calls" "$S/tx" "$S/receipts" "$S/state"
die() { echo "sepolia.sh: $*" | tee -a "$S/sepolia.log" >&2; exit 1; }
say() { echo "$(now) $*" | tee -a "$S/sepolia.log"; }
retry() { local i out; for i in 1 2 3 4 5 6; do out=$("$@" 2>/dev/null) && [ -n "$out" ] && { echo "$out"; return 0; }; sleep 5; done; return 1; }
errname() { python3 -I "$HERE/errname.py" "$ABI" "$1" | head -n 1; }
slug() { echo "$1" | tr -c 'A-Za-z0-9._-' '-' | sed 's/-\{2,\}/-/g; s/^-//; s/-$//' | cut -c1-80; }
probe() { # probe NAME EXPECTED FROM ARGS...: an eth_call to the vault at the newest block (pinned), never sent
  local name=$1 want=$2 from=$3 out rc got blk ts data f i val=0 verdict; shift 3
  local a=("$@")
  # The calldata, kept: a signature and its arguments, or raw calldata; --value V is the call's value in wei.
  if [ "${a[0]:-}" = --value ]; then val=${a[1]}; a=("${a[@]:2}"); fi
  if [ "${#a[@]}" -eq 1 ] && [[ "${a[0]}" == 0x* ]]; then data=${a[0]}; else data=$("$C" calldata "${a[@]}") || die "calldata of $name"; fi
  f="$S/calls/$(slug "$name")"
  for i in 1 2 3 4 5 6; do
    blk=$(retry "$C" block-number --rpc-url "$RPC") || { sleep 5; continue; }
    out=$("$C" call "$VA" "$data" --from "$from" --value "$val" --block "$blk" --rpc-url "$RPC" 2>&1); rc=$?
    if [ $rc -eq 0 ]; then got=accepted; break; fi
    if echo "$out" | grep -qi 'revert'; then got=$(errname "$out" | cut -d'(' -f1); break; fi
    got=rpc-error; sleep 8
  done
  ts=$(retry "$C" block "$blk" --field timestamp --rpc-url "$RPC")
  printf '%s\n' "$data" > "$f.calldata"
  { echo "utc=$(now) name=$name from=$from value=$val block=$blk block_time=$ts expected=$want got=$got"; echo "$out" | cut -c1-1500; } > "$f.out"
  case "|$want|" in *"|$got|"*) verdict=PASS ;; *) verdict=FAIL ;; esac
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(now)" "$name" "$from" "$val" "$blk" "$ts" "$want" "$got" "$verdict" | tee -a "$S/probes.tsv" >&2
  [ $verdict = PASS ]
}
state() { # state NAME: the freeze words at the newest block (pinned)
  local name=$1 blk ts v out="{\"name\":\"$1\""; blk=$(retry "$C" block-number --rpc-url "$RPC"); ts=$(retry "$C" block "$blk" --field timestamp --rpc-url "$RPC")
  out+=",\"block\":$blk,\"block_time\":$ts"
  for v in depositsFrozenUntil releasesFrozenUntil checkpointsFrozenUntil retireOpensAt keylessFrom; do
    out+=",\"$v\":$(retry "$C" call "$VA" "$v()(uint256)" --block "$blk" --rpc-url "$RPC" | awk '{print $1}')"; sleep 0.3
  done
  for t in ETH:$ETH TUSD:$TUSD; do
    out+=",\"tokenDepositsFrozenUntil_${t%%:*}\":$(retry "$C" call "$VA" "tokenDepositsFrozenUntil(address)(uint256)" "${t#*:}" --block "$blk" --rpc-url "$RPC" | awk '{print $1}')"; sleep 0.3
    out+=",\"tokenReleasesFrozenUntil_${t%%:*}\":$(retry "$C" call "$VA" "tokenReleasesFrozenUntil(address)(uint256)" "${t#*:}" --block "$blk" --rpc-url "$RPC" | awk '{print $1}')"; sleep 0.3
  done
  out+="}"; echo "$out" | tee -a "$S/state.jsonl"
}
send() { # send NAME ROLE SIG ARGS...: one transaction to the vault from ROLE's keystore; the hash kept before the receipt
  local name=$1 role=$2 from hash nonce out i st gas blk ts bh fee f; shift 2
  case "$role" in freeze) from=$FA ;; watcher1) from=$W1 ;; *) die "ROLE: freeze or watcher1" ;; esac
  f="$S/tx/$(slug "$name")"
  if [ -s "$f.hash" ]; then
    hash=$(cat "$f.hash"); say "$name: sent before as $hash; its receipt"
  else
    probe "$name (eth_call first)" accepted "$from" "$@" || die "$name: its eth_call is refused; nothing sent"
    [ "${FERRATA_SEPOLIA_SEND:-}" = yes ] || die "$name: FERRATA_SEPOLIA_SEND=yes is not set; nothing sent"
    [ "$(retry "$C" chain-id --rpc-url "$RPC")" = 11155111 ] || die "$name: $RPC is not Sepolia"
    nonce=$(retry "$C" nonce "$from" --rpc-url "$RPC") || die "$name: the nonce of $from"
    for i in 1 2 3; do   # the same nonce each time: at most one of these can ever be included
      out=$("$C" send "$VA" "$@" --nonce "$nonce" --async --keystore "$K/$role" --password-file "$K/$role.pass" --rpc-url "$RPC" 2>&1)
      echo "$(now) $name attempt $i: $(echo "$out" | tail -n 1 | cut -c1-300)" >> "$S/sepolia.log"
      hash=$(echo "$out" | grep -o '0x[0-9a-fA-F]\{64\}' | tail -n 1)
      [ -n "$hash" ] && break
      echo "$out" | grep -qi 'nonce too low\|already known\|replacement' && die "$name: a transaction with nonce $nonce of $from exists already; find it before a restart"
      sleep 15
    done
    [ -n "$hash" ] || die "$name: no transaction hash from cast send (nonce $nonce of $from)"
    echo "$hash" > "$f.hash"; say "$name: sent $hash ($role $from, nonce $nonce)"
  fi
  for i in $(seq 1 90); do
    "$C" receipt "$hash" --json --rpc-url "$RPC" > "$f.receipt.json" 2>/dev/null && [ -s "$f.receipt.json" ] && break
    rm -f "$f.receipt.json"; sleep 6
  done
  [ -s "$f.receipt.json" ] || die "$name: no receipt for $hash after 9 min"
  read -r st gas blk bh fee < <(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); g=int(d["gasUsed"],16); p=int(d.get("effectiveGasPrice","0x0"),16); print(d["status"], g, int(d["blockNumber"],16), d["blockHash"], "%.12f" % (g*p/1e18))' "$f.receipt.json")
  ts=$(retry "$C" block "$blk" --field timestamp --rpc-url "$RPC")
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(now)" "$name" "$role" "$from" "$hash" "$blk" "$ts" "$gas" "$fee" "$st" >> "$S/transactions.tsv"
  [ "$st" = 0x1 ] || die "$name: $hash reverted in block $blk"
  say "$name: $hash in block $blk (time $ts), status 1, $gas gas, $fee ETH"
}
cmd=${1:?probe|send|state}; shift
case "$cmd" in probe) probe "$@" ;; send) send "$@" ;; state) state "$@" ;; *) die "unknown $cmd" ;; esac
