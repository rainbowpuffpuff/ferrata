#!/usr/bin/env bash
# The other clients against the round trip's live LEZ v0.4.0 zone and its anvil fork: run by
# scripts/ci/sequencer-roundtrip-hook.sh before anvil stops (CI_RT_AFTER, which cli/v040/roundtrip.sh sets), whatever the
# round trip's steps did, with its names in the environment (RPC, CHAIN, SEQ, R, W, B, U, VAULT, BRIDGE, ATTEST, SA, FROM,
# RELAYER, DEPLOYER, DEPOSITOR, MOCK, REL_ID). Records in R/clients/ (summary.tsv: client, exit, what it showed):
#   1. ferrata lez-version: this build's LEZ and the network's
#   2. attest-monitor state (monitor/attest, built on LEZ v0.4.0's lee_core): the attestation program's instance that
#      crown-driver initialised, read from the sequencer and decoded
#   3. ferrata-relayer with --sequencer, one round: its LEZ side on v0.4.0 (the version check, the burn watch over the
#      zone's blocks) beside its Ethereum side, as a fresh relayer state and LEZ wallet
#   4. seqnet-chain (the chain service, which stands in for Logos Core's own modules) and the bridge module's calls through
#      it (modules/ferrata_bridge_module's `call wallet` driver): open, info, scan, registry
# Each needs only what the round trip had made when it stopped; a client whose inputs are missing is recorded as skipped.
set -uo pipefail
# Everything here is 127.0.0.1 (the zone, anvil, seqnet-chain): no proxy from the environment (review round 4: the chain
# service's readiness and stop requests went to http_proxy's host). test_loopback_only.py runs these lines.
# no-proxy {
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
# } no-proxy
C="$R/clients"; mkdir -p "$C"; S="$C/summary.tsv"; : > "$S"
CHAIN_PID=""; MODULE_PID=""
# seqnet-chain logs every reply, module.session's bridge seed among them: kept out of the record, whatever its form.
# Fail closed: each line is read as JSON (any spelling of the key, escaped or not, is decoded) and every bridge_seed value
# at any depth becomes the placeholder (an iterative walk: no depth makes it fail); a line that cannot be read, scrubbed
# and written as JSON is replaced whole, whatever it holds, and so is one that still names a bridge seed anywhere once its
# bridge_seed fields are redacted (a string holding a serialized reply, at any level of escaping, in any letter case),
# or that repeats a seed value redacted anywhere in the log in any field (as given; as hex in any case, with or without
# 0x; as base64 or base64url; as a list of byte values, nested or not);
# if Python fails, the log is removed.
# scripts/test_verify_lez040_clients.py runs this function on every form (reviews rounds 2 to 5).
SEED_LINE='{"note":"a line the seed scrub did not keep, not recorded"}'
scrub_bridge_seeds() {
  python3 -I -c '
import base64, json, os, re, sys
path, placeholder = sys.argv[1], sys.argv[2]
REDACTED = "\"bridge_seed\":\"(not recorded)\""
def names_a_seed(text):
    # What is left once the redacted fields are taken out, with every \uXXXX escape (at any depth) decoded and the
    # backslashes dropped: any "bridge" then "seed" is a seed this walk did not reach.
    t = text.replace(REDACTED, "")
    for _ in range(8):
        u = re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), t)
        if u == t:
            break
        t = u
    return re.search(r"bridge[\W_]*seed", t.replace("\\", ""), re.I) is not None
seeds, short, raw = set(), set(), set()
def as_bytes(value):
    # The bytes a value spells, if any: a list of byte values (nested lists flattened), such a list written out as a
    # string, a hex string (0x or not), or a base64 or base64url string.
    if isinstance(value, list):
        flat, stack = [], [value]
        while stack:
            v = stack.pop()
            if isinstance(v, list):
                stack.extend(reversed(v))
            elif isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 256:
                flat.append(v)
            else:
                return []
        return [bytes(flat)] if flat else []
    if not isinstance(value, str):
        return []
    out, t = [], value.strip()
    if re.fullmatch(r"\[[\[\]\d,\s]*\]", t):
        values = [int(x) for x in re.findall(r"\d+", t)]
        if values and all(v < 256 for v in values):
            out.append(bytes(values))
    h = t.lower().removeprefix("0x")
    if h and len(h) % 2 == 0 and re.fullmatch(r"[0-9a-f]+", h):
        out.append(bytes.fromhex(h))
    if re.fullmatch(r"[A-Za-z0-9+/_-]+=*", t) and len(t) >= 4:
        for alt in (None, b"-_"):
            try:
                out.append(base64.b64decode(t + "=" * (-len(t) % 4), altchars=alt, validate=True))
            except Exception:
                pass
    return out
