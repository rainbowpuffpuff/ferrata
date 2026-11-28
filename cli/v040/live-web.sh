#!/usr/bin/env bash
# The web clients in a browser against LEZ v0.4.0's own standalone sequencer (cli/v040/seq040.sh: sequencer_service
# with its `standalone` feature, from a v0.4.0 bundle), on 127.0.0.1 only:
#   1. deploy/testnet/web/wallet/test/live040.mjs: the web wallet's v0.4.0 codec and the page's network layer send
#      three public transfers (LEZ's published local test account to accounts /0 and /1 of the all-`abandon` phrase),
#      each read back by its receipt and block                                                    -> OUT/run/
#   2. scripts/lez-read.py --lez-version auto: the head and each transfer's block, decoded as v0.4.0  -> OUT/run/
#   3. deploy/testnet/web/explorer/test/browser040.py --sequencer: the explorer in headless Chromium reading the live
#      sequencer: home activity, the first transfer's block and receipt, its transaction page, the version -> OUT/explorer/
#   4. deploy/testnet/web/wallet/test/v040_page.py --sequencer: the wallet page in headless Chromium: import (the
#      `legal winner` phrase, its /0 first paid 10 LGO), receive code, a send of 2.5 LGO the sequencer applies (its
#      receipt, block and the recipient's balance read back), lock and unlock                       -> OUT/page/
# The genesis block is kept too (OUT/run/blocks/block-1.json: deploy/testnet/web/explorer/test/decode040.test.mjs reads
# LEZ's genesis allocations from it).
# Light (no build: the bundle's binaries; nothing here proves; the sequencer verifies). The sequencer is stopped at the
# end, and the records' machine paths are scrubbed (scripts/scrub_records.py). Exit 0 when every step passed.
#
#   cli/v040/live-web.sh BUNDLE OUT [PORT]      BUNDLE: a LEZ v0.4.0 bundle (checkpoint/attestor/zone-bundle.sh v0.4.0)
set -uo pipefail
# Everything here is 127.0.0.1: no proxy from the environment for curl, lez-read, node or the browsers' servers (review
# round 3: curl's genesis block and lez-read's reads went to http_proxy's host). test_loopback_only.py runs these lines.
# no-proxy {
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
# } no-proxy
BUNDLE="$(realpath -e "${1:?usage: $0 BUNDLE OUT [PORT]}")"; OUT="$(realpath -m "${2:?usage: $0 BUNDLE OUT [PORT]}")"
PORT="${3:-19490}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
SEQD="${LIVE_SEQ_DIR:-$REPO/.scratch/seq040-web}"
rm -rf "$OUT"; mkdir -p "$OUT/run" "$OUT/logs"
log() { echo "[$(date -u +%H:%M:%SZ)] $*" | tee -a "$OUT/logs/live-web.log"; }
trap 'bash "$REPO/cli/v040/seq040.sh" stop "$SEQD" > /dev/null 2>&1' EXIT
cd "$REPO"
log "bundle $(sha256sum "$BUNDLE" | cut -c1-16)…; the sequencer: cli/v040/seq040.sh start (port $PORT)"
URL="$(bash cli/v040/seq040.sh start "$SEQD" "$BUNDLE" "$PORT" 2> "$OUT/logs/seq040.err")" \
  || { cat "$OUT/logs/seq040.err"; log "STOP: the sequencer did not start"; exit 1; }
rpc() { curl -s -m 10 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "$URL"; }
log "sequencer up at $URL: $(rpc getSequencerStatus); its binary $(sha256sum "$SEQD/bundle/bin/sequencer_service_standalone" | cut -c1-16)…"
declare -A RC
log "1. live040.mjs (the wallet's codec and net.js: three transfers)"
node deploy/testnet/web/wallet/test/live040.mjs "$URL" "$OUT/run/wallet.json" > "$OUT/logs/live040.out" 2>&1; RC[live040]=$?
log "live040.mjs: exit ${RC[live040]}"
python3 -I - "$OUT/run" "$(rpc getLastBlockId | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["result"])')" <<'PY'
import json, os, sys
run, h = sys.argv[1], int(sys.argv[2])
p = f"{run}/wallet.json"
w = json.load(open(p)) if os.path.exists(p) else {}
os.makedirs(f"{run}/blocks", exist_ok=True)
for s in w.get("sends", []):
    open(f"{run}/blocks/block-{s['block']}.json", "w").write(json.dumps(s.pop("block_b64")))
