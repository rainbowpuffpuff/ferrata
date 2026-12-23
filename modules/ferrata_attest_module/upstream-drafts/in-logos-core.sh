#!/usr/bin/env bash
# RFP-021 F.9: the draft `beacon_api_module.verify_checkpoint` inside a headless Logos Core. Logos's own module at
# upstream's newest commit (0.2.1) with the patch beside this script, built by its own flake (logos-module-builder at the
# module's lock), installed from its .lgx, loaded, and called with logosctl against public Sepolia beacon APIs. Reads
# only: nothing is sent to any chain.
#
#   in-logos-core.sh LOGOSCTL OUT     LOGOSCTL: a portable logosctl (logos-logoscore-cli's #ctl-bundle-dir);
#                                     OUT: a new folder (the .lgx, calls.jsonl, summary.json, logs)
# The checkpoint asked about is the one our instance on LEZ's public testnet was initialised from (EVIDENCE row 334).
# Exit 0: every call answered as expected below.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ctlbin="$(realpath "${1:?LOGOSCTL}")"; mkdir "${2:?OUT}"; out="$(realpath "$2")"
UPSTREAM="${UPSTREAM:-https://github.com/logos-co/logos-evm-beacon-api-module}"
REV="${REV:-5914fdbb}"
PATCH="$here/beacon_api_module-aca138e-verify-checkpoint.patch"
CHAIN=11155111
ROOT=0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f944
OTHER=0x7862f04d12dacaf6c3e6cba7226d80b3d9510945c6a06fdd2d2fd0ab1588f945 # its last digit changed: no such block
GVR=0xd8ea171f3c94aea21ebc42a1ed61052acf3f9209c00e4efbaaddac09ed9b8078   # Sepolia's genesis_validators_root
GVR_MAINNET=0x4b363db94e286120d76eb905340fdd4e54bfe9f06bf33ff6cf5ad27f511bfe95
say() { echo "[$(date -u +%FT%TZ)] $*" | tee -a "$out/log.txt"; }

# ---- the module, with the patch ----
git clone -q "$UPSTREAM" "$out/src"
git -C "$out/src" checkout -q "$REV"
git -C "$out/src" apply "$PATCH"
say "source: $UPSTREAM $(git -C "$out/src" rev-parse HEAD), the patch sha256 $(sha256sum "$PATCH" | cut -d' ' -f1)"
git -C "$out/src" add -A
git -C "$out/src" diff --cached --stat > "$out/patch-stat.txt"
nix build "git+file://$out/src#lgx" -o "$out/lgx" > "$out/build.log" 2>&1 || { say "the build failed"; tail -n 20 "$out/build.log"; exit 1; }
say "built: $(basename "$out"/lgx/*.lgx) sha256 $(sha256sum "$out"/lgx/*.lgx | cut -d' ' -f1)"