def remember(value):
    # A redacted seed: its text as given, and the bytes it spells (32 for a bridge seed). One of 8 bytes or more is
    # looked for inside every other value; a shorter one only as a whole value (inside, it would match by chance).
    raw.add(json.dumps(value, sort_keys=True))
    for b in as_bytes(value):
        if len(b) >= 8:
            seeds.add(b)
        elif b:
            short.add(b)
def inside_text(text):
    # A seed written inside a longer string: as hex (any case), as base64 or base64url (padded or not), or as a
    # bracketed list of byte values (nested or not).
    low = text.lower()
    for seed in seeds:
        b64 = base64.b64encode(seed).decode()
        if seed.hex() in low or b64.rstrip("=") in text or base64.urlsafe_b64encode(seed).decode().rstrip("=") in text:
            return True
    for m in re.finditer(r"\[[\[\]\d,\s]*\]", text):
        values = [int(x) for x in re.findall(r"\d+", m.group(0))]
        if values and all(v < 256 for v in values) and any(seed in bytes(values) for seed in seeds):
            return True
    return False
def repeats_a_seed(root):
    # Any value or key of the line, each on its own (not joined with its neighbours): a redacted seed as given; bytes
    # holding a seed (or equal to a short one); a string holding one in any of those spellings.
    stack = [root]
    while stack:
        v = stack.pop()
        if json.dumps(v, sort_keys=True) in raw:
            return True
        spelt = as_bytes(v)
        if any(seed in b for b in spelt for seed in seeds) or any(b in short for b in spelt):
            return True
        if isinstance(v, str) and inside_text(v):
            return True
        if isinstance(v, dict):
            stack.extend(v.keys())
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return False
def scrub(root):
    stack = [root]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            for k in v:
                if k == "bridge_seed":
                    if v[k] != "(not recorded)":  # a line already redacted names no seed
                        remember(v[k])
                    v[k] = "(not recorded)"
                elif isinstance(v[k], (dict, list)):
                    stack.append(v[k])
        elif isinstance(v, list):
            stack.extend(x for x in v if isinstance(x, (dict, list)))
    return root
out = []
for line in open(path, encoding="utf-8", errors="surrogateescape").read().splitlines():
    try:
        value = scrub(json.loads(line))
        out.append((json.dumps(value, separators=(",", ":"), ensure_ascii=False), value))
    except Exception:  # not JSON, or too deep to read or write as JSON: not kept
        out.append((None if line.strip() else line, None))
# A second pass, once every redacted seed is known: a line naming a seed, or repeating one, is not kept.
def kept(text, value):
    if text is None:
        return placeholder
    if text and (names_a_seed(text) or (value is not None and repeats_a_seed(value))):
        return placeholder
    return text
out = [kept(t, v) for t, v in out]
tmp = path + ".scrub"
with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
    f.write("".join(l + "\n" for l in out))
os.replace(tmp, path)
' "$1" "$SEED_LINE" || rm -f "$1" "$1.scrub"
}
cleanup() {
  for p in $MODULE_PID $CHAIN_PID; do kill "$p" 2>/dev/null; done
  for p in $MODULE_PID $CHAIN_PID; do
    for _ in $(seq 20); do kill -0 "$p" 2>/dev/null || break; sleep 0.25; done
    kill -9 "$p" 2>/dev/null; wait "$p" 2>/dev/null
  done
  [ -f "$C/chain-calls.jsonl" ] && { scrub_bridge_seeds "$C/chain-calls.jsonl" || rm -f "$C/chain-calls.jsonl"; }
  return 0
}
trap cleanup EXIT
trap 'exit 130' INT TERM
note() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" >> "$S"; echo "[clients $(date -u +%T)] $1: exit $2: $3"; }
have() { [ -x "$B/$1" ] && return 0; note "$1" - "skipped: TOOLS has no $1"; return 1; }
first() { tr '\n' ' ' < "$1" | cut -c1-"${2:-240}"; }

# 1. The version.
"$B/ferrata" --sequencer "$SEQ" lez-version > "$C/lez-version.txt" 2>&1
note "ferrata lez-version" $? "$(first "$C/lez-version.txt")"

# 2. The monitor: the stand-in instance crown-driver initialised (the attestation program's account and the instance id).
if have attest-monitor; then
  if [ -n "$SA" ] && [ -f "$SA" ]; then
    PROG="$(jq -r .attestation.account "$SA")"; INST="$(jq -r .instance.id "$SA")"
    "$B/attest-monitor" state --state "lez:$SEQ" --program "$PROG" --instance "$INST" > "$C/monitor-state.json" 2> "$C/monitor-state.err"
    note "attest-monitor state" $? "program $PROG instance $INST: $(first "$C/monitor-state.json" 200) $(first "$C/monitor-state.err" 200)"
  else
    note "attest-monitor state" - "skipped: no session record (the round trip stopped before crown-a)"
  fi
