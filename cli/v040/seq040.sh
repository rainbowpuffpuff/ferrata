#!/usr/bin/env bash
# LEZ v0.4.0's own standalone sequencer (sequencer_service built with its `standalone` feature: its mock Bedrock actor,
# no Logos Blockchain node), on 127.0.0.1 only, for the clients' live runs (cli/v040/live-clients.sh, the browser tests'
# --sequencer mode). The binaries come from a v0.4.0 bundle (checkpoint/attestor/zone-bundle.sh v0.4.0: bin/
# sequencer_service_standalone, bin/r0vm 3.1.0, lez-config/local.json), checked against its SHA256SUMS.
#
#   cli/v040/seq040.sh start DIR BUNDLE [PORT]   unpack BUNDLE into DIR (once), set up a fresh home, start the sequencer
#                                                (pid DIR/seq.pid, log DIR/sequencer.log), wait for block 2, print the URL
#   cli/v040/seq040.sh stop DIR                  stop it
#   cli/v040/seq040.sh url DIR                   print its URL (exit 1 when it is not running)
#
# PORT defaults to 19490; gossip and metrics take PORT-200 and PORT-100 on loopback. RISC0_DEV_MODE is unset for the
# sequencer (it verifies real proofs, as LEZ runs it). Nothing listens beyond 127.0.0.1.
set -euo pipefail
cmd="${1:?usage: $0 start DIR BUNDLE [PORT] | stop DIR | url DIR}"; DIR="$(realpath -m "${2:?DIR}")"
running() { [ -f "$DIR/seq.pid" ] && kill -0 "$(cat "$DIR/seq.pid")" 2>/dev/null; }
case "$cmd" in
  stop)
    if running; then
      pid="$(cat "$DIR/seq.pid")"; kill "$pid"
      for _ in $(seq 1 50); do running || break; sleep 0.2; done
      if running; then kill -9 "$pid"; for _ in $(seq 1 25); do running || break; sleep 0.2; done; fi
      running && { echo "the sequencer (pid $pid) is still running" >&2; exit 1; }
    fi
    rm -f "$DIR/seq.pid"; echo "stopped"; exit 0 ;;
  url)
    running || { echo "not running" >&2; exit 1; }; cat "$DIR/url"; exit 0 ;;
  start) ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac
BUNDLE="$(realpath -e "${3:?BUNDLE: a LEZ v0.4.0 bundle (.tar.zst)}")"; PORT="${4:-19490}"
running && { echo "already running: $(cat "$DIR/url")"; exit 0; }
mkdir -p "$DIR/bundle"
if [ ! -f "$DIR/bundle/SHA256SUMS" ]; then zstd -q -d -c "$BUNDLE" | tar -C "$DIR/bundle" -xf -; fi
( cd "$DIR/bundle" && sha256sum -c --quiet SHA256SUMS ) || { echo "the bundle's SHA256SUMS do not hold" >&2; exit 1; }
tag="$(cat "$DIR/bundle/lez-config/lez-tag.txt" 2>/dev/null || true)"
case "$tag" in "v0.4.0 a255b42c"*) ;; *) echo "the bundle is not LEZ v0.4.0 (a255b42c): ${tag:-no lez-tag.txt}" >&2; exit 1 ;; esac
SEQ="$DIR/bundle/bin/sequencer_service_standalone"; R0VM="$DIR/bundle/bin/r0vm"; chmod +x "$SEQ" "$R0VM"
H="$DIR/seqhome"; rm -rf "$H"; cfg="$DIR/seq-config.json"
python3 -I - "$DIR/bundle/lez-config/local.json" "$cfg" "$PORT" <<'PY'
import json, sys
c = json.load(open(sys.argv[1]))
p = int(sys.argv[3])
c["gossip"] = {"listen_addr": f"/ip4/127.0.0.1/udp/{p - 200}/quic-v1", "bootstrap_peers": []}
c["metrics_listen_address"] = f"127.0.0.1:{p - 100}"
json.dump(c, open(sys.argv[2], "w"), indent=2)
PY
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26  # the dev node's funded key (LEZ's compose default)
RISC0_SERVER_PATH="$R0VM" "$SEQ" setup "$H" --config "$cfg" --funding-public-key "$FUND" --create-channel > "$DIR/setup.log" 2>&1 \
  || { tail -n 20 "$DIR/setup.log" >&2; exit 1; }
( export RUST_LOG="info,risc0_zkvm=warn,kameo=warn" RISC0_SERVER_PATH="$R0VM"; unset RISC0_DEV_MODE
  exec setsid nice -n 10 "$SEQ" start "$H" --rpc-listen-address "127.0.0.1:$PORT" ) > "$DIR/sequencer.log" 2>&1 &
echo $! > "$DIR/seq.pid"
URL="http://127.0.0.1:$PORT"; echo "$URL" > "$DIR/url"
# A start that fails below stops what it started.
failed() { echo "$1" >&2; bash "$0" stop "$DIR" > /dev/null 2>&1; exit 1; }
for _ in $(seq 1 180); do
  h="$(curl -s -m 5 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "$URL" \
       | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("result",""))' 2>/dev/null || true)"
  [ -n "$h" ] && [ "$h" -ge 2 ] 2>/dev/null && { echo "$URL"; exit 0; }
  running || { tail -n 20 "$DIR/sequencer.log" >&2; failed "the sequencer exited"; }
  sleep 1
done
failed "no block 2 within 180 s"
