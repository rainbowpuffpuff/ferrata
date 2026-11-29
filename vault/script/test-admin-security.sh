#!/usr/bin/env bash
# Lightweight C-6/C-8 regression tests: no Solidity build, network, or vault/lib checkout needed.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(mktemp -d "${TMPDIR:-/tmp}/test-admin-security.XXXXXX")
trap 'rm -rf "$OUT"' EXIT
mkdir -p "$OUT/bin"
MOCK_LOG=$OUT/cast.log
export MOCK_LOG
cat > "$OUT/bin/cast" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >> "$MOCK_LOG"
case ${1:-} in
  to-check-sum-address) echo "$2" ;;
  chain-id)
    n=0; [[ ! -f $MOCK_LOG.chain-count ]] || n=$(cat "$MOCK_LOG.chain-count")
    n=$((n+1)); echo "$n" > "$MOCK_LOG.chain-count"
    if [[ ${MOCK_CHAIN_SECOND:-} == wrong && $n -ge 2 ]]; then echo 31338; else echo "${MOCK_CHAIN:-31337}"; fi ;;
  block-number) echo 1 ;;
  block) echo 0 ;;
  code) echo 0x01 ;;
  calldata) echo 0x ;;
  call)
    if [[ " $* " == *" globalCap(uint8)(uint256,uint256,uint256) "* ]]; then
      printf '123456789 [1.234e8]\n7 [7]\n123456788 [1.234e8]\n'
    else echo 0x; fi ;;
  send) echo '{"transactionHash":"0x0000000000000000000000000000000000000000000000000000000000000001","status":"0x1"}' ;;
  *) echo 0 ;;
esac
MOCK
chmod +x "$OUT/bin/cast"
export PATH="$OUT/bin:$PATH"
: > "$MOCK_LOG"
ADMIN=$ROOT/vault/script/admin.sh
V=0x0000000000000000000000000000000000000001
F=0x0000000000000000000000000000000000000002
pass() { echo "ok - $1"; }
fail() { echo "not ok - $1" >&2; exit 1; }
expect_refusal() {
  local out rc=0; out=$("$@" 2>&1) || rc=$?
  [[ $rc == 2 ]] || fail "expected usage refusal from $*: $out"
}
expect_refusal env -u FERRATA_CHAIN_ID bash "$ADMIN" --rpc-url http://mock --vault "$V" --from "$F" status
[[ ! -s $MOCK_LOG ]] || fail "missing chain pin touched the RPC"
pass "a chain pin is mandatory"
expect_refusal bash "$ADMIN" --rpc-url http://mock --chain-id 31337 --vault "$V" --from "$F" --password exposed status
pass "--password on argv is refused"
out=$(bash "$ADMIN" --rpc-url http://mock --chain-id 31337 --vault "$V" --from "$F" status)
[[ $out == *"capacity 123456789 value units"* && $out == *"refill 7 value units/s"* && $out == *"available 123456788 value units"* ]] || fail "global caps were not raw value units: $out"
[[ $out != *"at 18 decimals"* && $out != *"ETH"* ]] || fail "global caps were rendered as ETH"
pass "global caps are raw value units"
: > "$MOCK_LOG"; rm -f "$MOCK_LOG.chain-count"
rc=0; out=$(MOCK_CHAIN_SECOND=wrong bash "$ADMIN" --rpc-url http://mock --chain-id 31337 --vault "$V" --from "$F" --unlocked --send retire 2>&1) || rc=$?
[[ $rc == 1 && $out == *"serves chain 31338, not configured chain 31337"* ]] || fail "chain change before send was not refused: $out"
! grep -q '^send ' "$MOCK_LOG" || fail "cast send ran after the chain changed"
pass "the second eth_chainId check immediately precedes and gates cast send"
: > "$MOCK_LOG"; rm -f "$MOCK_LOG.chain-count"
bash "$ADMIN" --rpc-url http://mock --chain-id 31337 --vault "$V" --from "$F" --unlocked --send retire >/dev/null 2>&1 \
  || fail "a send on the pinned chain failed"
grep -q '^send .* --chain 31337 ' "$MOCK_LOG" || fail "cast send was not given the pinned chain: $(grep '^send ' "$MOCK_LOG")"
pass "cast send signs for the pinned chain (--chain), not for the endpoint's later answer"
