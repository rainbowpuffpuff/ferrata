#!/usr/bin/env bash
# The clients' LEZ-version matrix (cli/v040/version-matrix.py) against real sequencers of both generations as well as
# its stand-ins: LEZ v0.4.0's own standalone sequencer (cli/v040/seq040.sh, from a v0.4.0 bundle) and a LEZ v0.4.0-rc3
# zone (that bundle's sequencer_service on its Logos Blockchain node, dev-mode leader proofs, started by
# lez/live/run.sh with the matrix as its hook). Real networks get version and read probes only; the signing commands
# run against the stand-ins. Everything on 127.0.0.1.
#
#   cli/v040/version-matrix-live.sh OUT V040_BUNDLE RC3_BUNDLE [--bin TAG=DIR]...
#       OUT          the record's directory (matrix.json, matrix.md, logs/; machine paths scrubbed)
#       V040_BUNDLE  checkpoint/attestor/zone-bundle.sh v0.4.0's bundle
#       RC3_BUNDLE   a LEZ v0.4.0-rc3 bundle with bin/sequencer_service, bin/r0vm, node/logos-blockchain-node,
#                    program/ferrata_lez.bin and lez-config/lez-tag.txt (lez/crown/build.sh's)
#       --bin        passed to version-matrix.py: the Rust binaries of a build (TAG v0.4.0-rc1, v0.4.0-rc3, v0.4.0
#                    or v0.4.1)
set -uo pipefail
OUT="$(realpath -m "${1:?usage: $0 OUT V040_BUNDLE RC3_BUNDLE [--bin TAG=DIR]...}")"
B040="$(realpath -e "${2:?V040_BUNDLE}")"; BRC3="$(realpath -e "${3:?RC3_BUNDLE}")"; shift 3
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
S040="${MATRIX_SEQ040_DIR:-$REPO/.scratch/matrix-seq040}"; T="${MATRIX_RC3_TMP:-$REPO/.scratch/matrix-rc3}"
rm -rf "$OUT"; mkdir -p "$OUT/logs"
log() { echo "[$(date -u +%H:%M:%SZ)] $*" | tee -a "$OUT/logs/matrix-live.log"; }
trap 'bash "$REPO/cli/v040/seq040.sh" stop "$S040" > /dev/null 2>&1' EXIT
cd "$REPO"
URL040="$(bash cli/v040/seq040.sh start "$S040" "$B040" 19496 2> "$OUT/logs/seq040.err")" || { cat "$OUT/logs/seq040.err"; log "STOP: no v0.4.0 sequencer"; exit 1; }
log "LEZ v0.4.0 sequencer at $URL040 ($(sha256sum "$S040/bundle/bin/sequencer_service_standalone" | cut -c1-16)…)"

# The rc3 zone: the bundle's binaries where lez/live/run.sh looks for them.
mkdir -p "$T/bundle" "$T/bin" "$T/bedrock/.resolved-host"
[ -f "$T/bundle/SHA256SUMS" ] || zstd -q -d -c "$BRC3" | tar -C "$T/bundle" -xf -
( cd "$T/bundle" && sha256sum -c --quiet SHA256SUMS ) || { log "STOP: the rc3 bundle's SHA256SUMS do not hold"; exit 1; }
case "$(cat "$T/bundle/lez-config/lez-tag.txt")" in "v0.4.0-rc3 bafd07be"*) ;; *) log "STOP: the rc3 bundle is not LEZ v0.4.0-rc3"; exit 1 ;; esac
install -m 755 "$T/bundle/bin/sequencer_service" "$T/bin/sequencer_service"
install -m 755 "$T/bundle/node/logos-blockchain-node" "$T/bedrock/.resolved-host/logos-blockchain-node"
chmod +x "$T/bundle/bin/r0vm"
log "LEZ v0.4.0-rc3 zone: sequencer_service $(sha256sum "$T/bin/sequencer_service" | cut -c1-16)…, node $(sha256sum "$T/bedrock/.resolved-host/logos-blockchain-node" | cut -c1-16)…"
args=(); for a in "$@"; do args+=("$a"); done
cat > "$T/hook.sh" <<EOF
#!/usr/bin/env bash
# lez/live/run.sh's hook: the matrix while the rc3 zone runs (ZONE_RPC).
curl -s -m 5 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getSequencerStatus","params":[]}' "\$ZONE_RPC" > "$OUT/logs/rc3-status.json"
curl -s -m 5 -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"getLastBlockId","params":[]}' "\$ZONE_RPC" > "$OUT/logs/rc3-head.json"
cd "$REPO" && python3 -I cli/v040/version-matrix.py --out "$OUT" --rc3-url "\$ZONE_RPC" --v040-url "$URL040" $(printf '%q ' "${args[@]}")
EOF
log "the matrix, as the rc3 zone's hook (lez/live/run.sh run, LEZ_TAG=v0.4.0-rc3, a Logos Blockchain node)"
PATH="$T/bundle/bin:$PATH" RISC0_SERVER_PATH="$T/bundle/bin/r0vm" XDG_CACHE_HOME="$T/bundle/xdg-cache" LEZ_TAG=v0.4.0-rc3 \
  FERRATA_LIVE_TMP="$T" FERRATA_LIVE_BEDROCK=node FERRATA_LIVE_PHASES=hook FERRATA_LIVE_HOOK="$T/hook.sh" \
  FERRATA_LIVE_OUT="$OUT/rc3-zone" FERRATA_PROGRAM_BIN="$T/bundle/program/ferrata_lez.bin" \
  FERRATA_SCRIPTED_BIN="$T/bundle/program/ferrata_lez.bin" nice -n 10 bash lez/live/run.sh run > "$OUT/logs/rc3-zone.log" 2>&1
rc=$?
log "lez/live/run.sh: exit $rc; the matrix: $(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["summary"])' "$OUT/matrix.json" 2>/dev/null || echo 'not written')"
bash cli/v040/seq040.sh stop "$S040" > /dev/null
rm -rf "$OUT/scratch"
python3 -I scripts/scrub_records.py "$OUT" --map "$S040/=<seq040>/" --map "$T/=<rc3>/" --map "$REPO/=" > "$OUT/logs/scrub.log" 2>&1 \
  || { cat "$OUT/logs/scrub.log"; log "the records still name a machine path"; rc=1; }
fail="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["summary"]["fail"])' "$OUT/matrix.json" 2>/dev/null || echo x)"
[ "$rc" = 0 ] && [ "$fail" = 0 ] && log "done: ok" && exit 0
log "done: a step failed (run.sh $rc, matrix failures $fail)"; exit 1
