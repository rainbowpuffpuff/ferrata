#!/usr/bin/env bash
# A local Ethereum network with a real consensus layer, for the bridge's round trip on a LEZ v0.4.0 zone whose light
# client follows that layer's sync committee (e2e/runs/zone-bridge-v040-realcl): one execution client (reth), one
# beacon node and one validator client (Lodestar) with 64 interop validators; the mainnet preset with 3-second slots,
# every fork through Fulu at genesis and Gloas from epoch 5 (config.yaml). Nothing public: no discovery, no peers,
# every port on loopback; the release binaries are pinned by URL and sha256 (PINS).
#
#   e2e/realcl/devnet.sh fetch BIN           the pinned release binaries into BIN (each archive's sha256 checked first)
#   e2e/realcl/devnet.sh genesis DIR         DIR (new): config.yaml; el-genesis.json (the system contracts of
#                                            el-predeploys.json, REALCL_DEPLOYER funded with 1,000 ETH, chain id
#                                            11155111, Amsterdam at Gloas's first slot); prysmctl's genesis.ssz (64
#                                            interop validators, Fulu) and its execution genesis; jwt.hex; reth's datadir
#   e2e/realcl/devnet.sh start DIR           reth, Lodestar's beacon node and validator client in the background (DIR/pids)
#   e2e/realcl/devnet.sh wait-final DIR E    until the beacon node's finalized epoch is at least E (REALCL_WAIT_S, 1800)
#   e2e/realcl/devnet.sh base DIR OUT        the light client's starting point (OUT, new), from the beacon node's API:
#                                            chain.json (the instance's configuration), the finalized checkpoint's
#                                            bootstrap.ssz and beacon_header_<slot>.json, update_<p>.ssz of its period
#   e2e/realcl/devnet.sh stop DIR            stops what start started; skipped while DIR/keep exists, unless
#                                            REALCL_FORCE_STOP=1
#
# A lone beacon node counts itself synced only within --sync.slotImportTolerance slots of the clock (one epoch by
# default) and refuses its validators' duties otherwise; with no peer to sync from, the devnet's node takes any
# distance. Even so, a devnet stopped under Gloas does not resume: the restarted Lodestar v1.51.0 cannot build on its
# anchor (PROTO_ARRAY_ERROR_UNKNOWN_PARENT_BLOCK, the anchor's payload not revalidated; tried on the probe, 28 Nov),
# so a run keeps its devnet up from start to stop.
# Environment: REALCL_BIN (the binaries, default DIR/../bin), REALCL_DEPLOYER (genesis), REALCL_GENESIS_DELAY (s, 45),
# REALCL_EL_RPC (8545), REALCL_CL_REST (9596). Ports for the clients' own peer-to-peer listeners are fixed and local.
set -euo pipefail
export no_proxy="127.0.0.1,localhost" NO_PROXY="127.0.0.1,localhost"   # the devnet's endpoints: never through a proxy
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CMD="${1:?fetch|genesis|start|wait-final|base|stop}"; DIR_ARG="${2:?directory}"
EL_RPC_PORT="${REALCL_EL_RPC:-8545}"; CL_REST_PORT="${REALCL_CL_REST:-9596}"
EL="http://127.0.0.1:$EL_RPC_PORT"; CL="http://127.0.0.1:$CL_REST_PORT"
say() { echo "[$(date -u +%H:%M:%S)] realcl: $*"; }
die() { say "STOP: $*"; exit 1; }
pin() { awk -v n="$1" -v f="$2" '$1 == n { print $f }' "$HERE/PINS"; }

