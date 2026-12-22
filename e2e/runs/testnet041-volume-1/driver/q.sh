#!/usr/bin/env bash
# volume: one wallet's queue, in tmux t041-volume-<W>. Reads state/tasks-<W>.tsv, one task a line:
#   NAME  GATE  KIND  ARGS...
#   GATE  -  |  gate:X (the file state/gate/X, written by inbound.sh)  |  done:NAME (that task is done); several
#         joined by commas must all hold
#   KIND  burn TOKEN AMOUNT RECIPIENT drop|own   a private burn; its LEZ fee from a gas drop's one-time account (drop)
#                                                or from the wallet's own private /0 (own: --no-gas-drop)
#         pburn TOKEN AMOUNT RECIPIENT           a public burn from public /0, its fee paid by public /0
#         claim LEAF                             a private claim, --no-delay, its fee from private /0 (--no-gas-drop)
#         shield AMOUNT                          public /0 -> private /0 (seqnet-fund --private-only, proven here)
# Runs the first pending task whose gate is open, in file order; waits when none is. A task is done when its marker
# state/done/NAME.json exists (written only after its transaction is in a block and applied). A task whose step log
# already holds a sent transaction is never sent again: that transaction is waited for. Anything else unexpected
# stops the queue (STOP in raw/q-<W>.log). Proving commands hold the lane's proving slot (lib.sh `slot`).
set -uo pipefail
. $W/out/volume/bin/lib.sh
WAL=$1; TASKS=$S/tasks-$WAL.tsv
read -r -a F <<< "$(wflags "$WAL")"
export ETH_FIRST=0   # both wallets read ethpandaops first; onfinality on a transient refusal (it answers bursts with 429)
PUB0_U=0x182d969583088f6b57542cb46eb3383dbb5efef9e0a5dcd7d793c63a355b6726
PUB0_R=0x475363e317ed98cd0190d29ca5f02168fbd3dc9803ca30d070e54f21196b0280
mkdir -p "$S/done" "$S/gate"
say() { echo "$(date -u +%FT%TZ) q-$WAL: $*" | tee -a "$O/raw/q-$WAL.log"; }
die() { say "STOP: $*"; python3 -I "$O/bin/progress.py" > /dev/null 2>&1; exit 1; }
gate_ok() { local g; local IFS=,; for g in $1; do
  case "$g" in -) ;; done:*) [ -f "$S/done/${g#done:}.json" ] || return 1 ;; gate:*) [ -f "$S/gate/${g#gate:}" ] || return 1 ;; *) return 1 ;; esac
