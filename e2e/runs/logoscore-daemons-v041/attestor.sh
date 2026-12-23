#!/usr/bin/env bash
# RFP-022 Usability #3's acceptance run, the attestor: ferrata_attestor_module in one headless Logos Core (logosctl) that
# also runs lez_core, beside a local LEZ v0.4.1 zone with its own Logos Blockchain node (zone.sh). The attestor reaches
# LEZ only through lez_core (the operator's LEZ node: a follower of the zone's channel that lez_core starts inside Logos
# Core) and the Logos Blockchain node over its HTTP API (no Logos module serves inscriptions and their finality: ADR
# 0075). Nothing is sent to any network; no Ethereum here.
#   F  certify        seq0's channel key (the one key the zone's channel accredits: n = 1, t(1) = 1) certifies the
#                     module's attestation key for the deployment of the module's base input (the node's final blocks,
#                     stand-in bridge values, nMin 1, tMin 1: devnet set-up, as attestor/zone-attest.sh)
#   G  attest         the module's loop (lez lez_core, node over HTTP) signs rising final tips; its rounds' records name
#                     lezVia lez_core and keep lez_core's answers; its status counts the lez_core calls
#   H  collect        t of n attestations of the newest signed tip into a checkpoint_b input over the node's final blocks
#                     up to that tip (the module's collect: the rule run natively); an attestation of an older tip is
#                     dropped and the input refused
#   I  rule (B) guest the v0.4.0 post-F-1 checkpoint_b guest (checkpoint_b_lez040, kept on v0.4.1 by ADR 0067) in r0vm
#                     3.1.0's executor (ferrata-e2e exec: no proof): its journal equals the native one
#   J  stop           the loop's stop replies at once and the loop ends; lez_core's sequencer and the daemon stop
#   K  connections    the module host processes' sockets, their child processes' included (the attestor reads the
#                     Logos Blockchain node with curl), sampled every 0.2 s (sockets.py --children): the attestor's open
#                     no connection to a LEZ port, only to the Logos Blockchain node's API
# Every step is a line of OUT/run/steps.tsv; the first failure stops the run.
#
#   e2e/runs/logoscore-daemons-v041/attestor.sh OUT WORK
#
# Environment: LOGOSCTL, LEZ_LGX (lez_core's .lgx directory), ATTESTOR_LGX (build-attestor-v041.sh's
# lgx-ferrata_attestor_module directory), TOOLS (ferrata-e2e and checkpoint_b.bin, as run.sh's), BUNDLE (a LEZ v0.4.1
# bundle; its bin/r0vm is r0vm 3.1.0), KEYS (a directory only this user reads: the attestation key made here), SOCKETS
# (a short directory: Logos Core's sockets). The channel key is the zone's own (zone.sh's seq0, made by
# `sequencer_service setup`), given to the module's `certify` as a file path, as attestor/zone-attest.sh gives it.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
OUT="$(realpath -m "${1:?usage: attestor.sh OUT WORK}")"; WORK="$(realpath -m "${2:?usage: attestor.sh OUT WORK}")"
for v in LOGOSCTL LEZ_LGX ATTESTOR_LGX TOOLS BUNDLE KEYS SOCKETS; do
  [ -n "${!v:-}" ] || { echo "attestor.sh: $v is not set" >&2; exit 2; }
