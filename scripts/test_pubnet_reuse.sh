#!/usr/bin/env bash
# A proxy is reused only when both its journal and its network are this run's. Only loopback HTTP is used.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
W="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/test-pubnet-reuse.XXXXXX")" && pwd -P)" # canonical: the journal path is compared
REAL_PYTHON="$(command -v python3)"
PIDS=""
PUBNET_PID=""
# shellcheck source=pubnet.sh
. "$ROOT/scripts/pubnet.sh"

cleanup() {
  local p
  pubnet_down
  for p in $PIDS; do kill "$p" 2>/dev/null || true; done
  for p in $PIDS; do wait "$p" 2>/dev/null || true; done
  rm -rf "$W"
}
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

cat >"$W/standin.py" <<'PY'
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

port_file, network, journal = sys.argv[1:]

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        request = json.loads(self.rfile.read(length))
        result = {"journal": journal}
        if network:
            result["network"] = network
        response = {"jsonrpc": "2.0", "id": request.get("id"), "result": result}
        body = json.dumps(response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
with open(port_file, "w") as f:
    f.write(str(server.server_address[1]) + "\n")
server.serve_forever()
PY

mkdir -p "$W/bin"
cat >"$W/bin/python3" <<'SH'
#!/bin/sh
printf '%s\n' "$*" >>"$PROXY_LAUNCHES"
exit 1
SH
chmod +x "$W/bin/python3"

start_standin() {
  local name="$1" network="$2" dir="$3" i
  mkdir -p "$dir"
  "$REAL_PYTHON" -I "$W/standin.py" "$W/$name.port" "$network" "$dir/journal.jsonl" \
    >"$W/$name.log" 2>&1 &
  local pid=$!
  PIDS="$PIDS $pid"
  for i in $(seq 1 50); do
    [ -s "$W/$name.port" ] && break
    kill -0 "$pid" 2>/dev/null || { cat "$W/$name.log" >&2; fail "$name stand-in exited"; }
    sleep 0.1
  done
  [ -s "$W/$name.port" ] || fail "$name stand-in did not write its port"
  STANDIN_URL="http://127.0.0.1:$(cat "$W/$name.port")"
}

reset_pubnet() {
  unset PUBNET_URL PUBNET_DIR PUBNET_NETWORK PUBNET_SENDER PUBNET_FIRST
  PUBNET_PID=""
  : >"$W/launches"
}

# (a) PUBNET_URL names this journal, but its proxy serves another network: permanent mismatch, no launch.
reset_pubnet
start_standin a sepolia "$W/a"
export PUBNET_URL="$STANDIN_URL"
rc=0
PATH="$W/bin:$PATH" PROXY_LAUNCHES="$W/launches" \
  pubnet_up local "$W/a" "" "http://127.0.0.1:9" >"$W/a.out" 2>"$W/a.err" || rc=$?
[ "$rc" = 2 ] || fail "(a) returned $rc, not 2"
grep -q 'sepolia' "$W/a.err" && grep -q 'local' "$W/a.err" || fail "(a) did not name both networks"
[ ! -e "$W/a/proxy.log" ] || fail "(a) created proxy.log"
[ ! -e "$W/a/port" ] || fail "(a) created a new port file"
[ ! -s "$W/launches" ] || fail "(a) launched a proxy"
echo 'PASS (a): PUBNET_URL network mismatch returns 2 without a launch'

# (b) The same mismatch discovered through DIR/port, with PUBNET_URL unset.
reset_pubnet
start_standin b sepolia "$W/b"
cp "$W/b.port" "$W/b/port"
rc=0
PATH="$W/bin:$PATH" PROXY_LAUNCHES="$W/launches" \
  pubnet_up local "$W/b" "" "http://127.0.0.1:9" >"$W/b.out" 2>"$W/b.err" || rc=$?
[ "$rc" = 2 ] || fail "(b) returned $rc, not 2"
grep -q 'sepolia' "$W/b.err" && grep -q 'local' "$W/b.err" || fail "(b) did not name both networks"
[ ! -e "$W/b/proxy.log" ] || fail "(b) created proxy.log"
cmp -s "$W/b.port" "$W/b/port" || fail "(b) changed the stand-in port file"
[ ! -s "$W/launches" ] || fail "(b) launched a proxy"
echo 'PASS (b): DIR/port network mismatch returns 2 without a launch'

# (c) The requested network and journal both match: reuse the caller's proxy.
reset_pubnet
start_standin c local "$W/c"
export PUBNET_URL="$STANDIN_URL"
PATH="$W/bin:$PATH" PROXY_LAUNCHES="$W/launches" \
  pubnet_up local "$W/c" "" "http://127.0.0.1:9" >"$W/c.out" 2>"$W/c.err"
[ "$PUBNET_URL" = "$STANDIN_URL" ] || fail "(c) replaced the matching proxy URL"
[ ! -e "$W/c/proxy.log" ] && [ ! -e "$W/c/port" ] || fail "(c) launched a second proxy"
echo 'PASS (c): matching network and journal are reused'

# (d) An older proxy whose status has no network does not qualify for reuse.
reset_pubnet
start_standin d "" "$W/d"
export PUBNET_URL="$STANDIN_URL"
rc=0
PATH="$W/bin:$PATH" PROXY_LAUNCHES="$W/launches" \
  pubnet_up local "$W/d" "" "http://127.0.0.1:9" >"$W/d.out" 2>"$W/d.err" || rc=$?
[ "$rc" != 0 ] || fail "(d) reused a status response without a network"
[ "$PUBNET_URL" = "$STANDIN_URL" ] || fail "(d) unexpectedly replaced its URL"
[ -s "$W/launches" ] || fail "(d) did not try the ordinary startup path"
[ ! -e "$W/d/port" ] || fail "(d) unexpectedly obtained a proxy port"
echo 'PASS (d): a status response without a network is not reused'

echo 'PASS: proxy reuse requires both the requested network and the journal'