fi

# 3. The relayer's LEZ side: one round with --sequencer (a fresh state and LEZ wallet; the user's seed is the relayer's
# LEZ identity here, as nothing it sends on LEZ in this round needs its own account).
if [ -n "$VAULT" ] && [ -n "$BRIDGE" ] && [ -n "$FROM" ]; then
  "$B/ferrata-relayer" --eth-rpc "$RPC" --vault "$VAULT" --chain-id "$CHAIN" --unlocked "$RELAYER" --from-block "$FROM" \
    --state "$W/relayer-lez" --sequencer "$SEQ" --seed "$U/seed.txt" --lez-wallet "$W/relayer-lez-wallet" \
    --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
    run --inbox "$W/relayer-lez-inbox" --poll-secs 1 --rounds 1 > "$C/relayer-lez.jsonl" 2> "$C/relayer-lez.err"
  note "ferrata-relayer --sequencer" $? "$(first "$C/relayer-lez.jsonl" 300) $(tail -n 3 "$C/relayer-lez.err" | tr '\n' ' ' | cut -c1-200)"
else
  note "ferrata-relayer --sequencer" - "skipped: no vault or bridge program yet"
fi

# 4. The chain service and the bridge module's calls through it.
if have seqnet-chain && [ -n "$VAULT" ] && [ -n "$BRIDGE" ] && [ -n "$MOCK" ] && [ -n "$REL_ID" ]; then
  PORT=18700; mkdir -p "$W/chain-inbox"
  RISC0_DEV_MODE=1 "$B/seqnet-chain" --listen "127.0.0.1:$PORT" --eth-rpc "$RPC" --chain-id "$CHAIN" --vault "$VAULT" \
    --from-block "$FROM" --keystore "$U/keystore/depositor" --password-file "$U/eth.pass" --sequencer "$SEQ" \
    --seed "$U/seed.txt" --lez-wallet "$W/chain-lez-wallet" --lez-password-file "$U/lez.pass" --bridge-account "$BRIDGE" \
    --bridge-program "$B/ferrata_bridge.bin" --relayer-bin "$B/ferrata-relayer" --relayer "$RELAYER" \
    --relayer-state "$W/chain-relayer" --relayer-inbox "$W/chain-inbox" --mock "$MOCK" --prover "$DEPLOYER" \
    --release-image-id "$REL_ID" --log "$C/chain-calls.jsonl" --proofs dev > "$C/seqnet-chain.log" 2>&1 &
  CHAIN_PID=$!
  up=0; for _ in $(seq 60); do
    curl -fsS -m 2 -d '{"method":"module.info","params":{}}' "http://127.0.0.1:$PORT/" > /dev/null 2>&1 && { up=1; break; }
    kill -0 "$CHAIN_PID" 2>/dev/null || break; sleep 1
  done
  if [ "$up" = 1 ]; then
    note "seqnet-chain" 0 "up: $(head -n 1 "$C/seqnet-chain.log" | cut -c1-200)"
    if have bridge-module-call; then
      printf '%s\n' "{\"method\": \"open\", \"params\": {\"chain\": \"http://127.0.0.1:$PORT/\"}}" \
        '{"method": "info", "params": {}}' '{"method": "scan", "params": {}}' '{"method": "registry", "params": {}}' \
        > "$C/module-calls.jsonl"
      RISC0_DEV_MODE=1 "$B/bridge-module-call" wallet "$C/module-calls.jsonl" > "$C/module-replies.jsonl" 2> "$C/module.err" &
      MODULE_PID=$!; wait "$MODULE_PID"; rc=$?; MODULE_PID=""; oks="$(grep -c '"ok":true' "$C/module-replies.jsonl" 2>/dev/null || true)"
      note "bridge module (calls through seqnet-chain)" "$rc" "$oks of 4 replies ok: $(first "$C/module-replies.jsonl" 300)"
    fi
  else
    note "seqnet-chain" 1 "did not come up: $(tail -n 5 "$C/seqnet-chain.log" | tr '\n' ' ' | cut -c1-300)"
  fi
  curl -fsS -m 5 -d '{"method":"module.stop","params":{}}' "http://127.0.0.1:$PORT/" > /dev/null 2>&1 || true
  sleep 1
else
  note "seqnet-chain" - "skipped: TOOLS has no seqnet-chain, or the round trip stopped before the vault and its mock"
fi
exit 0