done
NODE_API=19640; SEQ_RPC=19641; FOL_RPC=19642; GOSSIP0=19647; GOSSIPF=19649; METRICSF=19650
CHANNEL=0101010101010101010101010101010101010101010101010101010101010101
FUND=2e03b2eff5a45478e7e79668d2a146cf2c5c7925bce927f2b1c67f2ab4fc0d26   # the zone's funding public key (zone.sh)
# The checkpoint's prover (the post-F-1 input's last 20 bytes, the journal's word 17): a stand-in address, nobody's.
PROVER=0x7e57000000000000000000000000000000000041
case "$OUT/" in "$REPO/e2e/runs/"?*) ;; *) echo "attestor.sh: OUT must be under $REPO/e2e/runs/" >&2; exit 2;; esac
[ -e "$OUT/run" ] && { echo "attestor.sh: $OUT/run exists" >&2; exit 2; }
R="$OUT/run"; L="$R/core"; A="$R/attestor"
mkdir -p "$L" "$A" "$WORK" "$SOCKETS" "$KEYS"; chmod 700 "$KEYS"
STEPS="$R/steps.tsv"; : > "$STEPS"
say() { echo "[attestor $(date -u +%T)] $*"; }
begin() { CURRENT="$1"; STEP_T0=$(date +%s); say "== $1"; }
ok() { printf '%s\tok\t%s\t%s\n' "$CURRENT" "$(( $(date +%s) - STEP_T0 ))" "${1:-}" >> "$STEPS"; say "ok: $CURRENT${1:+: $1}"; }
die() { printf '%s\tFAILED\t%s\t%s\n' "$CURRENT" "$(( $(date +%s) - STEP_T0 ))" "$*" >> "$STEPS"; say "STOP in \"$CURRENT\": $*" >&2; exit 1; }

