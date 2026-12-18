#!/usr/bin/env bash
# RFP-021's run on LEZ's public testnet (LEZ v0.4.1), in follow-head mode: day one's stages one at a time, then the
# updater daemon in two-hourly sessions for seven days, all of it recorded in e2e/runs/testnet041-1/ (EXPERIMENTAL,
# UNAUDITED; README.md here). Started once the payer and the daemon key are funded (their deposit codes: `day1.sh plan`)
# and the coordinator has set FERRATA_TESTNET_SEND=yes:
#
#   FERRATA_TESTNET_SEND=yes FERRATA_DAY1_KEYS=DIR FERRATA_DAY1_STATE=DIR FERRATA_DAY1_BIN=DIR FERRATA_DAY1_PROGRAMS=DIR \
#     RUN021_R0VM=FILE RUN021_SEED_LEDGER=DIR lez/testnet04/run-021.sh start https://testnet.lez.logos.co
#
#   start URL          refuses without FERRATA_TESTNET_SEND=yes. Freezes the kit into STATE/kit the first time (these
#                      scripts, ferrata-day1, ferrata-updater, r0vm, the attestation program: a week's run is not changed
#                      by a later checkout or build) and goes on from there: discover; the accounts' balances (refuses
#                      if either is below RUN021_MIN_PAYER / RUN021_MIN_DAEMON: nothing sent); (a) the attestation
#                      program, immutable; (b) Init from a fresh finalized Sepolia checkpoint whose root is the same, and
#                      finalized, at three beacon providers (lez-v03/scripts/fetch.py); the daemon's first session (its
#                      Adopt parts and first finality update; RUN021_FIRST_SESSION_MIN); (d) the attestation of the
#                      Sepolia vault's slots 0 and 1 (another session first if Sepolia's execution APIs no longer serve
#                      the record's proof); verify; the record. Then `sessions` in tmux (RUN021_TMUX), detached.
#                      Resumable: run again, it repeats nothing done (day1.sh keeps every signed stage beside the keys).
#   sessions URL       (what the tmux session runs) RUN021_SESSIONS sessions of the daemon, one every RUN021_EVERY_MIN
#                      min, each at most RUN021_SESSION_MIN min (day1.sh daemon-session); the balances read before each;
#                      recheck-final every RUN021_RECHECK_EVERY sessions; the record after each. A slot missed by more
#                      than one interval (the machine down) is skipped and logged. At the end: verify, then
#                      RUN021_FINAL_WAIT_MIN min later (the testnet's finality lags about 7.8 h) recheck-final and the
#                      record. Restarted (`start` again) it goes on with the next slot.
#   recheck-final URL  read-only: every recorded transaction's block Finalized, and the same block? (day1.sh
#                      recheck-final: written into each result and STATE/finality.tsv), then the record
#   record URL         the record again: RUN021_RECORD (default e2e/runs/testnet041-1 of the tree start ran from)
#   status URL         the events, the sessions, the balances, the tmux session and the daemon
#   stop URL           the sessions stopped: the daemon of a session in hand first (SIGTERM; its round finished), then
#                      the loop; `start` again resumes
#
# Follow-head mode (FERRATA_DAY1_FOLLOW_HEAD=yes, the default of this script only: the owner's decision for this run,
# the testnet's Bedrock finality lagging about 7.8 h): a transaction counts as settled once it is in a block at the
# sequencer's head, and recheck-final reads its block again later (day1.sh, "Follow-head mode").
#
# Environment: FERRATA_DAY1_KEYS (required: the keys `day1.sh plan` made, whose accounts are funded) and
# FERRATA_DAY1_STATE (required: the run's data, outside the repository); at the first start FERRATA_DAY1_BIN (ferrata-day1
# and ferrata-updater built for LEZ v0.4.1), FERRATA_DAY1_PROGRAMS (ferrata_lez.bin), RUN021_R0VM (RISC Zero's r0vm
# 3.1.0; default: the one on PATH), RUN021_SEED_LEDGER (optional: a follower of this network saved by an earlier read,
# its follower.borsh, blocks.borsh, channel-id.txt; without one the first read replays the network from genesis);
# RUN021_RECORD, RUN021_TMUX (t041-run021), RUN021_MIN_PAYER (900000000: `day1.sh plan` asked 802,280,288 at base fees 8
# and 8), RUN021_MIN_DAEMON (2000000000: two days of sessions; LEZ asks a payer only for each transaction's fee reserve,
# the daemon's about 38,400,000), RUN021_DAEMON_TOPUP (paid by the payer to the daemon key at start if it holds less),
# RUN021_FIRST_SESSION_MIN (240), RUN021_ATTEST_TRIES (3), RUN021_SESSIONS (84), RUN021_EVERY_MIN (120),
# RUN021_SESSION_MIN (80), RUN021_RECHECK_EVERY (12), RUN021_FINAL_WAIT_MIN (540), RUN021_TITLE (the record's title).
# Every one of these is kept in STATE/kit/run021.env at the first start; a later start, and the sessions, use those.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SELF="$HERE/$(basename "${BASH_SOURCE[0]}")"
REPO="$(cd "$HERE/../.." && pwd)"
cmd="${1:-}"; URL="${2:-}"
die() { echo "run-021: $*" >&2; exit 1; }
say() { echo "== $(date -u +%FT%TZ) run-021 $*"; }
usage() { sed -n '2,/^set -euo/p' "$SELF" | sed '$d' | sed 's/^# \{0,1\}//'; exit 2; }
case "$cmd" in start|sessions|recheck-final|record|status|stop) [ -n "$URL" ] || usage ;; *) usage ;; esac
: "${FERRATA_DAY1_STATE:?FERRATA_DAY1_STATE: the state of the run, outside the repository}"
: "${FERRATA_DAY1_KEYS:?FERRATA_DAY1_KEYS: the keys of the deployment (day1.sh plan made them; their accounts funded)}"
STATE="$(realpath -m "$FERRATA_DAY1_STATE")"; KEYS="$(realpath -m "$FERRATA_DAY1_KEYS")"
KIT="$STATE/kit"
case "$STATE/" in "$REPO/"*) [ "$REPO" = "$KIT" ] || die "FERRATA_DAY1_STATE is inside the repository: keep run data beside it" ;; esac
case "$KEYS/" in "$REPO/"*) die "FERRATA_DAY1_KEYS is inside the repository" ;; esac
mkdir -p "$STATE"
export TMPDIR="$STATE/tmp"; mkdir -p "$TMPDIR"
EV="$STATE/run021-events.tsv"
ev() { [ -f "$EV" ] || printf 'utc\tevent\tdetail\n' > "$EV"; printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "${2:-}" >> "$EV"; say "$1 ${2:-}"; }
py() { python3 -I -c "$@"; }

