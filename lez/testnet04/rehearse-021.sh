#!/usr/bin/env bash
# run-021.sh rehearsed end to end, in follow-head mode, on a LEZ v0.4.1 zone started here: a Logos Blockchain node 0.4.0
# and one sequencer (LEZ v0.4.1, unmodified: the bundle of checkpoint/attestor/zone-bundle.sh v0.4.1, as
# e2e/runs/zone-v041-vote-1 ran it), upstream's devnet configuration without its founding stakes plus LEZ's local test
# accounts, a block every REHEARSAL_BLOCK_S seconds (default 60, the public testnet's pace).
#
#   lez/testnet04/rehearse-021.sh BUNDLE OUT
#
#   1. the zone on loopback ports of its own (node API 18680, swarm 3680/udp, sequencer RPC 19680, gossip 19681/udp,
#      metrics 19682; the daemon's /health 19683), the URL given to the kit http://localhost4:19680: a name of this
#      machine's loopback that the tools do not read as local, so every remote rule applies (FERRATA_SEQUENCER_REMOTE,
#      FERRATA_TESTNET_SEND, follow-head mode required) and nothing is exposed beyond this machine;
#   2. day1.sh plan (fresh keys in REHEARSAL_KEYS) in a state of its own, whose follower then seeds the run's
#      (RUN021_SEED_LEDGER, as the public run's is seeded from the replayed testnet);
#   3. the stand-in for the owner's deposits: LEZ's published local test account pays the payer and the daemon key
#      (`ferrata-day1 fund`);
#   4. run-021.sh start with a compressed schedule (REHEARSAL_SESSIONS sessions, one every REHEARSAL_EVERY_MIN min, each
#      at most REHEARSAL_SESSION_MIN min; the final recheck-final REHEARSAL_FINAL_WAIT_MIN min after the last), its loop in
#      tmux session REHEARSAL_TMUX and its recheck-loop (every REHEARSAL_RECHECK_LOOP_MIN min) in REHEARSAL_RECHECK_TMUX,
#      the public run's fee cap (REHEARSAL_MAX_FEE_CAP) and thresholds; once slot REHEARSAL_RESUME_SLOT (1) is done,
#      run-021.sh stop and start again (the run resumes: nothing repeated, the next slot on schedule); the sequencer
#      stopped and started again during slot REHEARSAL_RESTART_SLOT's (2) session; with REHEARSAL_REWIND_SLOT (a slot, or
#      `first`: day one's first session), a head rewind during that session: REHEARSAL_REWIND_AFTER_S (20) s in, the
#      node and the sequencer stopped and their state saved, the zone run on for REHEARSAL_REWIND_BLOCKS (2) blocks,
#      then stopped and put back to the saved state, from which it goes on with other blocks, the transactions of the
#      blocks replaced sent again (as LEZ's sequencer replaces blocks whose inscriptions are not mined, and returns
#      their transactions to its mempool: the public testnet's block 22203 on 18 December 2026);
#   5. once both loops are done: run-021.sh recheck-final (the zone's Bedrock finality comes within minutes), status;
#      everything stopped. The run's record goes to RUN021_RECORD; the zone's logs and events to OUT.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; REPO="$(cd "$HERE/../.." && pwd)"
BUNDLE="$(realpath "${1:?bundle (zone-bundle.sh v0.4.1)}")"; OUT="$(realpath -m "${2:?out dir}")"
. "$REPO/checkpoint/attestor/zone-lib.sh"
WORK="${REHEARSAL_WORK:?REHEARSAL_WORK: a scratch folder (unpacked bundle, the zone, the states)}"
KEYS="${REHEARSAL_KEYS:?REHEARSAL_KEYS: where plan makes the fresh keys of the rehearsal}"
LEZ_TREE="${REHEARSAL_LEZ:?REHEARSAL_LEZ: the tree of LEZ v0.4.1 (its devnet configuration)}"
: "${FERRATA_DAY1_BIN:?}" "${FERRATA_DAY1_PROGRAMS:?}" "${RUN021_R0VM:?}"
BLOCK_S="${REHEARSAL_BLOCK_S:-60}"
API_PORT=18680; SWARM_PORT=3680; SEQ_PORT=19680; GOSSIP_PORT=19681; METRICS_PORT=19682; DAEMON_PORT=19683
TMUX_NAME="${REHEARSAL_TMUX:-t041-run021-rh-updater}"
RECHECK_TMUX="${REHEARSAL_RECHECK_TMUX:-t041-run021-rh-recheck}"
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26   # the dev node's funded key (compose default)
CHANNEL=0101010101010101010101010101010101010101010101010101010101010101
API="http://127.0.0.1:$API_PORT"; SEQ="http://127.0.0.1:$SEQ_PORT"; URL="http://localhost4:$SEQ_PORT"
mkdir -p "$OUT" "$WORK"
EVR="$OUT/rehearsal-events.tsv"; [ -f "$EVR" ] || printf 'utc\tevent\tdetail\n' > "$EVR"
ev() { printf '%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "${2:-}" | tee -a "$EVR"; }
die() { ev STOP "$*"; exit 1; }
rpc_head() { curl -sS -m 5 -H 'Content-Type: application/json' --data '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$SEQ" 2>/dev/null | sed -n 's/.*"result":\([0-9]*\).*/\1/p'; }
PIDS=()
cleanup() {
  local rc=$?
  ev cleanup "exit $rc"
  # the watchers first (step 4's subshell): stopped here, they can neither stop and start the run nor start the sequencer
  # again once the zone is down
  if [ -n "${WATCH:-}" ]; then pkill -TERM -P "$WATCH" 2>/dev/null || true; kill -TERM "$WATCH" 2>/dev/null || true; fi
  if [ -n "${REWIND_WATCH:-}" ]; then pkill -TERM -P "$REWIND_WATCH" 2>/dev/null || true; kill -TERM "$REWIND_WATCH" 2>/dev/null || true; fi
  if tmux has-session -t "=$TMUX_NAME" 2>/dev/null || tmux has-session -t "=$RECHECK_TMUX" 2>/dev/null; then
    FERRATA_DAY1_STATE="$WORK/state" FERRATA_DAY1_KEYS="$KEYS" bash "$WORK/state/kit/lez/testnet04/run-021.sh" stop "$URL" >> "$OUT/stop.log" 2>&1 || true
    tmux kill-session -t "=$TMUX_NAME" 2>/dev/null || true
    tmux kill-session -t "=$RECHECK_TMUX" 2>/dev/null || true
  fi
  # the node, and the sequencer as last started (a restart runs in watch_restart's subshell: its pid is in seq.pid)
  [ -f "$WORK/seq.pid" ] && PIDS+=("$(cat "$WORK/seq.pid")")
  [ -f "$WORK/node.pid" ] && PIDS+=("$(cat "$WORK/node.pid")")
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && kill -TERM "$p" 2>/dev/null || true; done; sleep 5
  for p in "${PIDS[@]:-}"; do [ -n "$p" ] && kill -KILL "$p" 2>/dev/null || true; done
  mkdir -p "$OUT/logs"
  for f in "$WORK"/logs/*.log; do [ -f "$f" ] && sed -e 's/\x1b\[[0-9;]*m//g' "$f" | tail -n 400 | cut -c1-2000 > "$OUT/logs/$(basename "$f")"; done
  trap - EXIT; exit "$rc"
}
trap cleanup EXIT

# ---- 1. the zone ----------------------------------------------------------------------------------------------------
rm -rf "$WORK/bundle" "$WORK/bedrock" "$WORK/seq-0" "$WORK/seq-0.saved" "$WORK/logs" "$WORK/seq.pid" "$WORK/node.pid"; mkdir -p "$WORK/bundle" "$WORK/logs"
zstd -q -d -c "$BUNDLE" | tar -C "$WORK/bundle" -xf -
( cd "$WORK/bundle" && sha256sum -c --quiet SHA256SUMS ) || die "the bundle's SHA256SUMS"
[ "$(cut -d' ' -f1 "$WORK/bundle/lez-config/lez-tag.txt")" = v0.4.1 ] || die "the bundle is not LEZ v0.4.1"
BIN="$WORK/bundle/bin"; NODE="$WORK/bundle/node/logos-blockchain-node"; chmod +x "$NODE" "$BIN"/*
ev bundle "$(sha256sum "$BUNDLE" | cut -c1-16)…; $(cat "$WORK/bundle/lez-config/lez-tag.txt"); node $(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["release_tag"])' "$WORK/bundle/node/metadata.json")"
mkdir -p "$WORK/bedrock"
cp "$WORK/bundle/lez-config/node-config.yaml" "$WORK/bundle/lez-config/deployment-settings.yaml" "$WORK/bedrock/"
sed -i "s#listen_address: 0.0.0.0:18080#listen_address: 127.0.0.1:$API_PORT#; s#^    swarm:\$#    swarm:\n      host: 127.0.0.1\n      port: $SWARM_PORT#" "$WORK/bedrock/node-config.yaml"
grep -q "port: $SWARM_PORT" "$WORK/bedrock/node-config.yaml" && grep -q "127.0.0.1:$API_PORT" "$WORK/bedrock/node-config.yaml" || die "the node's configuration"
start_node() { # the node, its pid in node.pid (a rewind starts it again in the watchers' subshell)
  ( cd "$WORK/bedrock" && XDG_CACHE_HOME="$WORK/bundle/xdg-cache" POL_PROOF_DEV_MODE=true exec "$NODE" node-config.yaml --deployment deployment-settings.yaml ) \
    >> "$WORK/logs/bedrock.log" 2>&1 &
  echo "$!" > "$WORK/node.pid"
}
start_node
for _ in $(seq 1 600); do curl -fsS -m 3 -o /dev/null "$API/cryptarchia/info" 2>/dev/null && break; sleep 0.2; done
curl -fsS -m 3 -o /dev/null "$API/cryptarchia/info" || die "the node did not answer (logs/bedrock.log)"
ev node "up: $(curl -fsS -m 3 "$API/cryptarchia/info" | cut -c1-200)"
zl_no_founding_stakes "$LEZ_TREE/lez/configs/docker-all-in-one/devnet/sequencer_config.json" "$WORK/devnet-no-stakes.json" || die "devnet configuration"
zl_seq_cfg "$WORK/devnet-no-stakes.json" "$WORK/bundle/lez-config/local.json" "$WORK/cfg-0.json" "$API" 0 1 v0.4.1 || die "sequencer configuration"
python3 -I - "$WORK/cfg-0.json" "$GOSSIP_PORT" "$METRICS_PORT" "$BLOCK_S" <<'EOF' || die "sequencer configuration (ports)"
import json, sys
p, gossip, metrics, block_s = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
c = json.load(open(p))
c["gossip"] = {"listen_addr": f"/ip4/127.0.0.1/udp/{gossip}/quic-v1", "bootstrap_peers": []}
c["metrics_listen_address"] = f"127.0.0.1:{metrics}"
c["block_create_timeout"] = f"{block_s}s"
# A sequencer keeps its turn only while it posts within posting_timeout seconds (LEZ v0.4.1
# lez/sequencer/core/src/config.rs check_channel_params; the devnet's 25 s suits its 10 s blocks): blocks of block_s
# seconds need a longer one, as the public testnet's 60 s blocks do. One sequencer: every turn is its own.
cp = c["genesis"]["channel_params"]
cp["posting_timeout"] = max(cp["posting_timeout"], 2 * block_s + 30)
cp["posting_timeframe"] = max(cp["posting_timeframe"], 10 * block_s)
json.dump(c, open(p, "w"), indent=2)
EOF
export RISC0_SERVER_PATH="$BIN/r0vm"
"$BIN/sequencer_service" setup "$WORK/seq-0" --config "$WORK/cfg-0.json" --funding-public-key "$FUND" --create-channel > "$WORK/logs/setup-0.log" 2>&1 \
  || die "sequencer setup (logs/setup-0.log)"
salt="$(zl_home_genesis_salt "$WORK/seq-0")"; zl_genesis_salt_ok "$salt" || die "no genesis salt in seq-0's configuration"
ev sequencer-setup "genesis salt $salt; a block every $BLOCK_S s; channel params $(python3 -I -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["genesis"]["channel_params"]))' "$WORK/cfg-0.json")"
start_seq() {
  ( export RUST_LOG="info,sequencer_core=debug,risc0_zkvm=warn,kameo=warn"
    exec env -u RISC0_DEV_MODE "$BIN/sequencer_service" start "$WORK/seq-0" --rpc-listen-address "127.0.0.1:$SEQ_PORT" ) \
    >> "$WORK/logs/seq-0.log" 2>&1 &
  SEQ_PID=$!; echo "$SEQ_PID" > "$WORK/seq.pid"
}
start_seq
for _ in $(seq 1 150); do n="$(curl -fsS -m 5 "$API/channel/$CHANNEL" 2>/dev/null | zl_channel_summary | cut -d' ' -f1)"; [ "$n" = 1 ] && break; sleep 2; done
[ "$n" = 1 ] || die "the channel does not accredit the sequencer's key"
for _ in $(seq 1 120); do k="$(rpc_head)"; [ -n "$k" ] && [ "$k" -ge 2 ] 2>/dev/null && break; sleep 5; done
[ -n "${k:-}" ] && [ "$k" -ge 2 ] || die "no block 2 (logs/seq-0.log)"
ev zone "channel created; head $k; zone id $(zl_zone_id "$SEQ"); the kit is given $URL"

# ---- 2. plan (fresh keys), 3. the stand-in for the deposits ---------------------------------------------------------
export FERRATA_LEZ_TAG=v0.4.1 FERRATA_DAY1_FOLLOW_HEAD=yes FERRATA_DAY1_KEYS="$KEYS" FERRATA_DAY1_DAEMON_PORT="$DAEMON_PORT"
export PATH="$(dirname "$RUN021_R0VM"):$PATH"
mkdir -p "$(dirname "$KEYS")"; chmod 700 "$(dirname "$KEYS")"
ev plan; FERRATA_DAY1_STATE="$WORK/plan-state" bash "$HERE/day1.sh" plan "$URL" > "$OUT/plan.log" 2>&1; rc=$?; ev plan-exit "$rc"
[ "$rc" = 0 ] || die "plan (plan.log)"
ev fund "stand-in for the deposits: LEZ's published local test account pays the payer and the daemon key ${REHEARSAL_FUND:-20000000000} each"
FERRATA_DAY1_REHEARSAL=yes FERRATA_TESTNET_SEND=yes FERRATA_SEQUENCER_REMOTE="$URL" \
  "$FERRATA_DAY1_BIN/ferrata-day1" fund --keys "$KEYS" --state "$WORK/fund-state" --amount "${REHEARSAL_FUND:-20000000000}" \
  --rpc "$URL" --follow-head yes > "$OUT/fund.log" 2>&1; rc=$?; ev fund-exit "$rc"
[ "$rc" = 0 ] || die "fund (fund.log)"

# ---- 4. run-021 ------------------------------------------------------------------------------------------------------
watch_resume() { # run-021.sh stop once slot REHEARSAL_RESUME_SLOT is done, then start again: the run resumes
  local slot="${REHEARSAL_RESUME_SLOT:-1}" loop="$WORK/state/run021-loop.tsv" rc
  [ "$slot" = 0 ] && return 0
  for _ in $(seq 1 1440); do
    [ -f "$WORK/state/run021-final-done" ] && return 0
    [ "$(tail -n +2 "$loop" 2>/dev/null | wc -l)" -ge "$slot" ] && break; sleep 5
  done
  [ "$(tail -n +2 "$loop" 2>/dev/null | wc -l)" -ge "$slot" ] || return 0
  ev run021-stop "after slot $slot"
  bash "$HERE/run-021.sh" stop "$URL" > "$OUT/run021-stop.log" 2>&1; ev run021-stop-exit "$?"
  ev run021-start-again "the same command as the first start"
  FERRATA_TESTNET_SEND=yes bash "$HERE/run-021.sh" start "$URL" > "$OUT/run021-start-again.log" 2>&1; rc=$?
  ev run021-start-again-exit "$rc"
}
watch_restart() { # the sequencer stopped (SIGTERM) and started again 60 s into slot REHEARSAL_RESTART_SLOT's session
  local slot="${REHEARSAL_RESTART_SLOT:-2}" ev021="$WORK/state/run021-events.tsv"
  [ "$slot" = 0 ] && return 0
  for _ in $(seq 1 1440); do    # a slot missed never starts: the loop's end ends the wait
    [ -f "$WORK/state/run021-final-done" ] && return 0
    grep -q "session-start	slot-$slot " "$ev021" 2>/dev/null && break; sleep 5
  done
  grep -q "session-start	slot-$slot " "$ev021" 2>/dev/null || return 0
  sleep 60
  SEQ_PID="$(cat "$WORK/seq.pid")"   # as last started (a rewind may have started it again)
  ev sequencer-stop "pid $SEQ_PID, head $(rpc_head) (slot $slot's session in hand)"
  kill -TERM "$SEQ_PID"; for _ in $(seq 1 80); do kill -0 "$SEQ_PID" 2>/dev/null || break; sleep 0.5; done
  kill -0 "$SEQ_PID" 2>/dev/null && kill -KILL "$SEQ_PID"
  sleep "${REHEARSAL_DOWN_S:-45}"
  echo "== restarted by rehearse-021.sh at $(date -u +%FT%TZ)" >> "$WORK/logs/seq-0.log"
  start_seq
  for _ in $(seq 1 120); do [ -n "$(rpc_head)" ] && break; sleep 1; done
  ev sequencer-start "pid $SEQ_PID, head $(rpc_head)"
}
stop_pid() { kill -TERM "$1" 2>/dev/null || return 0; for _ in $(seq 1 80); do kill -0 "$1" 2>/dev/null || return 0; sleep 0.5; done; kill -KILL "$1" 2>/dev/null || true; }
zone_down() { stop_pid "$(cat "$WORK/seq.pid")"; stop_pid "$(cat "$WORK/node.pid")"; }
zone_up() {
  start_node
  for _ in $(seq 1 600); do curl -fsS -m 3 -o /dev/null "$API/cryptarchia/info" 2>/dev/null && break; sleep 0.2; done
  start_seq
  for _ in $(seq 1 120); do [ -n "$(rpc_head)" ] && break; sleep 1; done
}
rpc() { curl -sS -m 30 -H 'Content-Type: application/json' --data "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":$2}" "$SEQ"; }
watch_rewind() { # a head rewind during slot REHEARSAL_REWIND_SLOT's session (`first`: day one's first session; 0: none)
  # as LEZ's sequencer makes one when its blocks' inscriptions are not mined in time: the blocks above the last one kept
  # replaced by others, their user transactions returned to its mempool and so included in the new blocks
  # (lez/sequencer/core/src/lib.rs resubmit_orphaned). Here: the transactions the sequencer's log shows in the blocks to
  # be replaced are read from it (getTransaction) before it is put back, and sent again once it is. The zone is stopped
  # just after a block, so that only a transaction sent in that second is lost (the public sequencer keeps its mempool).
  local slot="${REHEARSAL_REWIND_SLOT:-0}" ev021="$WORK/state/run021-events.tsv" log="$WORK/logs/seq-0.log" h0 h mark
  local n="${REHEARSAL_REWIND_BLOCKS:-2}" from hashes tx k=0
  [ "$slot" = 0 ] && return 0
  mark="session-start	slot-$slot "; [ "$slot" = first ] && mark="session-start	first-1 "
  for _ in $(seq 1 1440); do
    [ -f "$WORK/state/run021-final-done" ] && return 0
    grep -q "$mark" "$ev021" 2>/dev/null && break; sleep 5
  done
  grep -q "$mark" "$ev021" 2>/dev/null || return 0
  sleep "${REHEARSAL_REWIND_AFTER_S:-20}"
  ev rewind-save "head $(rpc_head): the zone stopped, its node's and sequencer's state saved ($slot's session in hand)"
  zone_down
  rm -rf "$WORK/seq-0.saved" "$WORK/bedrock/state.saved"
  cp -a --reflink=auto "$WORK/seq-0" "$WORK/seq-0.saved" && cp -a --reflink=auto "$WORK/bedrock/state" "$WORK/bedrock/state.saved" || { ev rewind-failed "the zone's state not saved"; zone_up; return 0; }
  echo "== the blocks from here on are to be replaced (rehearse-021.sh, $(date -u +%FT%TZ))" >> "$log"
  from=$(( $(wc -l < "$log") + 1 ))
  zone_up; h0="$(rpc_head)"
  ev rewind-run "head $h0: the zone runs on for $n blocks"
  for _ in $(seq 1 240); do h="$(rpc_head)"; [ -n "$h" ] && [ "$h" -ge $(( h0 + n )) ] && break; sleep 2; done
  h="$(rpc_head)"; for _ in $(seq 1 120); do [ "$(rpc_head)" != "$h" ] && break; sleep 0.5; done
  hashes="$(tail -n +"$from" "$log" | sed -n 's/.*including it in block tx_hash=\([0-9a-f]\{64\}\).*/\1/p' | sort -u)"
  : > "$WORK/rewind-txs.txt"
  for tx in $hashes; do
    rpc getTransaction "[\"$tx\"]" | python3 -I -c 'import json, sys; r = json.load(sys.stdin).get("result"); print(r[0] if r else "")' >> "$WORK/rewind-txs.txt"
  done
  ev rewind-back "head $(rpc_head): the zone stopped and put back to its saved state (head $h0); transactions in the blocks replaced: $(echo $hashes | wc -w)${hashes:+ ($(echo $hashes))}"
  zone_down
  rm -rf "$WORK/seq-0" "$WORK/bedrock/state"
  mv "$WORK/seq-0.saved" "$WORK/seq-0"; mv "$WORK/bedrock/state.saved" "$WORK/bedrock/state"
  echo "== put back to its state at head $h0 by rehearse-021.sh at $(date -u +%FT%TZ)" >> "$log"
  zone_up
  while read -r tx; do
    [ -n "$tx" ] || continue; k=$((k + 1))
    ev rewind-resend "$(rpc sendTransaction "[\"$tx\"]" | cut -c1-200)"
  done < "$WORK/rewind-txs.txt"
  ev rewind-done "head $(rpc_head): the zone goes on from block $h0 with other blocks; $k transactions sent again"
}
# the follower plan left: discover's (STATE/ledger) when the keys existed before it, else the one its signing synced
SEED="$WORK/plan-state/ledger"; [ -f "$SEED/follower.borsh" ] || SEED="$WORK/plan-state/plan/ledger"
export FERRATA_DAY1_STATE="$WORK/state" RUN021_SEED_LEDGER="$SEED" RUN021_TMUX="$TMUX_NAME" RUN021_RECHECK_TMUX="$RECHECK_TMUX" \
  RUN021_SESSIONS="${REHEARSAL_SESSIONS:-3}" RUN021_EVERY_MIN="${REHEARSAL_EVERY_MIN:-12}" RUN021_SESSION_MIN="${REHEARSAL_SESSION_MIN:-10}" \
  RUN021_RECHECK_EVERY="${REHEARSAL_RECHECK_EVERY:-0}" RUN021_RECHECK_LOOP_MIN="${REHEARSAL_RECHECK_LOOP_MIN:-6}" \
  RUN021_FINAL_WAIT_MIN="${REHEARSAL_FINAL_WAIT_MIN:-5}" RUN021_KIND=rehearsal \
  RUN021_MAX_FEE_CAP="${REHEARSAL_MAX_FEE_CAP:-100000000}" RUN021_MIN_PAYER="${REHEARSAL_MIN_PAYER:-200000000}" \
  RUN021_MIN_DAEMON="${REHEARSAL_MIN_DAEMON:-1000000000}" \
  RUN021_FIRST_SESSION_MIN="${REHEARSAL_FIRST_SESSION_MIN:-40}" \
  RUN021_TITLE="${RUN021_TITLE:-run-021 rehearsed on a local LEZ v0.4.1 zone (a Logos Blockchain node, one sequencer), its schedule compressed}"
: "${RUN021_RECORD:?RUN021_RECORD: where the record of the rehearsal goes}"
ev run021-start "RUN021_SESSIONS=$RUN021_SESSIONS every $RUN021_EVERY_MIN min, at most $RUN021_SESSION_MIN min each"
REWIND_WATCH=""
if [ "${REHEARSAL_REWIND_SLOT:-0}" = first ]; then watch_rewind & REWIND_WATCH=$!; fi
FERRATA_TESTNET_SEND=yes bash "$HERE/run-021.sh" start "$URL" > "$OUT/run021-start.log" 2>&1; rc=$?; ev run021-start-exit "$rc"
[ -n "$REWIND_WATCH" ] && wait "$REWIND_WATCH"
[ "$rc" = 0 ] || die "run-021.sh start (run021-start.log)"
( watch_resume; watch_restart; [ "${REHEARSAL_REWIND_SLOT:-0}" = first ] || watch_rewind ) &
WATCH=$!
limit=$(( $(date +%s) + (RUN021_SESSIONS * RUN021_EVERY_MIN + RUN021_FINAL_WAIT_MIN + 60) * 60 ))
while [ ! -f "$WORK/state/run021-final-done" ] && [ "$(date +%s)" -lt "$limit" ]; do sleep 20; done
wait "$WATCH" 2>/dev/null || true
[ -f "$WORK/state/run021-final-done" ] || die "the sessions did not finish in time (state/run021-events.tsv)"
ev loop-done "$(tail -n 1 "$WORK/state/run021-events.tsv" | cut -f 2-)"
for _ in $(seq 1 60); do
  tmux has-session -t "=$TMUX_NAME" 2>/dev/null || tmux has-session -t "=$RECHECK_TMUX" 2>/dev/null || break; sleep 5
done
for t in "$TMUX_NAME" "$RECHECK_TMUX"; do tmux has-session -t "=$t" 2>/dev/null && ev still-running "tmux session $t"; done

# ---- 5. finality read once more, status ------------------------------------------------------------------------------
bash "$WORK/state/kit/lez/testnet04/run-021.sh" recheck-final "$URL" > "$OUT/recheck-final.log" 2>&1; rc=$?; ev recheck-final-exit "$rc"
bash "$WORK/state/kit/lez/testnet04/run-021.sh" status "$URL" > "$OUT/status.log" 2>&1; ev status "$(grep -c . "$OUT/status.log") lines"
cp "$WORK/state/run021-events.tsv" "$WORK/state/sessions.tsv" "$OUT/" 2>/dev/null || true
ev done "record $RUN021_RECORD"