done; return 0; }
addr() { awk -v n="$1" '$1 == n {print $2}' "$O/raw/burn-recipients.tsv"; }
token() { case "$1" in ETH) echo 0x0000000000000000000000000000000000000000 ;; TUSD) echo "$TUSD" ;; *) return 1 ;; esac; }
sent_of() { # the transaction a task's step log says it sent (ferrata: "sent: H"; seqnet-fund: its JSON line's "tx")
  local log="$O/raw/steps/$1.log" h
  h="$(grep -o -E '^sent: [0-9a-fA-Fx]+' "$log" 2>/dev/null | tail -n 1 | awk '{print $2}')"
  [ -n "$h" ] || h="$(grep -o -E '"tx":"[0-9a-f]{64}"' "$log" 2>/dev/null | tail -n 1 | cut -d'"' -f4)"
  echo "$h"
}
finish() { # finish NAME KIND ARGS: wait for the task's transaction; the done marker once it is applied
  local name=$1 h; h="$(sent_of "$name")"
  [ -n "$h" ] || return 1
  step "$name-wait" python3 -I "$O/bin/recheck.py" wait "$URL" "$h" 3600 || return 1
  python3 -I - "$name" "$WAL" "$h" "$O/raw/steps/$name-wait.log" "$S/done/$name.json" "${@:2}" <<'EOF' || return 1
import json, os, sys
name, wal, h, waitlog, out, kind, *args = sys.argv[1:]
j = [l for l in open(waitlog) if l.startswith("{")][-1]
d = json.loads(j)
if not d.get("success") or d.get("block") is None:
    sys.exit(f"{name}: {h} not applied: {j}")
m = {"name": name, "wallet": wal, "kind": kind, "args": args, "tx": h.removeprefix("0x"), "block": d["block"],
     "block_hash": d.get("block_hash"), "fee": d.get("fee"), "block_time_ms": d.get("block_time_ms")}
tmp = out + ".tmp"
open(tmp, "w").write(json.dumps(m) + "\n")
os.replace(tmp, out)
print(f"done {name}: block {d['block']}")
EOF
  python3 -I "$O/bin/progress.py" > /dev/null 2>&1 || say "progress.py failed"
  return 0
}
run_task() { # run_task NAME KIND ARGS...
  local name=$1 kind=$2; shift 2
  if [ -n "$(sent_of "$name")" ]; then
    say "$name: sent before ($(sent_of "$name")): waiting for it, not sending again"
    finish "$name" "$kind" "$@" || die "$name: its transaction $(sent_of "$name") is not applied (raw/steps/$name-wait.log)"
    return 0
  fi
  say "$name: $kind $*"
  case "$kind" in
    burn)
      local tok rcp extra=()
      tok="$(token "$1")" || die "$name: token $1"; rcp="$(addr "$3")"; [ -n "$rcp" ] || die "$name: no recipient $3"
      [ "$4" = own ] && extra=(--no-gas-drop)
      slot rpcgate rstep "$name" fer "${F[@]}" burn --token "$tok" --amount "$2" --recipient "$rcp" --bridge-program "$BRIDGE_BIN" \
        "${extra[@]}" --send --yes ;;
    pburn)
      local tok rcp pub; tok="$(token "$1")" || die "$name: token $1"; rcp="$(addr "$3")"; [ -n "$rcp" ] || die "$name: no recipient $3"
      pub=PUB0_$WAL; pub=${!pub}
      rpcgate rstep "$name" fer "${F[@]}" burn --from public --i-accept-public-account --account 0 --token "$tok" --amount "$2" \
        --recipient "$rcp" --payer "$pub" --send --yes ;;
    claim)
      slot rpcgate rstep "$name" fer "${F[@]}" claim --bridge-program "$BRIDGE_BIN" --no-delay --no-gas-drop --leaf "$1" --send --yes ;;
    shield)
      local d; case "$WAL" in U) d=$U ;; R) d=$R ;; esac
      FERRATA_TESTNET_SEND=yes slot rpcgate step "$name" nice -n 5 "$BIN/seqnet-fund" --private-only --sequencer "$URL" \
        --seed "$d/seed.txt" --lez-wallet "$d/lez-wallet" --lez-password-file "$d/lez.pass" --private-amount "$1" ;;
    *) die "$name: unknown kind $kind" ;;
  esac
  [ -n "$(sent_of "$name")" ] || die "$name: nothing sent (raw/steps/$name.log)"
  finish "$name" "$kind" "$@" || die "$name: its transaction $(sent_of "$name") is not applied (raw/steps/$name-wait.log)"
}

say "start (tasks $TASKS)"
while :; do
  ran=0; pending=0
  while IFS=$'\t' read -r name gate kind args; do
    [ -z "$name" ] || [ "${name:0:1}" = "#" ] && continue
    [ -f "$S/done/$name.json" ] && continue
    pending=$((pending + 1))
    gate_ok "$gate" || continue
    read -r -a A <<< "$args"
    run_task "$name" "$kind" "${A[@]}"
    ran=1; break
  done < "$TASKS"
  [ "$pending" = 0 ] && { say "all tasks done"; break; }
  [ "$ran" = 1 ] || sleep 30
done