# ---- the kit ------------------------------------------------------------------------------------------------------
KIT_FILES=(lez/testnet04/day1.sh lez/testnet04/run-021.sh lez/testnet04/record021.py lez/testnet04/reference-rc3.json
           lez/testnet04/reference-v0.4.1.json lez-v03/scripts/fetch.py scripts/fetch-mainnet-e2e.py
           scripts/fetch-sepolia-gloas.py scripts/pubnet.py scripts/scrub_records.py)
freeze_kit() { # once: what the run executes, copied into STATE/kit with its sha256 and its source; run021.env
  [ -f "$KIT/kit.sha256" ] && return 0
  local bin="${FERRATA_DAY1_BIN:?FERRATA_DAY1_BIN: ferrata-day1 and ferrata-updater built for LEZ v0.4.1}"
  local programs="${FERRATA_DAY1_PROGRAMS:?FERRATA_DAY1_PROGRAMS: the folder of ferrata_lez.bin}"
  local r0vm="${RUN021_R0VM:-$(command -v r0vm || true)}" f P="$KIT.part"
  [ -x "$bin/ferrata-day1" ] && [ -x "$bin/ferrata-updater" ] || die "no ferrata-day1 / ferrata-updater in $bin"
  [ -f "$programs/ferrata_lez.bin" ] || die "no ferrata_lez.bin in $programs"
  [ -n "$r0vm" ] && [ -x "$r0vm" ] || die "no r0vm (RUN021_R0VM): the tools execute the network's public programs with RISC Zero's r0vm 3.1.0"
  rm -rf "$P"; mkdir -p "$P"
  for f in "${KIT_FILES[@]}"; do install -D -m "$([ -x "$REPO/$f" ] && echo 755 || echo 644)" "$REPO/$f" "$P/$f"; done
  install -D -m 755 "$bin/ferrata-day1" "$P/bin/ferrata-day1"
  install -D -m 755 "$bin/ferrata-updater" "$P/bin/ferrata-updater"
  install -D -m 755 "$r0vm" "$P/bin/r0vm"
  install -D -m 644 "$programs/ferrata_lez.bin" "$P/programs/ferrata_lez.bin"
  { echo "commit $(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "uncommitted paths: $(git -C "$REPO" status --porcelain 2>/dev/null | wc -l)"
    echo "frozen $(date -u +%FT%TZ)"
    echo "r0vm $("$P/bin/r0vm" --version 2>/dev/null | head -n 1)"; } > "$P/SOURCE"
  { for v in URL; do printf '%s=%q\n' "$v" "$URL"; done
    printf 'ORIGIN=%q\n' "$REPO"
    printf 'RECORD=%q\n' "$(realpath -m "${RUN021_RECORD:-$REPO/e2e/runs/testnet041-1}")"
    printf 'FOLLOW_HEAD=%q\n' "${FERRATA_DAY1_FOLLOW_HEAD:-yes}"
    printf 'DAEMON_PORT=%q\n' "${FERRATA_DAY1_DAEMON_PORT:-9464}"
    printf 'TMUX_NAME=%q\n' "${RUN021_TMUX:-t041-run021}"
    printf 'MIN_PAYER=%q\n' "${RUN021_MIN_PAYER:-900000000}"
    printf 'MIN_DAEMON=%q\n' "${RUN021_MIN_DAEMON:-2000000000}"
    printf 'DAEMON_TOPUP=%q\n' "${RUN021_DAEMON_TOPUP:-}"
    printf 'FIRST_SESSION_MIN=%q\n' "${RUN021_FIRST_SESSION_MIN:-240}"
    printf 'ATTEST_TRIES=%q\n' "${RUN021_ATTEST_TRIES:-3}"
    printf 'SESSIONS=%q\n' "${RUN021_SESSIONS:-84}"
    printf 'EVERY_MIN=%q\n' "${RUN021_EVERY_MIN:-120}"
    printf 'SESSION_MIN=%q\n' "${RUN021_SESSION_MIN:-80}"
    printf 'RECHECK_EVERY=%q\n' "${RUN021_RECHECK_EVERY:-12}"
    printf 'FINAL_WAIT_MIN=%q\n' "${RUN021_FINAL_WAIT_MIN:-540}"
    printf 'TITLE=%q\n' "${RUN021_TITLE:-}"
    printf 'STOP_SECONDS=%q\n' "${FERRATA_DAY1_STOP_SECONDS:-1800}"; } > "$P/run021.env"
  ( cd "$P" && find . -type f ! -name kit.sha256 -print0 | sort -z | xargs -0 sha256sum ) > "$P/kit.sha256"
  mv "$P" "$KIT"
  ev kit "frozen at STATE/kit: $(head -n 2 "$KIT/SOURCE" | tr '\n' ' ')"
}
if [ "$cmd" = start ] && [ "$REPO" != "$KIT" ]; then
  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || die "refusing to send to $URL: set FERRATA_TESTNET_SEND=yes (the coordinator's decision, once both accounts are funded)"
  [ -f "$KEYS/payer.key" ] && [ -f "$KEYS/daemon.key" ] || die "no payer.key and daemon.key at $KEYS (day1.sh plan makes them; these must be the funded ones)"
  freeze_kit
  exec "$KIT/lez/testnet04/run-021.sh" "$@"
