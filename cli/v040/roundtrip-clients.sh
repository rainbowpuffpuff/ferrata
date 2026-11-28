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
# seqnet-chain logs every reply, module.session's bridge seed among them: kept out of the record, whatever its form. It
# writes in the work directory (never uploaded); only the scrubbed log is moved into the record, so a run cut short
# leaves no log there (review round 10). The seed file seqnet-chain is given is read first: its BIP-39 seed, bridge
# seed, kAuth and kView, and its words, are dropped in any of the forms below wherever they appear.
RAW="$W/chain-calls.raw.jsonl"; rm -f "$RAW"
# Fail closed: each line is read as JSON (any spelling of the key, escaped or not, is decoded) and every bridge_seed value
# at any depth becomes the placeholder (an iterative walk: no depth makes it fail); a line that cannot be read, scrubbed
# and written as JSON is replaced whole, whatever it holds, and so is one that still names a bridge seed anywhere once its
# bridge_seed fields are redacted (a string holding a serialized reply, at any level of escaping, in any letter case),
# or that repeats a seed value redacted anywhere in the log in any field (as given; as hex in any case, with or without
# 0x, with separators or not; as base64, base64url or base32; as a list of byte values or of 32-bit words, nested or
# not; as one number); a value is learnt under any spelling of the key, with everything nested under it;
# if Python fails, the log is removed.
# scripts/test_verify_lez040_clients.py runs this function on every form (reviews rounds 2 to 5).
SEED_LINE='{"note":"a line the seed scrub did not keep, not recorded"}'
scrub_bridge_seeds() {
  python3 -I -c '
import base64, hashlib, hmac, json, os, re, sys, unicodedata
path, placeholder = sys.argv[1], sys.argv[2]
seed_file = sys.argv[3] if len(sys.argv) > 3 else ""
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
phrase = ""
def words(text):
    return " ".join(re.findall(r"[a-z]+", text.lower()))
def strings(value):
    # Every string and key of a parsed line, decoded (JSON escapes such as \n are separators then).
    found, stack = [], [value]
    while stack:
        v = stack.pop()
        if isinstance(v, str):
            found.append(v)
        elif isinstance(v, dict):
            stack.extend(v.keys())
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return " ".join(reversed(found))
if seed_file:
    # What seqnet-chain derives from the seed file it is given, known before the log is read, whatever the log calls
    # it: the BIP-39 seed, the bridge seed (cli/src/seed.rs) and kAuth and kView (ferrata-bridge-core derive_keys); and
    # the words themselves (review round 10). A seed file that cannot be read fails the scrub: the log is removed.
    phrase = words(open(seed_file, encoding="utf-8").read())
    seed64 = hashlib.pbkdf2_hmac("sha512", unicodedata.normalize("NFKD", phrase).encode(), b"mnemonic", 2048, 64)
    bridge = hmac.new(seed64, b"ferrata/bridge-seed/v1", hashlib.sha256).digest()
    seeds.update([seed64, bridge] + [hmac.new(bridge, t, hashlib.sha256).digest() for t in (b"ferrata/auth/v1", b"ferrata/view/v1")])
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
        digits = re.findall(r"\d+", t)
        if digits and all(len(x) <= 3 and int(x) < 256 for x in digits):
            out.append(bytes(int(x) for x in digits))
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
    # true, false, null, a number below 2**64, an empty or very short value, or a redaction word hold no seed: kept, they
    # dropped every line with one (rounds 10 and 11).
    if value is None or isinstance(value, (bool, float)) or (isinstance(value, int) and abs(value) < 2 ** 64) or (
            isinstance(value, (str, list, dict)) and not value):
        return
    if isinstance(value, str) and (len(value.strip()) < 4 or value.strip().lower() in (
            "0x", "<redacted>", "redacted", "none", "null", "(not recorded)", "not recorded")):
        return
    raw.add(json.dumps(value, sort_keys=True))
    for b in as_bytes(value):
        if len(b) >= 8:
            seeds.add(b)
        elif b:
            short.add(b)
def inside_text(text):
    # A seed written inside a longer string: as hex (any case), as base64 or base64url (padded or not), or as a
    # bracketed list of byte values (nested or not). One of 16 bytes or more (the BIP-39 seed, the bridge seed, kAuth,
    # kView) also as hex with separators or 0x before each byte (a list of hex strings, a debug print), inside a base64
    # or base64url run at any offset, as base32, as its decimal bytes or 32-bit words in a row (bracketed or not), or as
    # one number. Shorter ones are not looked for in these looser forms: fields that only spell one when joined are
    # kept (reviews rounds 6 and 7).
    low = text.lower()
    for seed in seeds:
        b64 = base64.b64encode(seed).decode()
        if seed.hex() in low or b64.rstrip("=") in text or base64.urlsafe_b64encode(seed).decode().rstrip("=") in text:
            return True
    for m in re.finditer(r"\[[\[\]\d,\s]*\]", text):
        digits = re.findall(r"\d+", m.group(0))
        if digits and all(len(x) <= 3 and int(x) < 256 for x in digits) and any(
                seed in bytes(int(x) for x in digits) for seed in seeds):
            return True
    longer = [seed for seed in seeds if len(seed) >= 16]
    if not longer:
        return False
    bare = re.sub(r"[^0-9a-f]", "", low.replace("0x", ""))
    # Python reads no more than 4300 digits as a number (round 11: a long run failed the scrub); none is a byte or word.
    nums = [int(x) if len(x) <= 10 else -1 for x in re.findall(r"\d+", text)]
    # hex bytes of one or two digits between separators, as Rust prints them ({:x?}: [43, bf, a, 9])
    toks = bytes(int(t, 16) for t in re.findall(r"(?<![0-9a-z])(?:0x)?([0-9a-f]{1,2})(?![0-9a-z])", low))
    runs = []
    for m in re.finditer(r"[A-Za-z0-9+/_-]{16,}", text):
        for cut in range(4):
            u = m.group(0)[cut:]
            u = u[:-1] if len(u) % 4 == 1 else u
            for alt in (None, b"-_"):
                try:
                    runs.append(base64.b64decode(u + "=" * (-len(u) % 4), altchars=alt, validate=True))
                except Exception:
                    pass
    def in_a_row(want):
        return any(nums[i:i + len(want)] == want for i in range(len(nums) - len(want) + 1))
    for seed in longer:
        if seed.hex() in bare or seed in toks or any(seed in r for r in runs):
            return True
        if base64.b32encode(seed).decode().rstrip("=") in text.upper():
            return True
        if str(int.from_bytes(seed, "big")) in text or str(int.from_bytes(seed, "little")) in text:
            return True
        if in_a_row(list(seed)) or any(in_a_row([int.from_bytes(seed[i:i + 4], o) for i in range(0, len(seed), 4)])
                                       for o in ("little", "big") if len(seed) % 4 == 0):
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
            byte_values = list(v.values())
            if byte_values and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 256 for x in byte_values):
                spelt_by_keys = bytes(byte_values)
                if any(seed in spelt_by_keys for seed in seeds) or spelt_by_keys in short:
                    return True
            stack.extend(v.keys())
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return False
def learn(value):
    # Everything under a bridge seed key: the value as given and each string, byte list and key inside it.
    remember(value)
    stack = [value]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            for k, x in v.items():
                remember(k)
                stack.append(x)
        elif isinstance(v, list):
            remember(v)
            stack.extend(v)
        elif isinstance(v, str):
            remember(v)
