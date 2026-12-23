#!/usr/bin/env bash
# `monitor` on the public run's Sepolia vault with one recorded node view, three times: by the live key set alone, with
# the vault's own identity file, and with an identity file whose first key is another. Read only: a dry run with no key.
#   run.sh MONITOR NODE_VIEW OUT     MONITOR: the release binary; NODE_VIEW: what ferrata-bridge-nodeview printed
#                                    (e2e/runs/monitor-public-v041-1/cold/warmup-view.json is one); OUT: a new folder
set -u
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
mon="$(realpath "${1:?MONITOR}")"; view="$(realpath "${2:?NODE_VIEW}")"; mkdir "${3:?OUT}" || exit 1; out="$(realpath "$3")"
identity="$repo/e2e/runs/testnet041-bridge-1/params/identity.json"
run() { # NAME ARGS...
  local name="$1"; shift; mkdir "$out/$name"
  "$mon" run --rpc "${SEPOLIA_RPC:-https://rpc.sepolia.ethpandaops.io}" --vault 0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112 \
    --chain-id 11155111 --node "file:$view" --state "$out/$name/state.json" --dry-run --alert-log "$out/$name/alerts.jsonl" \
    --alert-level info --start-block 12365517 --max-polls 6 --delta-g 36000 "$@" > "$out/$name/monitor.log" 2>&1
  local rc=$?
  echo "$name: exit $rc"
}
run live-only
sleep 20 # the public endpoint limits eth_getLogs
run founding --founding-committee "$identity"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); d["channel"]["keys"][0]="0x"+"07"*32; json.dump(d,open(sys.argv[2],"w"))' \
  "$identity" "$out/other-identity.json"
run other-keys --founding-committee "$out/other-identity.json"
