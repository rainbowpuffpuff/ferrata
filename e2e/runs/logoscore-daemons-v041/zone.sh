#!/usr/bin/env bash
# A local LEZ v0.4.1 zone with its own Logos Blockchain node (as lez/crown/session.sh starts one: LEZ's local.json,
# dev-mode leader proofs, `sequencer_service setup --create-channel`), for run.sh. Nothing public.
#   BUNDLE=DIR zone.sh start ZONE   the node and the producing sequencer (seq0) out of a LEZ v0.4.1 bundle
#                                   (checkpoint/attestor/zone-bundle.sh v0.4.1); returns when seq0 has made block 2
#   zone.sh stop ZONE               SIGTERM to both (60 s), then SIGKILL
# Ports: node API 19640, sequencer RPC 19641, swarm 19645 (UDP), blend 19646 (UDP), seq0 gossip 19647 (UDP), seq0 metrics 19648.
set -uo pipefail
MODE="${1:?start|stop}"; Z="$(realpath -m "${2:?DIR}")"
NODE_API=19640; SEQ_RPC=19641; SWARM=19645; BLEND=19646; GOSSIP0=19647; METRICS0=19648
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26   # the dev node's funded key (LEZ's compose default)
INTERVAL="${ZONE_BLOCK_S:-5}"
log() { echo "[zone $(date -u +%H:%M:%S)] $*" | tee -a "$Z/zone.log"; }
rpc() { curl -fsS -m 10 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "http://127.0.0.1:$SEQ_RPC"; }
stop_pidfile() {
  local f="$1" pid i
  [ -f "$f" ] || return 0; pid="$(cat "$f")"
  kill -TERM "$pid" 2>/dev/null || { rm -f "$f"; return 0; }
  for i in $(seq 1 60); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  kill -0 "$pid" 2>/dev/null && { log "$(basename "$f" .pid) did not stop in 60 s: SIGKILL"; kill -KILL "$pid" 2>/dev/null; }
  rm -f "$f"
}
case "$MODE" in
  stop) stop_pidfile "$Z/seq0.pid"; stop_pidfile "$Z/node.pid"; log "stopped"; exit 0 ;;
  start) ;;
  *) echo "zone.sh start|stop DIR"; exit 2 ;;
esac
for p in $NODE_API $SEQ_RPC $SWARM $BLEND $GOSSIP0 $METRICS0; do ss -ltnu | grep -q ":$p " && { echo "port $p is taken"; exit 1; }; done
mkdir -p "$Z/bedrock" "$Z/logs"
[ -d "$Z/bundle" ] || cp -a --reflink=auto "${BUNDLE:?BUNDLE: a LEZ v0.4.1 bundle}" "$Z/bundle"
B="$Z/bundle"; BIN="$B/bin"; NODE="$B/node/logos-blockchain-node"
( cd "$B" && sha256sum -c --quiet SHA256SUMS ) || { echo "the bundle's SHA256SUMS do not hold"; exit 1; }
export XDG_CACHE_HOME="$B/xdg-cache" RISC0_SERVER_PATH="$BIN/r0vm"
if [ ! -f "$Z/bedrock/node-config.yaml" ]; then
  cp "$B/lez-config/node-config.yaml" "$B/lez-config/deployment-settings.yaml" "$Z/bedrock/"
  python3 -I - "$Z/bedrock/node-config.yaml" "$NODE_API" "$SWARM" "$BLEND" <<'PY'
import sys
p, api, swarm, blend = sys.argv[1:]
s = open(p).read()
for old, new in [
    ("    listen_address: 0.0.0.0:18080\n", f"    listen_address: 127.0.0.1:{api}\n"),
    ("    swarm:\n", f"    swarm:\n      host: 127.0.0.1\n      port: {swarm}\n"),
    ("  core:\n    zk:\n", f"  core:\n    backend:\n      listening_address: /ip4/127.0.0.1/udp/{blend}/quic-v1\n    zk:\n"),
]:
    assert s.count(old) == 1, old
    s = s.replace(old, new)
open(p, "w").write(s)
PY
  ( cd "$Z/bedrock" && "$NODE" node-config.yaml --deployment deployment-settings.yaml --show-config ) > "$Z/node-effective-config.yaml" 2>&1
  grep -q "port: $SWARM" "$Z/node-effective-config.yaml" && grep -q "udp/$BLEND/quic" "$Z/node-effective-config.yaml" \
    && grep -q "listen_address: 127.0.0.1:$NODE_API" "$Z/node-effective-config.yaml" || { echo "the node's config does not take the ports"; exit 1; }