# ---- a headless Logos Core with this one module ----
sock="${LOGOS_TMPDIR:-$out/s}"; [ ${#sock} -le 62 ] || { echo "LOGOS_TMPDIR=$sock is longer than 62 bytes" >&2; exit 2; }
mkdir -p "$sock" "$out/home" "$out/session"
export TMPDIR="$sock" LOGOS_TMPDIR="$sock"
ctl() { HOME="$out/home" "$ctlbin" --config-dir "$out/session" "$@"; }
ctl daemon start --detach >> "$out/log.txt" 2>&1
trap 'ctl daemon stop >> "$out/log.txt" 2>&1 || true' EXIT
ctl install "$out"/lgx/*.lgx -y >> "$out/log.txt" 2>&1
ctl module load beacon_api_module >> "$out/log.txt" 2>&1
say "logosctl $(ctl --version 2>&1 | head -n 1): beacon_api_module installed from its .lgx and loaded"
call() { # NAME METHOD ARGS...: the reply, one line in calls.jsonl
  local name="$1" method="$2"; shift 2
  ctl --timeout 180000 call beacon_api_module "$method" "$@" --json < /dev/null > "$out/reply.txt" 2>> "$out/log.txt" || true
  python3 -I - "$name" "$method" "$out/reply.txt" "$out/calls.jsonl" "$@" <<'PY'
import json, sys, time
name, method, reply, calls, *args = sys.argv[1:]
text = open(reply).read()
try:
    r = json.loads(text)
    r = r.get("result", r)
    r = json.loads(r) if isinstance(r, str) else r
except ValueError:
    r = {"unparsed": text[:600]}
with open(calls, "a") as f:
    f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "name": name,
                        "call": f"beacon_api_module.{method}", "args": args, "reply": r}) + "\n")
PY
}
call defaults init_defaults
call providers-built-in list_providers "$CHAIN"
call built-in-providers-alone verify_checkpoint "$CHAIN" "$ROOT" "{\"genesis_validators_root\":\"$GVR\"}"
call add-publicnode add_provider "$CHAIN" '{"id":"publicnode","endpoint":"https://ethereum-sepolia-beacon-api.publicnode.com"}'
call add-ethpandaops add_provider "$CHAIN" '{"id":"ethpandaops","endpoint":"https://beacon.sepolia.ethpandaops.io"}'
call providers list_providers "$CHAIN"
call the-instance-checkpoint verify_checkpoint "$CHAIN" "$ROOT" "{\"genesis_validators_root\":\"$GVR\"}"
call another-root verify_checkpoint "$CHAIN" "$OTHER" "{\"genesis_validators_root\":\"$GVR\"}"
call another-chain verify_checkpoint "$CHAIN" "$ROOT" "{\"genesis_validators_root\":\"$GVR_MAINNET\"}"
ctl module list --json < /dev/null > "$out/modules-loaded.json" 2>> "$out/log.txt" || true
rm -f "$out/reply.txt"

python3 -I - "$out/calls.jsonl" "$out/summary.json" "$ROOT" <<'PY'
import json, sys
calls = {c["name"]: c for c in map(json.loads, open(sys.argv[1]))}
checks = []
# `ok` in a reply says that the call was answered, as in the module's other replies; the checkpoint passed only when
# `verdict` is "ok".
def check(what, ok, got): checks.append({"check": what, "ok": bool(ok), "got": got}); print("PASS" if ok else "FAIL", what, "|", json.dumps(got)[:300])
def brief(r): return {"verdict": r.get("verdict"), "ok": r.get("ok"), "agreeing": r.get("agreeing"), "needed": r.get("needed"), "slot": r.get("slot"),
                      "providers": [[p.get("id"), p.get("verdict"), p.get("counted"), p.get("slot")] for p in r.get("providers", [])]}
a = brief(calls["the-instance-checkpoint"]["reply"])
check("the instance's checkpoint: ok, three https providers of three operators agree and are counted, at slot 11,824,448",
      a["verdict"] == "ok" and a["ok"] is True and a["agreeing"] >= 3 and a["slot"] == 11824448
      and {p[0] for p in a["providers"] if p[1] == "agrees" and p[2]} >= {"publicnode", "ethpandaops"}, a)
b = brief(calls["built-in-providers-alone"]["reply"])
check("the module's built-in providers alone do not reach the quorum of three", b["ok"] is True and b["verdict"] == "failed" and b["agreeing"] < b["needed"], b)
c = brief(calls["another-root"]["reply"])
check("another root is refused", c["ok"] is True and c["verdict"] == "failed" and c["agreeing"] == 0, c)
d = brief(calls["another-chain"]["reply"])
check("the right root under another chain's genesis_validators_root is refused", d["ok"] is True and d["verdict"] == "failed" and d["agreeing"] == 0, d)
json.dump({"root": sys.argv[3], "checks": checks}, open(sys.argv[2], "w"), indent=1)
sys.exit(0 if all(x["ok"] for x in checks) else 1)
PY
say "done: every call as expected"
