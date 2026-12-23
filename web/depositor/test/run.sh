#!/usr/bin/env bash
# web/depositor: the full browser test of the deposit page.
#
#   bash web/depositor/test/run.sh             the page's cases with a stand-in wallet (below)
#   bash web/depositor/test/run.sh metamask    the page with the real MetaMask extension (metamask_test.py)
#
# Starts a local anvil (chain id 11155111, port 18645, loopback only), builds the vault once, deploys
# script/WebDepositorLocal.s.sol (the CLI e2e vault plus two registered test tokens, an ERC-20 and a
# Tether-style one, minted to anvil's account 1), serves the page with web/depositor/serve.py on
# http://127.0.0.1:18646/ (as the README says to open it), then runs depositor_test.py: headless Chromium, an
# injected EIP-1193 wallet that forwards to anvil. The run's output goes to
# web/depositor/results/anvil-<the run's UTC date>.txt and one screenshot of the summary to
# web/depositor/results/anvil-<date>.png. Exits non-zero on any failure; anvil and the server are stopped on
# exit. No network request leaves this machine: foundry talks only to the loopback anvil, the browser only to
# the loopback server, and the page only to the injected wallet.
#
# With `metamask`: MetaMask's own release for Chrome, unpacked from METAMASK_ZIP or downloaded once from its GitHub
# release (the only request that leaves this machine) into METAMASK_DIR (default web/depositor/test/.metamask, ignored by
# git), its SHA-256 checked either way. anvil runs with chain id 31337 and accounts of another phrase, so that it holds no
# key of the wallet's account; that account is given 10 test ETH and the test tokens.
set -euo pipefail

MODE="${1:-stand-in}"
case "$MODE" in stand-in|metamask) ;; *) echo "usage: run.sh [metamask]" >&2; exit 2;; esac
METAMASK_VERSION=13.61.1
METAMASK_SHA256=8ca334c5d086f2b269c7f7f820b90ce631282d1074780127b0a06c673f3b3d1c

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PORT=18645
CHAIN_ID=11155111
[ "$MODE" = stand-in ] || CHAIN_ID=31337
RPC="http://127.0.0.1:$PORT"
PAGE_PORT=18646
RESULTS="$ROOT/web/depositor/results"
DATE="$(date -u +%Y-%m-%d)"
RECORD="$RESULTS/anvil-$DATE.txt"
ANVIL_LOG="$RESULTS/anvil-$PORT.log"
DEPLOY_LOG="$RESULTS/deploy-$PORT.log"

command -v anvil >/dev/null || { echo "anvil (foundry) is not in PATH" >&2; exit 1; }
command -v forge >/dev/null || { echo "forge (foundry) is not in PATH" >&2; exit 1; }
command -v python3 >/dev/null || { echo "python3 is not in PATH (the test needs Playwright for python)" >&2; exit 1; }
python3 -c 'from playwright.sync_api import sync_playwright' 2>/dev/null \
  || { echo "python3 cannot import playwright (pip install playwright; playwright install chromium)" >&2; exit 1; }

mkdir -p "$RESULTS"

ANVIL_ARGS=()
if [ "$MODE" = metamask ]; then
  command -v cast >/dev/null || { echo "cast (foundry) is not in PATH" >&2; exit 1; }
  ANVIL_ARGS=(--mnemonic "legal winner thank year wave sausage worth useful legal winner thank yellow") # BIP-39's own test phrase
  MM="${METAMASK_DIR:-$ROOT/web/depositor/test/.metamask}"
  mkdir -p "$MM"
  ZIP="${METAMASK_ZIP:-$MM/metamask-chrome-$METAMASK_VERSION.zip}"
  [ -f "$ZIP" ] || curl -fsSL -o "$ZIP" \
    "https://github.com/MetaMask/metamask-extension/releases/download/v$METAMASK_VERSION/metamask-chrome-$METAMASK_VERSION.zip"
  echo "$METAMASK_SHA256  $ZIP" | sha256sum --check --quiet - || { echo "$ZIP is not MetaMask $METAMASK_VERSION's release" >&2; exit 1; }
  rm -rf "$MM/extension"; mkdir "$MM/extension"
  python3 -I -m zipfile -e "$ZIP" "$MM/extension/"
  echo "MetaMask $METAMASK_VERSION: its GitHub release for Chrome, SHA-256 $METAMASK_SHA256"
fi

# ---- anvil, local only; the code-size limit is the one the CLI's e2e test uses (the linked vault is large)
anvil --port "$PORT" --chain-id "$CHAIN_ID" --code-size-limit 100000 "${ANVIL_ARGS[@]}" >"$ANVIL_LOG" 2>&1 &
ANVIL_PID=$!
SERVE_PID=""
cleanup() {
  kill "$ANVIL_PID" 2>/dev/null || true; wait "$ANVIL_PID" 2>/dev/null || true
  if [ -n "$SERVE_PID" ]; then kill "$SERVE_PID" 2>/dev/null || true; wait "$SERVE_PID" 2>/dev/null || true; fi
}
trap cleanup EXIT