json.dump(w, open(p, "w"), indent=1)
json.dump({"ok": bool(w.get("ok")), "last_height": h, "lez": "v0.4.0 a255b42c (standalone sequencer_service, a v0.4.0 bundle)",
           "wallet_ok": w.get("ok"), "sends": [{k: s[k] for k in ("hash", "nonce", "amount", "block", "receipt")} for s in w.get("sends", [])]},
          open(f"{run}/facts.json", "w"), indent=1)
PY
# The genesis block too (LEZ's genesis allocations, made by LEZ's own bridge program: the explorer's activity test).
rpc getBlock '[1]' | python3 -I -c 'import json,sys; json.dump(json.load(sys.stdin)["result"], open(sys.argv[1], "w"))' "$OUT/run/blocks/block-1.json" \
  || log "the genesis block could not be read"
log "2. lez-read"
RC[lezread]=0
for b in head $(python3 -I -c 'import json,sys; print(" ".join(str(s["block"]) for s in json.load(open(sys.argv[1])).get("sends", [])))' "$OUT/run/facts.json"); do
  if [ "$b" = head ]; then args=(head); name=lez-read-head; else args=(block "$b"); name="lez-read-block-$b"; fi
  python3 -I scripts/lez-read.py --lez "$URL" --json "${args[@]}" > "$OUT/run/$name.json" 2> "$OUT/logs/$name.err" || RC[lezread]=1
done
log "lez-read: exit ${RC[lezread]}"
log "3. the explorer in Chromium on the live sequencer (browser040.py --sequencer)"
python3 deploy/testnet/web/explorer/test/browser040.py --out "$OUT/explorer" --run "$OUT/run" --sequencer "$URL" \
  > "$OUT/logs/explorer.out" 2>&1; RC[explorer]=$?
log "browser040.py: exit ${RC[explorer]} ($(tail -n 1 "$OUT/logs/explorer.out"))"
log "4. the wallet page in Chromium on the live sequencer (v040_page.py --sequencer)"
python3 deploy/testnet/web/wallet/test/v040_page.py --out "$OUT/page" --sequencer "$URL" > "$OUT/logs/page.out" 2>&1; RC[page]=$?
log "v040_page.py: exit ${RC[page]} ($(tail -n 1 "$OUT/logs/page.out"))"
log "sequencer at block $(rpc getLastBlockId | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["result"])'); status $(rpc getSequencerStatus)"
bash cli/v040/seq040.sh stop "$SEQD" > /dev/null
# What the browsers leave that is no evidence: Chromium's shader cache (the page test's HOME) and the screenshots.
rm -rf "$OUT/page/.cache"; rm -f "$OUT"/explorer/*.png
tail -n 300 "$SEQD/sequencer.log" > "$OUT/logs/sequencer-tail.log"
cp "$SEQD/seq-config.json" "$OUT/logs/" 2>/dev/null
all=0; for k in live040 lezread explorer page; do [ "${RC[$k]}" = 0 ] || all=1; done
RC[scrub]=0
python3 -I scripts/scrub_records.py "$OUT" --map "$SEQD/=<seq>/" --map "$REPO/=" > "$OUT/logs/scrub.log" 2>&1 \
  || { cat "$OUT/logs/scrub.log"; log "the records still name a machine path (see logs/scrub.log)"; RC[scrub]=1; all=1; }
python3 -I -c 'import json,sys; print(json.dumps({"ok": sys.argv[1] == "0", "steps": {k: int(v) for k, v in (a.split("=") for a in sys.argv[2:])}}))' \
  "$all" "live040=${RC[live040]}" "lezread=${RC[lezread]}" "explorer=${RC[explorer]}" "page=${RC[page]}" "scrub=${RC[scrub]}" > "$OUT/summary.json"
log "done: $([ $all = 0 ] && echo ok || echo 'a step failed')"
exit $all
