#!/usr/bin/env bash
# RFP-021 R.9 and R.10 (and P.6) on LEZ v0.4.1: the run of bench/perf/gate-sequencer.sh with its hook
# (bench/perf/gate-hook.sh) unchanged, on a zone started here: a Logos Blockchain node 0.4.0 and LEZ v0.4.1's sequencer,
# both unmodified (the bundle of checkpoint/attestor/zone-bundle.sh v0.4.1), upstream's devnet configuration without its
# founding stakes plus LEZ's local test accounts, a block every 10 s, as lez/testnet04/rehearse-021.sh starts one.
#
#   bench/perf/gate-v041.sh NAME        records in bench/perf/results/gate-NAME/
#   python3 -I bench/perf/summarize_gate.py bench/perf/results/gate-NAME
#
# The whole run is in a user and network namespace of its own, whose only interface is a loopback: several runs go side by
# side on their usual ports, and nothing of a run can reach any network.
#
# Environment: GATE_BUNDLE (the bundle), GATE_LEZ (the tree of LEZ v0.4.1, for its devnet configuration), GATE_TOOLS
# (a directory with crown-driver, ferrata-updater, ferrata_lez.bin and ferrata_bridge.bin, built for LEZ v0.4.1),
# GATE_WORK (a scratch folder; $GATE_WORK/NAME is wiped), gate-hook.sh's own GATE_* (GATE_ENTRIES, GATE_STEP,
# GATE_WINDOW, GATE_POLL, GATE_POLLS, GATE_COPIES, GATE_ADVERSARY, here 0 by default, GATE_ADV_POLL,
# GATE_DEADLINE_MIN), and GATE_SWAP_KEYS=1: the two honest daemons' payer keys exchanged, so that a lead that follows
# a key's turns shows apart from one that follows a daemon; GATE_THIRD=SECONDS: a third honest daemon, polling so often, on
# the key the adversary has otherwise; and GATE_FEE_RESERVE (150): the sequencer's fee reserve on
# Bedrock in per cent (below). The hook's three keys hold native LEZ in this genesis too. The recorded chain's
# bootstrap left its weak-subjectivity period on 24 November 2026: FAKETIME and LD_PRELOAD (libfaketime;
# FAKETIME_DONT_FAKE_MONOTONIC=1) set every process's wall clock back, and the dates in the records are then the faked
# ones.
set -euo pipefail
NAME="${1:?usage: gate-v041.sh NAME}"
case "$NAME" in *[!A-Za-z0-9._-]*|'') echo "gate-v041: bad NAME" >&2; exit 2 ;; esac
if [ -z "${GATE_IN_NS:-}" ]; then exec unshare --user --map-root-user --net env GATE_IN_NS=1 bash "$0" "$@"; fi
ip link set lo up
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
. "$REPO/checkpoint/attestor/zone-lib.sh"
BUNDLE="$(realpath -e "${GATE_BUNDLE:?}")"; LEZ_TREE="$(realpath -e "${GATE_LEZ:?}")"; TOOLS="$(realpath -e "${GATE_TOOLS:?}")"
W="$(realpath -m "${GATE_WORK:?}")/$NAME"; OUT="$W/out"; FINAL="$REPO/bench/perf/results/gate-$NAME"
BLOCK_S=10; API_PORT=18080; RPC_PORT=3040; FEE_RESERVE="${GATE_FEE_RESERVE:-150}"
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26   # the dev node's funded key (upstream's default)
CHANNEL=0101010101010101010101010101010101010101010101010101010101010101
API="http://127.0.0.1:$API_PORT"; SEQ="http://127.0.0.1:$RPC_PORT"
[ ! -e "$FINAL" ] || { echo "gate-v041: $FINAL exists" >&2; exit 2; }
for f in crown-driver ferrata-updater ferrata_lez.bin ferrata_bridge.bin; do [ -f "$TOOLS/$f" ] || { echo "gate-v041: no $TOOLS/$f" >&2; exit 2; }; done
rm -rf "$W"; mkdir -p "$OUT" "$W/bundle" "$W/bedrock" "$W/logs" "$W/vol/session-a" "$W/zone"
say() { echo "[$(date -u +%H:%M:%S)] $*" | tee -a "$W/logs/session.log"; }
NODE_PID=""; SEQ_PID=""
stop_zone() {
  local p i
  for p in "$SEQ_PID" "$NODE_PID"; do
    [ -n "$p" ] || continue
    kill -TERM "$p" 2>/dev/null || true
    for i in $(seq 60); do kill -0 "$p" 2>/dev/null || break; sleep 0.5; done
    kill -KILL "$p" 2>/dev/null || true
  done
}
trap stop_zone EXIT
die() { say "STOP: $*"; tail -n 5 "$W/logs/sequencer.log" 2>/dev/null | cut -c1-400; exit 1; }
rpc_head() { curl -sS -m 5 -H 'Content-Type: application/json' --data '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$SEQ" 2>/dev/null | sed -n 's/.*"result":\([0-9]*\).*/\1/p' || true; }
{
  echo "date: $(date -u +%FT%TZ)"; echo "nproc --all: $(nproc --all)"; grep -m1 'model name' /proc/cpuinfo; grep MemTotal /proc/meminfo
  echo "load at the start: $(cut -d' ' -f1-3 /proc/loadavg)"
  echo "zone: LEZ v0.4.1 and a Logos Blockchain node 0.4.0, a block every $BLOCK_S s; the sequencer's fee reserve on Bedrock $FEE_RESERVE %"
  echo "bundle sha256 $(sha256sum "$BUNDLE" | cut -c1-64)"
  echo "ferrata-updater sha256 $(sha256sum "$TOOLS/ferrata-updater" | cut -c1-64)"
  echo "GATE_ENTRIES=${GATE_ENTRIES:-24} GATE_STEP=${GATE_STEP:-150} GATE_WINDOW=${GATE_WINDOW:-8} GATE_POLL=${GATE_POLL:-4} GATE_ADVERSARY=${GATE_ADVERSARY:-0} GATE_POLLS=${GATE_POLLS:-${GATE_POLL:-4},${GATE_POLL:-4}} GATE_COPIES=${GATE_COPIES:-0} GATE_ADV_POLL=${GATE_ADV_POLL:-2} GATE_SWAP_KEYS=${GATE_SWAP_KEYS:-0} GATE_THIRD=${GATE_THIRD:-0}"
  if [ -n "${FAKETIME:-}" ]; then echo "FAKETIME=$FAKETIME LD_PRELOAD=$(basename "${LD_PRELOAD:-}") (libfaketime: every process's wall clock; monotonic clocks real: FAKETIME_DONT_FAKE_MONOTONIC=${FAKETIME_DONT_FAKE_MONOTONIC:-0})"; fi
} > "$OUT/machine.txt"

# ---- the zone -------------------------------------------------------------------------------------------------------
zstd -q -d -c "$BUNDLE" | tar --warning=no-timestamp -C "$W/bundle" -xf -
( cd "$W/bundle" && sha256sum -c --quiet SHA256SUMS ) || die "the bundle's SHA256SUMS"
[ "$(cut -d' ' -f1 "$W/bundle/lez-config/lez-tag.txt")" = v0.4.1 ] || die "the bundle is not LEZ v0.4.1"
BIN="$W/bundle/bin"; NODE="$W/bundle/node/logos-blockchain-node"; chmod +x "$NODE" "$BIN"/*
export RISC0_SERVER_PATH="$BIN/r0vm"; unset RISC0_DEV_MODE
cp "$W/bundle/lez-config/node-config.yaml" "$W/bundle/lez-config/deployment-settings.yaml" "$W/bedrock/"
zl_node_loopback "$W/bedrock/node-config.yaml" "$API_PORT"
( cd "$W/bedrock" && XDG_CACHE_HOME="$W/bundle/xdg-cache" POL_PROOF_DEV_MODE=true exec "$NODE" node-config.yaml --deployment deployment-settings.yaml ) > "$W/logs/bedrock.log" 2>&1 &
NODE_PID=$!
for _ in $(seq 600); do curl -fsS -m 3 -o /dev/null "$API/cryptarchia/info" 2>/dev/null && break; sleep 0.2; done
curl -fsS -m 3 "$API/cryptarchia/info" > "$W/node-info.json" || die "the node did not answer (logs/bedrock.log)"
zl_no_founding_stakes "$LEZ_TREE/lez/configs/docker-all-in-one/devnet/sequencer_config.json" "$W/devnet-no-stakes.json" || die "devnet configuration"
zl_seq_cfg "$W/devnet-no-stakes.json" "$W/bundle/lez-config/local.json" "$W/cfg.json" "$API" 0 1 v0.4.1 || die "sequencer configuration"
# The fee reserve covers a rise of Bedrock's storage price between a block's funding and its inclusion. LEZ v0.4.1's default is
# 12 %; the price may rise by an eighth at each epoch (60 s on this node), by more where a low price is rounded up; and the
# sequencer funds a block that Bedrock refused again only after 300 slots (20 min on this node), no block being final until
# then. LEZ's own integration tests reserve 150 %. gate-v041-1 to -7 ran with the default (GATE_FEE_RESERVE=12).
python3 -I -c '
import json, sys
p, s, f = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
c = json.load(open(p)); c["block_create_timeout"] = f"{s}s"; c["bedrock_config"]["priority_fee_percent"] = f
json.dump(c, open(p, "w"), indent=2)' "$W/cfg.json" "$BLOCK_S" "$FEE_RESERVE"
"$BIN/sequencer_service" setup "$W/seq" --config "$W/cfg.json" --funding-public-key "$FUND" --create-channel > "$W/logs/sequencer-setup.log" 2>&1 || die "sequencer setup"
( export RUST_LOG="info,sequencer_core=debug,risc0_zkvm=warn,kameo=warn"
  exec "$BIN/sequencer_service" start "$W/seq" --rpc-listen-address "127.0.0.1:$RPC_PORT" ) > "$W/logs/sequencer.log" 2>&1 &
SEQ_PID=$!
k=""; for _ in $(seq 180); do k="$(rpc_head)"; [ -n "$k" ] && [ "$k" -ge 2 ] && break; kill -0 "$SEQ_PID" 2>/dev/null || break; sleep 2; done
[ -n "$k" ] && [ "$k" -ge 2 ] || die "no block 2"
say "zone up: head $k; genesis salt $(zl_home_genesis_salt "$W/seq")"

# ---- the attestation program, deployed as session A of the crown run does -------------------------------------------
curl -fsS -m 10 "$API/channel/$CHANNEL" > "$W/channel.json" || die "the node serves no channel"
echo "a LEZ v0.4.1 zone of bench/perf/gate-v041.sh" > "$W/zone-genesis.txt"
now_slot=$(( ($(date +%s) - 1655733600) / 12 )); period=$(( now_slot / 8192 ))   # Sepolia's genesis; the stand-in instance's slot
if [ $(( now_slot - period * 8192 )) -ge 600 ]; then export CROWN_STAND_IN_SLOT=$(( period * 8192 + 64 )); else export CROWN_STAND_IN_SLOT=$(( (period - 1) * 8192 + 64 )); fi
"$TOOLS/crown-driver" crown-a --chain stand-in --program-bin "$TOOLS/ferrata_lez.bin" --bridge-bin "$TOOLS/ferrata_bridge.bin" --rpc "$SEQ" \
  --run-dir "$W/crown" --wait-final no --sequencer-log "$W/logs/sequencer.log" --channel "$W/channel.json" --genesis "$W/zone-genesis.txt" \
  --identity-out "$W/vol/session-a/session-a.json" > "$W/logs/session-a.log" 2>&1 || { tail -n 20 "$W/logs/session-a.log"; die "crown-driver crown-a"; }
cp "$W/vol/session-a/session-a.json" "$OUT/"
say "programs deployed; head $(rpc_head)"

# ---- the daemons ----------------------------------------------------------------------------------------------------
HOOK="$REPO/bench/perf/gate-hook.sh"
if [ "${GATE_SWAP_KEYS:-0}" = 1 ]; then   # the hook's own line, its two keys exchanged; everything else as it is
  HOOK="$W/gate-hook-swapped.sh"
  sed -E -e 's/^(names=\(honest-1 honest-2\); keys=\()([0-9a-f]{64}) ([0-9a-f]{64})\)/\1\3 \2)/' \
      -e "s#^HERE=.*#HERE=\"$REPO/bench/perf\"#" "$REPO/bench/perf/gate-hook.sh" > "$HOOK"
  [ "$(diff "$REPO/bench/perf/gate-hook.sh" "$HOOK" | grep -c '^>')" = 2 ] || die "the hook's key line is not the one this script knows"
fi
if [ "${GATE_THIRD:-0}" != 0 ]; then   # the hook's own two lines with a third name, key, window and poll; everything else as it is
  [ "${GATE_SWAP_KEYS:-0}" = 0 ] && [ "${GATE_ADVERSARY:-0}" = 0 ] || die "GATE_THIRD goes with neither the adversary nor swapped keys"
  case "$GATE_THIRD" in *[!0-9]*) die "GATE_THIRD: seconds" ;; esac
  key="$(sed -n -E 's/^  names\+=\(adversary\); keys\+=\(([0-9a-f]{64})\)$/\1/p' "$REPO/bench/perf/gate-hook.sh")"
  HOOK="$W/gate-hook-third.sh"
  sed -E -e "s/^names=\(honest-1 honest-2\); keys=\(([0-9a-f]{64}) ([0-9a-f]{64})\)/names=(honest-1 honest-2 honest-3); keys=(\1 \2 $key)/" \
      -e "s/^windows=\(\"\\\$WINDOW\" \"\\\$WINDOW\"\); polls=\(\"\\\$POLL1\" \"\\\$POLL2\"\); joins=\(\"\" \"\"\)/windows=(\"\$WINDOW\" \"\$WINDOW\" \"\$WINDOW\"); polls=(\"\$POLL1\" \"\$POLL2\" $GATE_THIRD); joins=(\"\" \"\" \"\")/" \
      -e "s#^HERE=.*#HERE=\"$REPO/bench/perf\"#" "$REPO/bench/perf/gate-hook.sh" > "$HOOK"
  [ -n "$key" ] && [ "$(diff "$REPO/bench/perf/gate-hook.sh" "$HOOK" | grep -c '^>')" = 3 ] || die "the hook's lines are not the ones this script knows"
fi
rc=0
RPC_PORT="$RPC_PORT" ZONE_LOG="$W/logs" ZONE_VOL="$W/vol" ZONE_WORK="$W/zone" ZONE_BIN="$BIN" GATE_OUT="$OUT" GATE_ADVERSARY="${GATE_ADVERSARY:-0}" \
  GATE_UPDATER_BIN="$TOOLS/ferrata-updater" bash "$HOOK" > "$W/logs/hook.log" 2>&1 || rc=$?
say "the hook ended with $rc; head $(rpc_head)"
cp "$W/logs/hook.log" "$OUT/hook.log"; cp "$W/logs/session.log" "$OUT/session-x.log"; cp "$W/logs/session-a.log" "$OUT/session-a.log"
mkdir -p "$(dirname "$FINAL")"; cp -r "$OUT" "$FINAL"
say "records in $FINAL"
exit "$rc"
