# Sourced by box.sh (`box.sh metamask [NAME]`): the Bridge tab's deposits with the REAL MetaMask extension (its GitHub
# release, hash checked) in headless Chromium, against anvil (chain id 31337, loopback) with FerrataVault deployed as
# e2e.sh does. anvil's accounts come from another phrase than the one MetaMask imports, so only MetaMask can sign for the
# depositor. The LEZ side is test/v040_stub.py: a deposit needs nothing of LEZ but the network's version. The driver of
# MetaMask is web/depositor/test/metamask.py. MM_ZIP names a copy of the release already on this machine.
NAME="${1:-metamask-$(date -u +%Y-%m-%d)}"
OUT="$WALLET/test/results/$NAME"; LOGS="$WORK/metamask/logs"
rm -rf "$OUT" "$LOGS"; mkdir -p "$OUT" "$LOGS"
MM_VER=13.61.1
MM_SHA=8ca334c5d086f2b269c7f7f820b90ce631282d1074780127b0a06c673f3b3d1c   # MetaMask's own SHA256SUMS for the release
MM_ZIP="${MM_ZIP:-$WORK/metamask/metamask-chrome-$MM_VER.zip}"; MM_DIR="$WORK/metamask/extension"
for t in anvil forge cast node; do command -v "$t" > /dev/null || die "$t is not in PATH"; done
[ -f "$MM_ZIP" ] || curl -fsSL -m 300 -o "$MM_ZIP" "https://github.com/MetaMask/metamask-extension/releases/download/v$MM_VER/metamask-chrome-$MM_VER.zip"
echo "$MM_SHA  $MM_ZIP" | sha256sum --check --quiet - || die "$MM_ZIP is not MetaMask $MM_VER's release"
rm -rf "$MM_DIR"; mkdir -p "$MM_DIR"
python3 -I -m zipfile -e "$MM_ZIP" "$MM_DIR/"

ANVIL_PORT=18645; ANVIL_URL="http://127.0.0.1:$ANVIL_PORT"; PORT=18650; STUB_PORT=18700
DEPOSITOR=0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266   # the first account of the phrase MetaMask imports
trap 'stop_all; [ -n "${STUB_PID:-}" ] && kill "$STUB_PID" 2>/dev/null || true' EXIT
anvil --host 127.0.0.1 --port "$ANVIL_PORT" --chain-id 31337 --code-size-limit 100000 \
  --mnemonic "legal winner thank year wave sausage worth useful legal winner thank yellow" > "$LOGS/anvil.log" 2>&1 &
ANVIL_PID=$!
ejson() { curl -sS -m 5 -H 'Content-Type: application/json' --data "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "$ANVIL_URL"; }
for _ in $(seq 1 100); do ejson eth_chainId 2>/dev/null | grep -q 0x7a69 && break; sleep 0.2; done
kill -0 "$ANVIL_PID" 2>/dev/null || die "anvil did not start (is port $ANVIL_PORT taken?)"
SENDER="$(ejson eth_accounts | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["result"][0])')"
ejson anvil_setBalance "[\"$DEPOSITOR\",\"0x8ac7230489e80000\"]" > /dev/null
( cd "$REPO/vault" && forge build --offline > "$LOGS/forge-build.log" 2>&1 ) || { tail -20 "$LOGS/forge-build.log"; die "forge build failed"; }
( cd "$REPO/vault" && WEB_DEPOSITOR_ACCOUNT="$DEPOSITOR" forge script script/WebDepositorLocal.s.sol --rpc-url "$ANVIL_URL" \
    --broadcast --unlocked --sender "$SENDER" --offline --slow > "$LOGS/forge-deploy.log" 2>&1 ) || { tail -20 "$LOGS/forge-deploy.log"; die "vault deployment failed"; }
rm -rf "$REPO/vault/broadcast/WebDepositorLocal.s.sol/31337" "$REPO/vault/cache/WebDepositorLocal.s.sol/31337"
deployed() { grep -Eo "$1 0x[0-9a-fA-F]{40}" "$LOGS/forge-deploy.log" | head -1 | awk '{print $2}'; }
VAULT="$(deployed FERRATA_WEB_VAULT)"; TOKEN="$(deployed FERRATA_WEB_TOKEN)"
[ -n "$VAULT" ] && [ -n "$TOKEN" ] || die "no addresses in the deployment log"

python3 -I - "$WALLET/config.json" "$LOGS/config.json" "$VAULT" "$TOKEN" "$ANVIL_URL" <<'PY'
import json, sys
src, dst, vault, token, rpc = sys.argv[1:6]
c = json.load(open(src))
c["bridge"].update({"vault": vault, "evmChainId": 31337, "evmRpc": rpc, "evmChainName": "Local anvil",
                    "token": {"address": token, "symbol": "TUSD", "decimals": 6}})
c["network"] = "local test (the real MetaMask over anvil)"
json.dump(c, open(dst, "w"), indent=1)
PY
python3 -I "$HERE/v040_stub.py" --port "$STUB_PORT" --log "$LOGS/wires.jsonl" > "$LOGS/stub.log" 2>&1 &
STUB_PID=$!
python3 -I "$HERE/serve.py" --port "$PORT" --config "$LOGS/config.json" --rpc "http://127.0.0.1:$STUB_PORT/rpc" > "$LOGS/serve.log" 2>&1 &
SERVE_PID=$!
for _ in $(seq 1 50); do curl -fsS -m 2 "http://127.0.0.1:$PORT/" > /dev/null 2>&1 && break; sleep 0.2; done

set +e
# Without TMPDIR: Chromium's singleton socket is made under it, and a socket's path holds at most 107 bytes.
env -u TMPDIR MM_EXT="$MM_DIR" MM_PROFILE="$WORK/metamask/profile" MM_RELEASE="MetaMask $MM_VER, metamask-chrome-$MM_VER.zip, SHA-256 $MM_SHA" \
  WALLET_URL="http://127.0.0.1:$PORT/" WALLET_ANVIL="$ANVIL_URL" WALLET_VAULT="$VAULT" WALLET_TOKEN="$TOKEN" WALLET_OUT="$OUT" \
  ${WALLET_PY:-python3} "$HERE/metamask_test.py" 2>&1 | tee "$LOGS/metamask.log"
rc=${PIPESTATUS[0]}
set -e
rm -rf "$WORK/metamask/profile"
echo "== metamask exit $rc; record $OUT"
exit "$rc"