def scrub(root):
    stack = [root]
    while stack:
        v = stack.pop()
        if isinstance(v, dict):
            for k in v:
                if re.fullmatch(r"bridge[\W_]*seed", k, re.I):  # any spelling: bridgeSeed, BRIDGE-SEED
                    if v[k] != "(not recorded)":  # a line already redacted names no seed
                        learn(v[k])
                    v[k] = "(not recorded)"
                elif isinstance(v[k], (dict, list)):
                    stack.append(v[k])
        elif isinstance(v, list):
            stack.extend(x for x in v if isinstance(x, (dict, list)))
    return root
out = []
# Lines end at \n only: JSON allows U+2028, U+2029 and U+0085 inside a string (round 13: splitlines cut such a line).
lines = open(path, encoding="utf-8", errors="surrogateescape").read().split("\n")
if lines and lines[-1] == "":
    lines.pop()
for line in lines:
    try:
        value = scrub(json.loads(line))
        out.append((json.dumps(value, separators=(",", ":"), ensure_ascii=False), value))
    except Exception:  # not JSON, or too deep to read or write as JSON: not kept
        out.append((None if line.strip() else line, None))
# A second pass, once every redacted seed is known: a line naming a seed, or repeating one, is not kept.
def kept(text, value):
    if text is None:
        return placeholder
    if text and (names_a_seed(text) or (value is not None and repeats_a_seed(value)) or inside_text(text)
                 or (phrase and (phrase in words(text) or (value is not None and phrase in words(strings(value)))))):
        return placeholder
    return text
out = [kept(t, v) for t, v in out]
tmp = path + ".scrub"
with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
    # A lone surrogate is written as its JSON escape (it can only sit inside a string), after the checks above ran on
    # the line as read (rounds 12 and 13: it failed the write; escaping the whole line first hid a seed from them).
    f.write("".join(l.encode("utf-8", "backslashreplace").decode("utf-8") + "\n" for l in out))
os.replace(tmp, path)
' "$1" "$SEED_LINE" ${2:+"$2"} || rm -f "$1" "$1.scrub"
}
cleanup() {
  for p in $MODULE_PID $CHAIN_PID; do kill "$p" 2>/dev/null; done
  for p in $MODULE_PID $CHAIN_PID; do
    for _ in $(seq 20); do kill -0 "$p" 2>/dev/null || break; sleep 0.25; done
    kill -9 "$p" 2>/dev/null; wait "$p" 2>/dev/null
  done
  if [ -f "$RAW" ]; then
    scrub_bridge_seeds "$RAW" "$U/seed.txt" || rm -f "$RAW"
    [ -f "$RAW" ] && mv -f "$RAW" "$C/chain-calls.jsonl"
  fi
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
    --release-image-id "$REL_ID" --log "$RAW" --proofs dev > "$C/seqnet-chain.log" 2>&1 &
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