S="$WORK/core"
ctl() { TMPDIR="$SOCKETS" "$LOGOSCTL" --config-dir "$S" "$@"; }
# c MODULE METHOD ARGS...: one call through Logos Core, recorded in calls.jsonl; LAST holds its result. Requests travel
# as @FILE (the file's text), keys only as file paths inside them.
c() {
  local m="$1" f="$2" out rc; shift 2
  out="$(ctl --timeout 900000 call "$m" "$f" "$@" --json < /dev/null 2>&1)"; rc=$?
  jq -c -n --args '$ARGS.positional' -- "$@" > "$WORK/.args" 2>/dev/null || echo '[]' > "$WORK/.args"
  jq -c -n --arg m "$m" --arg f "$f" --slurpfile a "$WORK/.args" --arg o "$out" --argjson rc "$rc" --arg t "$(date -u +%T)" \
    '{t: $t, module: $m, method: $f, args: $a[0], exit: $rc,
      reply: ($o | fromjson? // $o | if type == "object" and (.result | type) == "string" then .result |= (fromjson? // .) else . end)}' \
    >> "$L/calls.jsonl"
  LAST=$(jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else (.result // .) end' <<< "$out" 2>/dev/null || echo "$out")
  echo "[core $(date -u +%T)] $m.$f -> exit $rc: ${LAST:0:300}"
  return $rc
}
# q NAME JSON: a request file for `c ... @FILE`.
q() { printf '%s' "$2" > "$WORK/req-$1.json"; echo "@$WORK/req-$1.json"; }
lez() { ctl --timeout 60000 call lez_core "$@" --json < /dev/null 2>/dev/null | jq -r 'if (.result | type) == "string" then .result else (.result | tostring) end'; }
srpc() { curl -fsS -m 10 -H 'content-type: application/json' -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" "http://127.0.0.1:$SEQ_RPC"; }
# att_status: the module's loop status (without its history) in ST.
att_status() {
  ST="$(ctl --timeout 60000 call ferrata_attestor_module status --json < /dev/null 2>/dev/null \
    | jq -c 'if (.result | type) == "string" then (.result | fromjson? // .result) else .result end' 2>/dev/null)"
  [ -n "$ST" ] && [ "$ST" != null ]
}

SOCK_PID=""
finish() {
  local rc=$?
  set +e
  if [ -d "$S" ]; then
    ctl --timeout 120000 call ferrata_attestor_module stop --json < /dev/null > "$L/final-attestor-stop.json" 2>&1
    for _ in $(seq 1 120); do att_status && [ "$(jq -r .running <<< "$ST")" = false ] && break; sleep 1; done
    jq -c 'del(.history)' <<< "$ST" > "$L/final-status.json" 2>/dev/null
    ctl --timeout 120000 call lez_core stop_sequencer --json < /dev/null > "$L/final-stop_sequencer.json" 2>&1
    ctl daemon stop >> "$L/daemon.txt" 2>&1
    ls "$S"/logs/*.log > /dev/null 2>&1 && tail -n 2000 "$S"/logs/*.log > "$L/core-logs-tail.txt" 2>/dev/null
  fi
  [ -n "$SOCK_PID" ] && { kill -TERM "$SOCK_PID" 2>/dev/null; wait "$SOCK_PID" 2>/dev/null; }
  [ -d "$WORK/attestor/work" ] && cp "$WORK/attestor/work/attestor.log" "$A/attestor.log" 2>/dev/null
  bash "$HERE/zone.sh" stop "$WORK/zone" >> "$R/zone.txt" 2>&1
  # Nothing secret in the records: no key file's bytes (checked as hex, the form a record could hold them in).
  for f in "$KEYS/$KEYNAME" "$WORK/zone/seq0/channel_signing_key"; do
    [ -s "$f" ] || continue
    if grep -r -q -F "$(od -An -tx1 -v "$f" | tr -d ' \n')" "$OUT" 2>/dev/null; then echo "attestor.sh: a key of $f is in the records" >&2; rc=1; fi
  done
  exit $rc
}

# ---- the zone ---------------------------------------------------------------------------------------------------------
KEYNAME="attestation-$(basename "$OUT").key"
[ -e "$KEYS/$KEYNAME" ] && { echo "attestor.sh: $KEYS/$KEYNAME exists" >&2; exit 2; }
BUNDLE="$BUNDLE" bash "$HERE/zone.sh" start "$WORK/zone" > "$R/zone.txt" 2>&1 || { tail -n 20 "$R/zone.txt"; bash "$HERE/zone.sh" stop "$WORK/zone"; exit 1; }
# The node's slot once the zone is up, less 2,000 (over two hours at this zone's slot length): every Bedrock read below
# starts there (`slot_from`), before the channel's first inscription, not at slot 0. The zone's node starts at its
# deployment's wall-clock slot, above 3,100,000: from slot 0 each read was 6,250 requests and five minutes (run 1).
SLOT_FROM="$(curl -fsS -m 10 "http://127.0.0.1:$NODE_API/cryptarchia/info" | jq -r '.cryptarchia_info.slot')"
[[ "$SLOT_FROM" =~ ^[0-9]+$ ]] || { echo "attestor.sh: the node's slot: $SLOT_FROM" >&2; bash "$HERE/zone.sh" stop "$WORK/zone"; exit 1; }
SLOT_FROM=$(( SLOT_FROM > 2000 ? SLOT_FROM - 2000 : 0 ))
trap finish EXIT
say "the zone: $(tail -n 1 "$R/zone.txt" | cut -c1-300)"

# ---- Logos Core with lez_core and ferrata_attestor_module ----------------------------------------------------------------
begin "Logos Core: lez_core, ferrata_attestor_module"
rm -rf "$S" "$S.home"; mkdir -p "$S.home"
env -u RISC0_DEV_MODE TMPDIR="$SOCKETS" HOME="$S.home" nice -n 15 "$LOGOSCTL" --config-dir "$S" \
  daemon start --detach > "$L/daemon.txt" 2>&1 || die "logosctl daemon start"
for _ in $(seq 1 180); do [ -s "$S/client/auto.json" ] && break; sleep 1; done
[ -s "$S/client/auto.json" ] || die "the daemon wrote no client token in 180 s"
for d in "$LEZ_LGX" "$ATTESTOR_LGX"; do
  ctl install "$d"/*.lgx -y >> "$L/install.txt" 2>&1 || die "install $d"
done
for m in lez_core ferrata_attestor_module; do
  ctl module load "$m" >> "$L/install.txt" 2>&1 || die "module load $m"
done
ctl module list --json > "$L/modules-loaded.json" 2>&1
python3 -I "$HERE/sockets.py" --out "$L/sockets.jsonl" --children --path-prefix "$WORK/" \
  attestor=ferrata_attestor_module lez_core=lez_core & SOCK_PID=$!
c ferrata_attestor_module version || die "version"
jq -e '.ferrata_attestor.version and (.methods | index("start")) and .lez_layout == "v0.4.0"' <<< "$LAST" > /dev/null \
  || die "the module's version reply (a build reading v0.4.x blocks: lez_layout v0.4.0): $LAST"
{ "$LOGOSCTL" --version 2>&1 | head -n 1
  for d in "$LEZ_LGX" "$ATTESTOR_LGX"; do
    for f in "$d"/*.lgx; do printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "$(basename "$f")"; done
  done
  for f in "$TOOLS/ferrata-e2e" "$TOOLS/checkpoint_b.bin" "$BUNDLE/bin/r0vm"; do printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "$f"; done
  for f in "$HERE/attestor.sh" "$HERE/zone.sh" "$HERE/sockets.py" "$HERE/build-attestor-v041.sh"; do
    printf '%s  %s\n' "$(sha256sum < "$f" | cut -c1-64)" "${f#"$REPO"/}"
  done
  echo "ferrata_attestor_module version: $LAST"
  echo "repository: $(git -C "$REPO" rev-parse HEAD) ($(git -C "$REPO" status --porcelain --untracked-files=no | wc -l) modified tracked files)"
} > "$R/versions.txt"
ok "$(jq -c '[.[]? | .name? // empty]' "$L/modules-loaded.json" 2>/dev/null | cut -c1-200); ferrata_attestor $(jq -r .ferrata_attestor.version <<< "$LAST") from commit $(jq -r '.ferrata_attestor.commit // "?"' <<< "$LAST" | cut -c1-12), LEZ layout $(jq -r .lez_layout <<< "$LAST")"

# ---- lez_core: the operator's LEZ node, a follower of the zone's channel (as run.sh) ---------------------------------
begin "lez_core: the operator's LEZ node (a follower of the channel)"
python3 -I - "$WORK/zone/seq0.json" "$WORK/fol.json" "$GOSSIPF" "$METRICSF" "$GOSSIP0" <<'PY'
import json, sys
src, dst, gossip, metrics, peer = sys.argv[1:6]
c = json.load(open(src))
c["gossip"] = {"listen_addr": f"/ip4/127.0.0.1/udp/{gossip}/quic-v1", "bootstrap_peers": [f"/ip4/127.0.0.1/udp/{peer}/quic-v1"]}
c["metrics_listen_address"] = f"127.0.0.1:{metrics}"
json.dump(c, open(dst, "w"), indent=2)
PY
rm -rf "$WORK/fol"
jq -c -n --arg c "$WORK/fol.json" --arg f "$FUND" '{config: $c, funding_public_key: $f}' > "$WORK/setup-args.json"
c lez_core setup_sequencer "$WORK/fol" "@$WORK/setup-args.json" || die "setup_sequencer"
jq -c -n --arg u "http://127.0.0.1:$NODE_API" --arg ch "$CHANNEL" --arg r "127.0.0.1:$FOL_RPC" --arg m "127.0.0.1:$METRICSF" \
  '{bedrock_node_url: $u, channel_id: $ch, rpc_listen_address: $r, metrics_listen_address: $m}' > "$WORK/start-args.json"
c lez_core init_logger info
c lez_core start_sequencer "$WORK/fol" "@$WORK/start-args.json" || die "start_sequencer"
for i in $(seq 1 120); do
  st="$(lez getStatus)"; tip="$(lez getLastFinalizedBlockId)"
  h0="$(srpc getLastBlockId | jq -r .result)"
  [ "$(jq -r .state <<< "$st" 2>/dev/null)" = Online ] && [[ "$tip" =~ ^[0-9]+$ ]] && [[ "$h0" =~ ^[0-9]+$ ]] && [ $(( h0 - tip )) -le 2 ] && break
  sleep 5
done
[[ "$tip" =~ ^[0-9]+$ ]] && [[ "$h0" =~ ^[0-9]+$ ]] && [ $(( h0 - tip )) -le 2 ] || die "the follower did not catch up: getStatus $st, its tip $tip, the zone's $h0"
ok "getStatus $(jq -c . <<< "$st" | cut -c1-200); its tip $tip, the producing sequencer's $h0"

# ---- F: the deployment, the key, the certificate -----------------------------------------------------------------------
begin "F: the module certifies an attestation key under seq0's channel key for the base's deployment"
NODE="http://127.0.0.1:$NODE_API"
# The node's fork digest (a Logos Blockchain 0.3.5-rc.1 or later node's GET /chain/fork): its transactions carry it, and
# the rule's v0.4.0 build requires it as the configuration's bedrockGenesisId (the module's base: fork_digest; run 1
# gave base the deployment settings' hash, and collect's native run refused the input: WrongForkDigest).
curl -fsS -m 10 -o "$A/chain-fork.json" "$NODE/chain/fork" || die "GET /chain/fork"
DIGEST="$(jq -r .fork_digest "$A/chain-fork.json" | sed 's/^0x//' | tr 'A-F' 'a-f')"
[[ "$DIGEST" =~ ^[0-9a-f]{64}$ ]] || die "/chain/fork: $(cat "$A/chain-fork.json")"
# The node's final tier (Bedrock's alone) until it holds a few inscribed blocks: the base needs a parent and a span.
for i in $(seq 1 90); do
  rm -rf "$WORK/answers-0"
  c ferrata_attestor_module tier "$(q tier0 "$(jq -c -n --arg n "$NODE" --arg s "$WORK/answers-0" --argjson f "$SLOT_FROM" '{node: $n, save_dir: $s, slot_from: $f}')")" > /dev/null
  [ "$(jq -r '.tip_id // 0' <<< "$LAST")" -ge 6 ] 2>/dev/null && break
  sleep 10
done
[ "$(jq -r '.tip_id // 0' <<< "$LAST")" -ge 6 ] 2>/dev/null || die "the node's final tier holds no six inscribed blocks: $LAST"
jq -c . <<< "$LAST" > "$A/tier-0.json"
c ferrata_attestor_module base "$(q base0 "$(jq -c -n --arg a "$WORK/answers-0" --arg g "$DIGEST" --arg o "$WORK/base-0.input" \
  '{answers_dir: $a, fork_digest: $g, n_min: 1, t_min: 1, out: $o}')")" || die "base"
[ "$(jq -r .verdict <<< "$LAST")" = ok ] && [ "$(jq -r .n <<< "$LAST")" = 1 ] || die "the base: $LAST"
jq '.deployment' <<< "$LAST" > "$A/deployment.json"
FROM_BLOCK="$(jq -r .from <<< "$LAST")"
c ferrata_attestor_module keygen "$(q keygen "$(jq -c -n --arg o "$KEYS/$KEYNAME" '{out: $o}')")" || die "keygen"
ATT_PUB="$(jq -r .public_key <<< "$LAST")"
[ "$(stat -c %a "$KEYS/$KEYNAME")" = 600 ] || die "the attestation key file is not 600"
c ferrata_attestor_module certify "$(q certify "$(jq -c -n --arg k "$WORK/zone/seq0/channel_signing_key" --arg p "$ATT_PUB" \
  --arg d "$A/deployment.json" '{channel_key_file: $k, att_pub: $p, deployment_file: $d}')")" || die "certify"
[ "$(jq -r .verdict <<< "$LAST")" = certified ] || die "certify: $LAST"
jq '.cert' <<< "$LAST" > "$A/cert.json"
CHANNEL_KEY="$(jq -r .cert.channel_key <<< "$LAST")"
grep -q "$CHANNEL_KEY" "$WORK/answers-0/channel.json" || die "the certifying key $CHANNEL_KEY is not the channel's accredited key"
ok "attestation key $ATT_PUB (made here, kept in KEYS), certified by channel key $CHANNEL_KEY (the channel's one accredited key) for LEZ configuration $(jq -r .lez_config_id "$A/deployment.json" | cut -c1-16)… (bedrockGenesisId the node's fork digest $(cut -c1-16 <<< "$DIGEST")…); base from block $FROM_BLOCK; Bedrock read from slot $SLOT_FROM"

# ---- G: the loop through lez_core ----------------------------------------------------------------------------------------
begin "G: the module's loop reads LEZ through lez_core and signs rising final tips"
START_REQ="$(jq -c -n --arg d "$A/deployment.json" --arg c "$A/cert.json" --arg k "$KEYS/$KEYNAME" --arg n "$NODE" \
  --arg w "$WORK/attestor/work" --arg p "$WORK/attestor/pub" --arg s "$WORK/attestor/state.json" --argjson f "$SLOT_FROM" \
  '{deployment_file: $d, cert_file: $c, att_key_file: $k, node: $n, lez: "lez_core", work_dir: $w, publish_dir: $p,
    state_file: $s, poll_secs: 10, keep_rounds: 1000, slot_from: $f}')"
c ferrata_attestor_module start "$(q start "$START_REQ")" || die "start"
[ "$(jq -r .verdict <<< "$LAST")" = started ] && [ "$(jq -r .status.waits <<< "$LAST")" = false ] || die "start: $LAST"
for i in $(seq 1 180); do
  att_status || die "the module's status"
  [ "$(jq -r .attested <<< "$ST")" -ge 3 ] && break
  sleep 5
done
jq -c 'del(.history)' <<< "$ST" > "$A/status-after-G.json"
[ "$(jq -r .attested <<< "$ST")" -ge 3 ] || die "fewer than three tips signed: $(jq -c 'del(.history)' <<< "$ST" | cut -c1-600)"
[ "$(jq -r .config.lezVia <<< "$ST")" = lez_core ] || die "the loop's LEZ path: $(jq -c .config <<< "$ST")"
[ "$(jq -r '.moduleCalls["lez_core.getBlockById"] // 0' <<< "$ST")" -gt 0 ] || die "no lez_core.getBlockById call counted"
TIPS="$(ls "$WORK/attestor/pub" | sed -n 's/^att-\([0-9]*\)\.json$/\1/p' | sort -n | tr '\n' ' ')"
ok "$(jq -r .rounds <<< "$ST") rounds: $(jq -r .attested <<< "$ST") attested, $(jq -r .unchanged <<< "$ST") unchanged, $(jq -r .refused <<< "$ST") refused, $(jq -r .errors <<< "$ST") errors; tips signed: $TIPS; module calls $(jq -c .moduleCalls <<< "$ST")"

# ---- H: t of n into the checkpoint input ------------------------------------------------------------------------------------
begin "H: the collector puts t of n attestations of the newest signed tip into a checkpoint_b input"
TIP="$(echo $TIPS | awk '{print $NF}')"; OLDER="$(echo $TIPS | awk '{print $(NF-1)}')"
cp "$WORK/attestor/pub/att-$TIP.json" "$WORK/attestor/pub/att-$OLDER.json" "$A/"
rm -rf "$WORK/answers-1"
c ferrata_attestor_module tier "$(q tier1 "$(jq -c -n --arg n "$NODE" --arg s "$WORK/answers-1" --argjson f "$SLOT_FROM" \
  '{node: $n, save_dir: $s, slot_from: $f}')")" || die "tier"
[ "$(jq -r .tip_id <<< "$LAST")" -ge "$TIP" ] || die "the node's final tier ends below the signed tip $TIP: $LAST"
c ferrata_attestor_module base "$(q base1 "$(jq -c -n --arg a "$WORK/answers-1" --arg g "$DIGEST" --arg o "$WORK/base-1.input" \
  --argjson f "$FROM_BLOCK" --argjson t "$TIP" '{answers_dir: $a, fork_digest: $g, n_min: 1, t_min: 1, from: $f, to: $t, out: $o}')")" || die "base"
[ "$(jq -c .deployment <<< "$LAST")" = "$(jq -c . "$A/deployment.json")" ] || die "the second base's deployment differs"
python3 -I -c 'import sys; open(sys.argv[2], "wb").write(open(sys.argv[1], "rb").read() + bytes.fromhex(sys.argv[3][2:]))' \
  "$WORK/base-1.input" "$A/base.input" "$PROVER"
c ferrata_attestor_module collect "$(q collect "$(jq -c -n --arg b "$A/base.input" --arg a "$A/att-$TIP.json" --arg o "$A/checkpoint.input" \
  --arg m "$A/checkpoint.json" --arg d "rule (B) over a local LEZ v0.4.1 zone: blocks $FROM_BLOCK..=$TIP, n = 1, t = 1, the attestation of ferrata_attestor_module reading LEZ through lez_core" \
  '{base_file: $b, att_files: [$a], out: $o, meta_out: $m, name: "logoscore-attestor-v041", description: $d}')")" || die "collect"
[ "$(jq -r .verdict <<< "$LAST")" = collected ] && [ "$(jq -r '"\(.t) of \(.n)"' <<< "$LAST")" = "1 of 1" ] || die "collect: $LAST"
COLLECTED="$LAST"
c ferrata_attestor_module collect "$(q collect-older "$(jq -c -n --arg b "$A/base.input" --arg a "$A/att-$OLDER.json" '{base_file: $b, att_files: [$a]}')")"
[ "$(jq -r .verdict <<< "$LAST")" = refused ] || die "an attestation of the older tip $OLDER was not refused: $LAST"
REFUSED_OLDER="$(jq -r .error <<< "$LAST" | cut -c1-200)"
ok "$(jq -r '"\(.t) of \(.n)"' <<< "$COLLECTED") collected over blocks $FROM_BLOCK..=$TIP (tip $TIP), input $(jq -r .input_bytes <<< "$COLLECTED") bytes sha256 $(jq -r .input_sha256 <<< "$COLLECTED" | cut -c1-16)…, the rule natively: journal sha256 $(jq -r .journal_sha256 <<< "$COLLECTED" | cut -c1-16)…; the older tip $OLDER's attestation alone: refused ($REFUSED_OLDER)"

# ---- I: the rule (B) guest ---------------------------------------------------------------------------------------------------
begin "I: the rule (B) checkpoint guest accepts the input (r0vm 3.1.0's executor)"
env -u RISC0_HOME RISC0_SERVER_PATH="$BUNDLE/bin/r0vm" nice -n 15 "$TOOLS/ferrata-e2e" exec --program "$TOOLS/checkpoint_b.bin" \
  --input "$A/checkpoint.input" --meta "$A/checkpoint.json" > "$A/exec.txt" 2>&1 || { tail -n 15 "$A/exec.txt"; die "the rule (B) guest's execution"; }
tail -n 1 "$A/exec.txt" | jq -e '.journal_equals_native == true' > /dev/null || die "exec: $(tail -n 1 "$A/exec.txt" | cut -c1-300)"
ok "$(tail -n 1 "$A/exec.txt" | cut -c1-300)"

# ---- J: stop ----------------------------------------------------------------------------------------------------------------
begin "J: the loop's stop replies at once and the loop ends"
t0=$(date +%s%N)
c ferrata_attestor_module stop || die "stop"
ms=$(( ($(date +%s%N) - t0) / 1000000 ))
cp <(jq -c 'del(.history)' <<< "$LAST") "$A/stop-reply.json"
for _ in $(seq 1 120); do att_status && [ "$(jq -r .running <<< "$ST")" = false ] && break; sleep 1; done
[ "$(jq -r .running <<< "$ST")" = false ] || die "the loop did not end: $(jq -c 'del(.history)' <<< "$ST" | cut -c1-400)"
jq -c 'del(.history)' <<< "$ST" > "$A/status-stopped.json"
cp "$WORK/attestor/work/attestor.log" "$A/attestor.log"
# The last signing round's answers: the Bedrock node's (info, channel) and lez_core's, as the round saved them.
RA="$(jq -r '.last_attestation.answers // empty' <<< "$ST")"
if [ -n "$RA" ] && [ -d "$RA" ]; then
  mkdir -p "$A/round-answers"; cp -r "$RA/lez" "$A/round-answers/"; cp "$RA/info.json" "$RA/channel.json" "$A/round-answers/" 2>/dev/null
fi
ok "stop replied in $ms ms (running $(jq -r .running "$A/stop-reply.json"), stopping $(jq -r .stopping "$A/stop-reply.json")); ended after $(jq -r .rounds <<< "$ST") rounds; $(wc -l < "$A/attestor.log") round records, lezVia: $(jq -r .lezVia "$A/attestor.log" | sort | uniq -c | tr -s ' ' | tr '\n' ' ')"

# ---- K: connections -------------------------------------------------------------------------------------------------------
begin "K: the attestor's processes open no connection to LEZ"
kill -TERM "$SOCK_PID" 2>/dev/null; wait "$SOCK_PID" 2>/dev/null; SOCK_PID=""
SUM="$(grep '"summary": *true' "$L/sockets.jsonl" | tail -n 1)"
[ -n "$SUM" ] || die "no sockets summary"
jq -c . <<< "$SUM" > "$L/sockets-summary.json"
# The attestor's remote TCP/UDP endpoints: the Logos Blockchain node's API only; never the zone's sequencer RPC
# ($SEQ_RPC) nor the follower's ($FOL_RPC), nor gossip.
BAD="$(jq -r --arg ok "tcp 127.0.0.1:$NODE_API" '.names.attestor.remotes[]? | select(. != $ok)' <<< "$SUM")"
[ -z "$BAD" ] || die "the attestor's processes reached $BAD"
[ "$(jq -r '.names.attestor.samples // 0' <<< "$SUM")" -gt 0 ] || die "the attestor's processes were not sampled"
# A sample can miss a short connection (curl's); the rounds' saved answers are the other half of the check: each round
# kept lez_core's answers, and none kept an answer of a LEZ node's JSON-RPC (getBlock-<id>.json, the other path's).
SEEN_NODE="$(jq -r --arg ok "tcp 127.0.0.1:$NODE_API" 'if (.names.attestor.remotes | index($ok)) then "seen" else "not seen in a sample" end' <<< "$SUM")"
RPC_ANSWERS="$(find "$WORK/attestor/work" -path '*/lez/getBlock-*.json' | wc -l)"
CORE_ROUNDS="$(find "$WORK/attestor/work" -name 'lez_core-getLastFinalizedBlockId.json' | wc -l)"
[ "$RPC_ANSWERS" = 0 ] || die "$RPC_ANSWERS answers of a LEZ node's JSON-RPC in the rounds' saved answers"
[ "$CORE_ROUNDS" -gt 0 ] || die "no round kept lez_core's answers"
ok "attestor: $(jq -c '.names.attestor | {pids, children, samples, remotes}' <<< "$SUM" | cut -c1-300) (the Logos Blockchain node's API $SEEN_NODE); $CORE_ROUNDS rounds kept lez_core's answers, none a LEZ JSON-RPC answer; lez_core: $(jq -c '.names.lez_core | {samples, remotes}' <<< "$SUM" | cut -c1-300)"

say "the run: every step ok ($(wc -l < "$STEPS") steps)"