case "$CMD" in
fetch)
  mkdir -p "$DIR_ARG"; B="$(cd "$DIR_ARG" && pwd)"
  for name in reth lodestar prysmctl; do
    url="$(pin "$name" 3)"; want="$(pin "$name" 4)"; file="$B/$(basename "$url")"
    [ -s "$file" ] || curl -fsSL --retry 3 -o "$file.part" "$url" && { [ -s "$file" ] || mv "$file.part" "$file"; }
    got="$(sha256sum "$file" | cut -d' ' -f1)"
    [ "$got" = "$want" ] || { rm -f "$file"; die "$name: sha256 $got is not the pinned $want ($url)"; }
    case "$file" in
      *.tar.gz) mkdir -p "$B/$name.d" && tar -xzf "$file" -C "$B/$name.d" && ln -sf "$B/$name.d/$name" "$B/$name" ;;
      *) chmod +x "$file" && ln -sf "$file" "$B/$name" ;;
    esac
    say "$name $(pin "$name" 2): sha256 $got"
  done
  ;;

genesis)
  [ ! -e "$DIR_ARG" ] || die "$DIR_ARG exists"
  : "${REALCL_DEPLOYER:?REALCL_DEPLOYER: the address funded at genesis}"
  mkdir -p "$DIR_ARG"; D="$(cd "$DIR_ARG" && pwd)"; B="${REALCL_BIN:-$D/../bin}"
  cp "$HERE/config.yaml" "$D/config.yaml"
  T=$(( $(date +%s) + ${REALCL_GENESIS_DELAY:-45} ))
  # Amsterdam (the execution side of Gloas) at Gloas's first slot: genesis + GLOAS_FORK_EPOCH * 32 * SECONDS_PER_SLOT.
  python3 -I "$HERE/elgenesis.py" --predeploys "$HERE/el-predeploys.json" --config "$D/config.yaml" \
    --deployer "$REALCL_DEPLOYER" --genesis-time "$T" > "$D/el-genesis.json"
  "$B/prysmctl" testnet generate-genesis --fork fulu --num-validators 64 --chain-config-file "$D/config.yaml" \
    --genesis-time "$T" --geth-genesis-json-in "$D/el-genesis.json" --geth-genesis-json-out "$D/el-genesis.out.json" \
    --output-ssz "$D/genesis.ssz" > "$D/prysmctl.log" 2>&1 || { tail -n 5 "$D/prysmctl.log"; die "prysmctl"; }
  # prysmctl rewrites the fork times it knows; Amsterdam's must still be Gloas's first slot.
  python3 -I "$HERE/elgenesis.py" --check "$D/el-genesis.out.json" --config "$D/config.yaml" --genesis-time "$T"
  openssl rand -hex 32 | tr -d '\n' > "$D/jwt.hex"
  "$B/reth" init --chain "$D/el-genesis.out.json" --datadir "$D/el" > "$D/reth-init.log" 2>&1 || { tail -n 5 "$D/reth-init.log"; die "reth init"; }
  echo "$T" > "$D/genesis-time"
  say "genesis at $T ($(date -u -d "@$T" +%H:%M:%S)): 64 interop validators, chain id $(jq -r .config.chainId "$D/el-genesis.out.json"), deployer $REALCL_DEPLOYER funded"
  ;;