fi
[ -f "$KIT/run021.env" ] || die "no kit at $KIT: run-021.sh start first"
( cd "$KIT" && sha256sum -c --quiet kit.sha256 ) || die "the kit at $KIT is not as frozen (kit.sha256)"
# shellcheck disable=SC1091
. "$KIT/run021.env"
FROZEN_URL="$URL"; URL="${2:-}"
[ "$URL" = "$FROZEN_URL" ] || die "this run is for $FROZEN_URL (STATE/kit/run021.env), not $URL"
export FERRATA_LEZ_TAG=v0.4.1 FERRATA_DAY1_FOLLOW_HEAD="$FOLLOW_HEAD" FERRATA_DAY1_STATE="$STATE" FERRATA_DAY1_KEYS="$KEYS" \
  FERRATA_DAY1_BIN="$KIT/bin" FERRATA_DAY1_PROGRAMS="$KIT/programs" FERRATA_DAY1_DAEMON_PORT="$DAEMON_PORT" \
  FERRATA_DAY1_STOP_SECONDS="$STOP_SECONDS" RISC0_SERVER_PATH="$KIT/bin/r0vm" PATH="$KIT/bin:$PATH"
export FERRATA_SEQUENCER_REMOTE="$URL"
TOOL="$KIT/bin/ferrata-day1"
# day1.sh with the run's locks closed (a daemon it starts must not hold them)
day1() { "$KIT/lez/testnet04/day1.sh" "$@" 8>&- 9>&-; }
# A tool that opens STATE's follower or wallet holds this lock (the loop's and a hand-run recheck-final never overlap)
with_tool_lock() { ( flock -w 7200 9 || { echo "run-021: STATE's tool lock not free in 2 h" >&2; exit 75; }; "$@" 9>&- ) 9> "$STATE/run021.toollock"; }
hold_run_lock() { # start and sessions: one at a time on a STATE
  exec 8> "$STATE/run021.lock"
  flock -w "${1:-0}" 8 || die "another run-021 start or sessions holds $STATE (tmux session $TMUX_NAME: run-021.sh status $URL)"
}