fi
( cd "$Z/bedrock" && POL_PROOF_DEV_MODE=true exec nice -n 15 "$NODE" node-config.yaml --deployment deployment-settings.yaml ) > "$Z/logs/bedrock.log" 2>&1 &
echo $! > "$Z/node.pid"
for _ in $(seq 1 600); do curl -fsS -m 3 -o "$Z/bedrock-info.json" "http://127.0.0.1:$NODE_API/cryptarchia/info" 2>/dev/null && break; sleep 0.2; done
[ -s "$Z/bedrock-info.json" ] || { log "the node did not answer"; tail -n 20 "$Z/logs/bedrock.log"; exit 1; }
log "node up: $(cat "$Z/bedrock-info.json")"
if [ ! -d "$Z/seq0" ]; then
  python3 -I - "$B/lez-config/local.json" "$Z/seq0.json" "$NODE_API" "$GOSSIP0" "$METRICS0" "${INTERVAL}s" <<'PY'
import json, sys
src, dst, api, gossip, metrics, block_time = sys.argv[1:7]
c = json.load(open(src))
c["bedrock_config"]["node_url"] = f"http://127.0.0.1:{api}"
# As deploy/testnet/install.sh: the node raises its storage price at an epoch's start (every 240 s here), and an
# inscription funded with LEZ's default 12 % reserve above the old price is never mined; the channel then stalls
# (LEZ issue 1109; seen here on 22 December 2026: from the first epoch transition no inscription was included).
c["bedrock_config"]["priority_fee_percent"] = 900
c["gossip"] = {"listen_addr": f"/ip4/127.0.0.1/udp/{gossip}/quic-v1", "bootstrap_peers": []}
c["metrics_listen_address"] = f"127.0.0.1:{metrics}"
c["block_create_timeout"] = block_time
json.dump(c, open(dst, "w"), indent=2)
PY
  "$BIN/sequencer_service" setup "$Z/seq0" --config "$Z/seq0.json" --funding-public-key "$FUND" --create-channel > "$Z/logs/seq0-setup.log" 2>&1 \
    || { log "seq0 setup failed"; tail -n 20 "$Z/logs/seq0-setup.log"; exit 1; }
  log "seq0 set up: $(grep -o 'channel signing public key *[0-9a-f]*' "$Z/logs/seq0-setup.log" | head -n 1)"
fi
( export RUST_LOG="info,sequencer_core=debug,risc0_zkvm=warn,kameo=warn"
  exec env -u RISC0_DEV_MODE RAYON_NUM_THREADS="${ZONE_PROVER_THREADS:-4}" nice -n 15 "$BIN/sequencer_service" start "$Z/seq0" --rpc-listen-address "127.0.0.1:$SEQ_RPC" ) \
  >> "$Z/logs/seq0.log" 2>&1 &
echo $! > "$Z/seq0.pid"
h=""
for _ in $(seq 1 180); do h="$(rpc getLastBlockId 2>/dev/null | sed -n 's/.*"result":\([0-9]*\).*/\1/p')"; [ -n "$h" ] && [ "$h" -ge 2 ] && break; sleep 2; done
[ -n "$h" ] && [ "$h" -ge 2 ] || { log "seq0 made no block 2"; tail -n 30 "$Z/logs/seq0.log"; exit 1; }
CHAN_URL="http://127.0.0.1:$NODE_API/channel/0101010101010101010101010101010101010101010101010101010101010101"
log "seq0 at block $h; channel: $(curl -fsS -m 5 "$CHAN_URL" | cut -c1-400)"
# seq0 then posts the channel's configuration once (its posting timeframe). A block inscription posted beside it can be
# orphaned and the head rewinds (22 December 2026: blocks 4 and 5 orphaned, a program deploy's transaction dropped as a
# nonce mismatch). Wait for the configuration (config_tip_hash set), then for two more blocks.
cfg=""
for _ in $(seq 1 120); do
  cfg="$(curl -fsS -m 5 "$CHAN_URL" 2>/dev/null | sed -n 's/.*"config_tip_hash":"\([0-9a-f]*\)".*/\1/p')"
  [ -n "$cfg" ] && [ -n "${cfg//0/}" ] && break; sleep 2
done
[ -n "$cfg" ] && [ -n "${cfg//0/}" ] || { log "the channel's configuration was not posted"; tail -n 30 "$Z/logs/seq0.log"; exit 1; }
h0="$(rpc getLastBlockId | sed -n 's/.*"result":\([0-9]*\).*/\1/p')"
for _ in $(seq 1 60); do h="$(rpc getLastBlockId 2>/dev/null | sed -n 's/.*"result":\([0-9]*\).*/\1/p')"; [ -n "$h" ] && [ "$h" -ge $(( h0 + 2 )) ] && break; sleep 2; done
log "the channel's configuration posted ($cfg), seq0 at block $h; $(grep -c 'Head rewound' "$Z/logs/seq0.log") head rewinds so far"