start)
  D="$(cd "$DIR_ARG" && pwd)"; B="${REALCL_BIN:-$D/../bin}"; mkdir -p "$D/logs"
  [ ! -s "$D/pids" ] || die "already started ($D/pids): stop it first"
  cd "$D" # Lodestar names the git branch of its working directory in its version string
  "$B/reth" node --chain "$D/el-genesis.out.json" --datadir "$D/el" --http --http.addr 127.0.0.1 --http.port "$EL_RPC_PORT" \
    --http.api eth,net,web3,debug,txpool --authrpc.addr 127.0.0.1 --authrpc.port 8551 --authrpc.jwtsecret "$D/jwt.hex" \
    --disable-discovery --max-outbound-peers 0 --max-inbound-peers 0 --port 30399 --addr 127.0.0.1 --ipcdisable \
    --rpc.eth-proof-window 100000 >> "$D/logs/reth.log" 2>&1 &
  echo "$!" >> "$D/pids"
  for _ in $(seq 1 60); do curl -fsS -m 2 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' "$EL" > /dev/null 2>&1 && break; sleep 1; done
  "$B/lodestar" beacon --dataDir "$D/cl" --paramsFile "$D/config.yaml" --genesisStateFile "$D/genesis.ssz" \
    --execution.urls http://127.0.0.1:8551 --jwtSecret "$D/jwt.hex" --rest --rest.address 127.0.0.1 --rest.port "$CL_REST_PORT" \
    --rest.namespace all --port 19900 --listenAddress 127.0.0.1 --discv5 false --mdns false --sync.isSingleNode \
    --sync.slotImportTolerance 1000000 \
    --network.allowPublishToZeroPeers --suggestedFeeRecipient "${REALCL_DEPLOYER:-0x0000000000000000000000000000000000000000}" \
    --logFile "$D/logs/beacon.file.log" >> "$D/logs/beacon.log" 2>&1 &
  echo "$!" >> "$D/pids"
  for _ in $(seq 1 90); do curl -fsS -m 2 "$CL/eth/v1/node/health" > /dev/null 2>&1 && break; sleep 1; done
  "$B/lodestar" validator --dataDir "$D/vc" --paramsFile "$D/config.yaml" --beaconNodes "$CL" --interopIndexes 0..63 \
    --suggestedFeeRecipient "${REALCL_DEPLOYER:-0x0000000000000000000000000000000000000000}" >> "$D/logs/validator.log" 2>&1 &
  echo "$!" >> "$D/pids"
  sleep 5
  while read -r p; do kill -0 "$p" 2>/dev/null || { tail -n 20 "$D"/logs/*.log; bash "$0" stop "$D"; die "a client exited at start"; }; done < "$D/pids"
  say "started: reth $EL, Lodestar beacon $CL, validator (interop 0..63); $(curl -fsS "$CL/eth/v1/node/version" | jq -r .data.version)"
  ;;

wait-final)
  D="$(cd "$DIR_ARG" && pwd)"; E="${3:?epoch}"; t0=$(date +%s)
  while :; do
    f="$(curl -fsS -m 5 "$CL/eth/v1/beacon/states/head/finality_checkpoints" 2>/dev/null | jq -r .data.finalized.epoch 2>/dev/null || echo -1)"
    [ "${f:--1}" -ge "$E" ] 2>/dev/null && { say "finalized epoch $f (head slot $(curl -fsS "$CL/eth/v1/beacon/headers/head" | jq -r .data.header.message.slot))"; break; }
    [ $(( $(date +%s) - t0 )) -lt "${REALCL_WAIT_S:-1800}" ] || die "no finalized epoch $E after ${REALCL_WAIT_S:-1800} s (now $f)"
    while read -r p; do kill -0 "$p" 2>/dev/null || die "a client exited (see $D/logs)"; done < "$D/pids"
    sleep 6
  done
  ;;

base)
  D="$(cd "$DIR_ARG" && pwd)"; OUT="${3:?OUT}"; [ ! -e "$OUT" ] || die "$OUT exists"; mkdir -p "$OUT"
  python3 -I "$HERE/lcbase.py" --beacon "$CL" --config "$D/config.yaml" --out "$OUT"
  ;;

stop)
  D="$(cd "$DIR_ARG" && pwd)"
  # DIR/keep: a caller keeps the devnet past a step that stops it (REALCL_FORCE_STOP=1 stops it all the same)
  if [ -e "$D/keep" ] && [ "${REALCL_FORCE_STOP:-0}" != 1 ]; then say "kept running ($D/keep)"; exit 0; fi
  if [ -s "$D/pids" ]; then
    tac "$D/pids" | while read -r p; do kill "$p" 2>/dev/null || true; done
    for _ in $(seq 1 30); do alive=0; while read -r p; do kill -0 "$p" 2>/dev/null && alive=1; done < "$D/pids"; [ "$alive" = 0 ] && break; sleep 1; done
    while read -r p; do kill -9 "$p" 2>/dev/null || true; done < "$D/pids"
    rm -f "$D/pids"; say "stopped"
  fi
  ;;
*) sed -n 2,24p "$0"; exit 2 ;;
esac