# ---- the parts ----------------------------------------------------------------------------------------------------
seed_ledger() { # RUN021_SEED_LEDGER: a follower of this network saved earlier, so that the first read does not replay it
  [ -e "$STATE/ledger/follower.borsh" ] && return 0
  local seed="${RUN021_SEED_LEDGER:-}"
  if [ -z "$seed" ]; then say "no RUN021_SEED_LEDGER: the first read replays the network from genesis"; return 0; fi
  [ -f "$seed/follower.borsh" ] && [ -f "$seed/blocks.borsh" ] || die "RUN021_SEED_LEDGER=$seed holds no follower (follower.borsh, blocks.borsh)"
  rm -rf "$STATE/ledger.part"; mkdir -p "$STATE/ledger.part"
  cp --reflink=auto "$seed/follower.borsh" "$seed/blocks.borsh" "$STATE/ledger.part/"
  if [ -f "$seed/channel-id.txt" ]; then cp "$seed/channel-id.txt" "$STATE/ledger.part/"; fi
  mv "$STATE/ledger.part" "$STATE/ledger"
  ev seed-ledger "follower $(sha256sum "$STATE/ledger/follower.borsh" | cut -c1-16)…, blocks $(sha256sum "$STATE/ledger/blocks.borsh" | cut -c1-16)… (wallet not copied)"
}
balances() { # one read of both accounts, kept in STATE/balances.jsonl; prints it
  local b
  b="$(with_tool_lock "$TOOL" balances --keys "$KEYS" --state "$STATE" --rpc "$URL")" || return 1
  echo "$b" >> "$STATE/balances.jsonl"
  echo "$b"
}
field() { py 'import json,sys; d=json.loads(sys.argv[1]); print(d[sys.argv[2]][sys.argv[3]])' "$1" "$2" "$3"; }
ge() { py 'import sys; sys.exit(0 if int(sys.argv[1]) >= int(sys.argv[2]) else 1)' "$1" "$2"; }
check_balances() {
  local b payer daemon
  b="$(balances)" || die "the balances could not be read: nothing sent"
  payer="$(field "$b" payer balance)"; daemon="$(field "$b" daemon balance)"
  ev balances "payer $payer, daemon key $daemon"
  ge "$payer" "$MIN_PAYER" || die "the payer $(field "$b" payer account) holds $payer, less than RUN021_MIN_PAYER=$MIN_PAYER: fund it first (its deposit code: day1.sh plan): nothing sent"
  if ! ge "$daemon" "$MIN_DAEMON"; then
    [ -n "$DAEMON_TOPUP" ] || die "the daemon key $(field "$b" daemon account) holds $daemon, less than RUN021_MIN_DAEMON=$MIN_DAEMON: fund it (its deposit code: day1.sh plan), or set RUN021_DAEMON_TOPUP: nothing sent"
    ev fund-daemon "the payer pays the daemon key $DAEMON_TOPUP"
    with_tool_lock day1 fund-daemon "$URL" "$DAEMON_TOPUP" || die "fund-daemon failed"
    b="$(balances)" || die "the balances could not be read"
    daemon="$(field "$b" daemon balance)"; payer="$(field "$b" payer balance)"
    ev balances "payer $payer, daemon key $daemon"
    ge "$daemon" "$MIN_DAEMON" || die "the daemon key holds $daemon after the top-up, less than RUN021_MIN_DAEMON=$MIN_DAEMON"
    ge "$payer" "$MIN_PAYER" || die "the payer holds $payer after the top-up, less than RUN021_MIN_PAYER=$MIN_PAYER"
  fi
}
session() { # session LABEL MINUTES: one daemon session (day1.sh daemon-session); exit status 0 if it applied an update
  local rc=0 last
  ev session-start "$1 (at most $2 min)"
  day1 daemon-session "$URL" "$2" || rc=$?
  last="$(tail -n 1 "$STATE/sessions.tsv" 2>/dev/null | cut -f 4,6,9-11 | tr '\t' ' ')"
  ev session-end "$1: exit $rc; result, finalized slot, transactions, applied, debit: $last"
  return "$rc"
}
sessions_applied() { [ -f "$STATE/sessions.tsv" ] && cut -f 4 "$STATE/sessions.tsv" | grep -qx applied; }
record() {
  local rc=0
  "$TOOL" accounts --keys "$KEYS" > "$STATE/accounts.json"
  ( cd "$KIT" && sha256sum programs/* ) > "$STATE/programs.sha256"
  RECORD021_REPO="$ORIGIN" RECORD021_TOOL="$TOOL" RECORD021_SCRUB="$KIT/scripts/scrub_records.py" RECORD021_MODE="$FOLLOW_HEAD" \
    RECORD021_TITLE="$TITLE" RECORD021_KIT="$KIT" \
    python3 -I "$KIT/lez/testnet04/record021.py" "$STATE" "$KEYS" "$RECORD" "$URL" "$STATE/accounts.json" "$KIT/kit.sha256" \
    "$STATE/programs.sha256" || rc=$?
  if [ "$rc" = 0 ]; then ev record "$RECORD (scrubbed, checked: scrub.txt)"; else ev record-refused "exit $rc: the record was not replaced (record021.py)"; fi
  return "$rc"
}
recheck() { # recheck-final, then the record; exit 0 all Finalized, 2 some not yet, 1 one moved or missing
  local rc=0
  with_tool_lock day1 recheck-final "$URL" || rc=$?
  ev recheck-final "exit $rc ($(tail -n +2 "$STATE/finality.tsv" 2>/dev/null | cut -f 6 | sort | uniq -c | tr -s ' ' | tr '\n' ';'))"
  record || true
  return "$rc"
}
start_loop() {
  if tmux has-session -t "=$TMUX_NAME" 2>/dev/null; then ev sessions "tmux session $TMUX_NAME runs already"; return 0; fi
  local q
  q="$(printf '%q ' env FERRATA_TESTNET_SEND=yes FERRATA_DAY1_STATE="$STATE" FERRATA_DAY1_KEYS="$KEYS" \
        PATH="$PATH" HOME="$HOME" "$KIT/lez/testnet04/run-021.sh" sessions "$URL")"
  tmux new-session -d -s "$TMUX_NAME" "$q >> $(printf '%q' "$STATE/run021.log") 2>&1"
  ev sessions "started in tmux session $TMUX_NAME: $SESSIONS sessions, one every $EVERY_MIN min, each at most $SESSION_MIN min"
}

# ---- the commands -------------------------------------------------------------------------------------------------
start() {
  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || die "refusing to send to $URL: set FERRATA_TESTNET_SEND=yes"
  exec > >(tee -a "$STATE/run021.log") 2>&1      # before the lock: tee must not hold it
  hold_run_lock 0
  rm -f "$STATE/run021.stop"
  ev start "$URL$([ "$FOLLOW_HEAD" = yes ] && echo ' (follow-head mode)'); kit $(head -n 1 "$KIT/SOURCE")"
  seed_ledger
  with_tool_lock day1 discover "$URL" || die "discover failed: nothing sent"
  ev discover "head $(py 'import json,sys; print(json.load(open(sys.argv[1]))["getLastBlockId"].get("result"))' "$STATE/discover.json"), zone $(py 'import json,sys; print(json.load(open(sys.argv[1])).get("zone_id"))' "$STATE/discover.json")"
  check_balances
  with_tool_lock day1 stage "$URL" a || die "stage (a) failed (day1.sh retried it); run-021.sh start again resumes"
  ev stage-a "the attestation program deployed (KEYS/tx/deploy-program)"
  with_tool_lock day1 stage "$URL" b || die "stage (b) failed; run-021.sh start again resumes"
  ev stage-b "Init applied: instance $(py 'import json,sys; print(json.load(open(sys.argv[1]))["instance_id"])' "$KEYS/instance.json")"
  if [ ! -f "$KEYS/tx/attest/00.result.json" ]; then
    local try ok=no
    for try in $(seq 1 "$ATTEST_TRIES"); do
      if [ "$try" -gt 1 ] || ! sessions_applied; then session "first-$try" "$FIRST_SESSION_MIN" || true; fi
      if with_tool_lock day1 stage "$URL" d; then ok=yes; break; fi
      ev stage-d-failed "try $try of $ATTEST_TRIES (no update applied yet, or the record's proof no longer served): another session"
    done
    [ "$ok" = yes ] || die "stage (d) failed $ATTEST_TRIES times; run-021.sh start again resumes"
  fi
  ev stage-d "the attestation applied (KEYS/tx/attest)"
  local rc=0
  with_tool_lock day1 verify "$URL" || rc=$?
  ev verify "exit $rc (STATE/verify.json)"
  record || true
  exec 8>&-
  start_loop
  say "day one done; the sessions run in tmux session $TMUX_NAME (run-021.sh status $URL; stop: run-021.sh stop $URL)"
}
sessions() {
  [ "${FERRATA_TESTNET_SEND:-}" = yes ] || die "refusing to send to $URL: set FERRATA_TESTNET_SEND=yes"
  hold_run_lock 300
  local loop="$STATE/run021-loop.tsv" t0 k now s rc b
  [ -f "$loop" ] || printf 'slot\tplanned_utc\tstarted_utc\tresult\n' > "$loop"
  [ -f "$STATE/run021-loop-t0" ] || date +%s > "$STATE/run021-loop-t0"
  t0="$(cat "$STATE/run021-loop-t0")"
  k=$(( $(tail -n +2 "$loop" | wc -l) + 1 ))
  ev loop "slot $k of $SESSIONS (slots every $EVERY_MIN min from $(date -u -d "@$t0" +%FT%TZ))"
  while [ "$k" -le "$SESSIONS" ]; do
    [ ! -f "$STATE/run021.stop" ] || { ev loop-stopped "before slot $k (run-021.sh stop)"; return 0; }
    s=$(( t0 + k * EVERY_MIN * 60 )); now=$(date +%s)
    if [ "$now" -lt "$s" ]; then sleep "$(( s - now < 30 ? s - now : 30 ))"; continue; fi
    if [ "$now" -gt $(( s + EVERY_MIN * 60 )) ]; then
      printf '%s\t%s\t-\tmissed\n' "$k" "$(date -u -d "@$s" +%FT%TZ)" >> "$loop"; ev slot-missed "slot $k planned $(date -u -d "@$s" +%FT%TZ)"
      k=$(( k + 1 )); continue
    fi
    b="$(balances 2>/dev/null)" && ev balances "payer $(field "$b" payer balance), daemon key $(field "$b" daemon balance)" || ev balances "not read"
    rc=0; session "slot-$k" "$SESSION_MIN" || rc=$?
    printf '%s\t%s\t%s\t%s\n' "$k" "$(date -u -d "@$s" +%FT%TZ)" "$(date -u -d "@$now" +%FT%TZ)" \
      "$([ "$rc" = 0 ] && echo applied || echo "exit $rc")" >> "$loop"
    if [ $(( k % RECHECK_EVERY )) = 0 ]; then recheck || true; else record || true; fi
    k=$(( k + 1 ))
  done
  if [ ! -f "$STATE/run021-final-done" ]; then
    [ -f "$STATE/run021-final-t0" ] || { with_tool_lock day1 verify "$URL" && ev verify "exit 0" || ev verify "exit $?"; date +%s > "$STATE/run021-final-t0"; }
    s=$(( $(cat "$STATE/run021-final-t0") + FINAL_WAIT_MIN * 60 ))
    ev final-wait "recheck-final at $(date -u -d "@$s" +%FT%TZ) ($FINAL_WAIT_MIN min after the last session)"
    while [ "$(date +%s)" -lt "$s" ]; do [ ! -f "$STATE/run021.stop" ] || { ev loop-stopped "in the final wait"; return 0; }; sleep 30; done
    rc=0; recheck || rc=$?
    touch "$STATE/run021-final-done"
    ev done "the run's sessions and its final recheck-final (exit $rc) are done"
  fi
}
status() {
  echo "-- run021: $URL, state $STATE, record $RECORD"
  if tmux has-session -t "=$TMUX_NAME" 2>/dev/null; then echo "tmux session $TMUX_NAME: running"; else echo "tmux session $TMUX_NAME: not running"; fi
  echo "-- the last events (STATE/run021-events.tsv)"; tail -n 12 "$EV" 2>/dev/null || true
  echo "-- the sessions (STATE/sessions.tsv): $(( $(wc -l < "$STATE/sessions.tsv" 2>/dev/null || echo 1) - 1 ))"; tail -n 5 "$STATE/sessions.tsv" 2>/dev/null || true
  echo "-- balances"; balances || echo "(not read)"
  echo "-- the daemon"; day1 daemon-status "$URL" || true
}
stop() {
  touch "$STATE/run021.stop"
  ev stop "requested: the daemon of a session in hand is stopped first"
  day1 daemon-stop "$URL" || true
  local i
  for i in $(seq 1 120); do tmux has-session -t "=$TMUX_NAME" 2>/dev/null || break; sleep 5; done
  if tmux has-session -t "=$TMUX_NAME" 2>/dev/null; then echo "the tmux session $TMUX_NAME still runs after 10 min: look at it (tmux attach -t $TMUX_NAME)"; else echo "stopped; run-021.sh start $URL resumes"; fi
}

case "$cmd" in
  start) start ;;
  sessions) sessions ;;
  recheck-final) recheck ;;
  record) record ;;
  status) status ;;
  stop) stop ;;
esac