jrpc() { curl -s -H 'Content-Type: application/json' -d "$1" "$RPC"; }
jfield() { jrpc "$1" | python3 -c 'import json,sys
try:
    j = json.load(sys.stdin)
    v = j["result"] if "result" in j else "MISSING"
    print(v if isinstance(v, str) else json.dumps(v))
except Exception:
    print("MISSING")'; }
for _ in $(seq 1 100); do
  if [ "$(jfield '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}')" = "$(printf '0x%x' "$CHAIN_ID")" ]; then
    break
  fi
  sleep 0.2
done
echo "anvil: chain id $CHAIN_ID on $RPC"

ACCOUNTS="$(jfield '{"jsonrpc":"2.0","id":1,"method":"eth_accounts","params":[]}')"
SENDER="$(printf '%s' "$ACCOUNTS" | python3 -c 'import json,sys; print(json.load(sys.stdin)[0])')"
DEPOSITOR="$(printf '%s' "$ACCOUNTS" | python3 -c 'import json,sys; print(json.load(sys.stdin)[1])')"
if [ "$MODE" = metamask ]; then
  DEPOSITOR=0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266 # the first account of the phrase MetaMask imports (metamask.py)
  [ "$(jfield "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"anvil_setBalance\",\"params\":[\"$DEPOSITOR\",\"0x8ac7230489e80000\"]}")" = null ] \
    || { echo "anvil did not set the wallet's balance" >&2; exit 1; }
fi
echo "anvil: deployer $SENDER, the browser's wallet account $DEPOSITOR"

# ---- the vault: build once, then deploy the CLI e2e vault plus the registered test token
echo "forge: building the vault (cached after the first run)"
(cd "$ROOT/vault" && nice -n 19 forge build --offline >"$RESULTS/build-$PORT.log" 2>&1) \
  || { echo "forge build failed; see $RESULTS/build-$PORT.log" >&2; exit 1; }

echo "forge script: deploying script/WebDepositorLocal.s.sol"
(cd "$ROOT/vault" && WEB_DEPOSITOR_ACCOUNT="$DEPOSITOR" nice -n 19 forge script script/WebDepositorLocal.s.sol \
  --rpc-url "$RPC" --broadcast --unlocked --sender "$SENDER" --offline --slow) >"$DEPLOY_LOG" 2>&1 \
  || { echo "the deployment failed; see $DEPLOY_LOG" >&2; exit 1; }
# forge prints the console lines of the script indented under "== Logs =="; pick the labelled addresses.
deployed_label() { grep -Eo "$1 0x[0-9a-fA-F]{40}" "$DEPLOY_LOG" | head -1 | awk '{print $2}' || true; }
VAULT="$(deployed_label FERRATA_WEB_VAULT)"
TOKEN="$(deployed_label FERRATA_WEB_TOKEN)"
TETHER="$(deployed_label FERRATA_WEB_TETHER)"
[ -n "$VAULT" ] && [ -n "$TOKEN" ] && [ -n "$TETHER" ] || { echo "could not read the deployed addresses from $DEPLOY_LOG" >&2; exit 1; }
CODE="$(jfield "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"eth_getCode\",\"params\":[\"$VAULT\",\"latest\"]}")"
[ "$CODE" != "0x" ] && [ "$CODE" != "MISSING" ] || { echo "the vault $VAULT has no code on anvil" >&2; exit 1; }
echo "deployed: vault $VAULT, test token $TOKEN, Tether-style token $TETHER"

# ---- the page, served as the README says (127.0.0.1 only)
SERVE_LOG="$RESULTS/serve-$PAGE_PORT.log"
python3 -I "$ROOT/web/depositor/serve.py" --port "$PAGE_PORT" >"$SERVE_LOG" 2>&1 &
SERVE_PID=$!
PAGE_URL="http://127.0.0.1:$PAGE_PORT/"
for _ in $(seq 1 50); do
  curl -s -o /dev/null "$PAGE_URL" && break
  sleep 0.2
done
curl -s -o /dev/null "$PAGE_URL" || { echo "serve.py did not answer; see $SERVE_LOG" >&2; exit 1; }
echo "serve.py: $(head -1 "$SERVE_LOG")"

# ---- the browser test
echo
if [ "$MODE" = metamask ]; then
  RECORD="$RESULTS/metamask-$DATE.txt"
  FERRATA_RPC="$RPC" FERRATA_VAULT="$VAULT" FERRATA_TOKEN="$TOKEN" FERRATA_PAGE_URL="$PAGE_URL" FERRATA_RECORD_DATE="$DATE" \
    FERRATA_METAMASK="$MM/extension" FERRATA_METAMASK_PROFILE="$MM/profile" \
    FERRATA_METAMASK_RELEASE="MetaMask $METAMASK_VERSION, its GitHub release for Chrome, SHA-256 $METAMASK_SHA256" \
    python3 "$ROOT/web/depositor/test/metamask_test.py"
  rm -rf "$MM/profile"
else
FERRATA_RPC="$RPC" FERRATA_VAULT="$VAULT" FERRATA_TOKEN="$TOKEN" FERRATA_TETHER="$TETHER" FERRATA_ACCOUNT="$DEPOSITOR" \
  FERRATA_PAGE_URL="$PAGE_URL" FERRATA_RECORD_DATE="$DATE" \
  python3 "$ROOT/web/depositor/test/depositor_test.py"
fi

# ---- keep the scratch logs only when something failed
rm -f "$ANVIL_LOG" "$DEPLOY_LOG" "$RESULTS/build-$PORT.log" "$SERVE_LOG"
echo
echo "ok: every case passed; the record is $RECORD"
