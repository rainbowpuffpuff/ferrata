#!/usr/bin/env bash
# measure.sh TIP LAST [DIR]: the real span's native run and zkVM execution (no proof): blocks 21865..LAST gathered by
# zone-blocks.py (caches first; the RPC at most 1 call/s), our node's L1 blocks from slot 6089000 (block 22448's
# inscription is at 6089881) to LAST's slot + 160, our node's view, then `ferrata_rule_a build` with the parent
# replayed to 22448 and checked against the vault's finalState, then `ferrata-e2e exec` (cycles, segments). Sends nothing.
set -uo pipefail
TIP=${1:?TIP}; LAST=${2:?LAST}
W=$W; D=${3:-$W/out/return2/measure/m-$TIP}; mkdir -p "$D"
T=$W/out/return2/tools/ferrata_rule_a; E=$V/wt-rt/bridge/target/release/ferrata-e2e
P=$W/out/run022/params/params-A.json
CKEYS=0x09f5c8bf61074ea79f2d298c8e963c007c2c9b44ee1729f72cde59508a1f5f7e,0x491422db53e9b3a2c3015915b3e334a7d0eaf8a9108872842daa3c4aa4e29506,0x6704e6c2a87c9eb1fc2a5af9af9df2850564d780a47e89141358f487e51c2489,0x84691d3d59b7b19347761d5da20eea151b26879734fa7155b683e95d07541245
CTIP=0x6f10f3ffc213e2d8f161142752e0bcabbe380b76b3904ee333f59c3cdf5f235d
FS=0x1455d4a5abde1384ea4d402d7a4a261be47753f5811e9b9419eb4fd9dfcdd5d7
export TMPDIR=$W/tmp/return2
ts() { date -u +%FT%TZ; }
echo "$(ts) blocks 21865..$LAST" >> "$D/steps.txt"
t0=$(date +%s.%N)
python3 -I $W/out/return2/bin/zone-blocks.py 21865 "$LAST" "$D/lez" --pace-ms 1000 --extra $W/out/returnrun/run/final/lez/blocks.txt > "$D/zone-blocks.out" 2>&1 || { echo "$(ts) zone-blocks failed" >> "$D/steps.txt"; exit 1; }
echo "$(ts) blocks: $(cat "$D/zone-blocks.out" | tail -n 1) ($(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}') s)" >> "$D/steps.txt"
S1=$(python3 -I -c 'import json,sys
s=[json.loads(l)["slot"] for l in open(sys.argv[1]) if json.loads(l).get("lez")==int(sys.argv[2])]
print(max(s))' $W/out/return2/run/sup/ops.jsonl "$LAST")
rm -rf "$D/l1" "$D/view"
t0=$(date +%s.%N)
nice -n 5 $T l1 --node http://127.0.0.1:8080 --slot-from 6089000 --slot-to $((S1 + 160)) --out "$D/l1" > "$D/l1.out" 2>&1 || { echo "$(ts) l1 failed" >> "$D/steps.txt"; exit 1; }
$T node --node http://127.0.0.1:8080 --channel 0404040404040404040404040404040404040404040404040404040404040404 --out "$D/view" > "$D/node.out" 2>&1 || { echo "$(ts) node view failed" >> "$D/steps.txt"; exit 1; }
echo "$(ts) l1: $(tail -n 1 "$D/l1.out") ($(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}') s)" >> "$D/steps.txt"
t0=$(date +%s.%N)
/usr/bin/time -v nice -n 5 $T build --params $P --lez "$D/lez/blocks.txt" --l1 "$D/l1" --node-view "$D/view" --keys $CKEYS --config-tip $CTIP \
  --posting-timeframe 900 --t0 21865 --parent-tip 22448 --parent-state $FS --tip "$TIP" --prover 0x727d18759b2F120e228275D00a9690450E896cfD \
  --out "$D" --name checkpoint-a > "$D/build.out" 2> "$D/build.err"; rc=$?
echo "$(ts) build exit $rc ($(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}') s; max RSS $(grep 'Maximum resident' "$D/build.err" | awk '{print $NF}') kB)" >> "$D/steps.txt"
[ $rc = 0 ] || exit 1
t0=$(date +%s.%N)
( . $V/env.sh; export RAYON_NUM_THREADS=${THREADS:-4} TMPDIR=$W/tmp/return2; unset RISC0_DEV_MODE
  /usr/bin/time -v nice -n 5 $E exec --program $V/rt-programs/checkpoint_lez040.bin --input "$D/checkpoint-a.input" --meta "$D/checkpoint-a.json" ) > "$D/exec.out" 2> "$D/exec.err"; rc=$?
echo "$(ts) exec exit $rc ($(awk -v a="$t0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}') s; max RSS $(grep 'Maximum resident' "$D/exec.err" | awk '{print $NF}') kB): $(cat "$D/exec.out" | tail -n 1 | cut -c1-400)" >> "$D/steps.txt"
