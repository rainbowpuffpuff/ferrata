#!/usr/bin/env bash
# run022: the run's record, e2e/runs/testnet041-bridge-1/ in the worktree, built from out/run022/ (re-runnable: the
# folder is made again from scratch each time, beside it first, then moved in place only when every check passed):
#   params/    inputs.json, identity.json, config.json, params-A.json (S2), the fork rehearsal's and the
#              deployment's summaries (S2b, S3)
#   lez/       every LEZ stage this run signed: stage.json, NN.json (hash, label, gas, max fee) and NN.result.json
#              (block, fee) — never the signed bytes' keys: a stage holds no key
#   reads/     T0, the node's channel and fork-digest reads, the channel's configuration operations, the record used
#   steps/     every step's command and output (raw/steps/*.log) and steps.tsv
#   gasdrop/   the relayer's JSON lines and the tail of its log; its funding lines
#   transactions.tsv  every transaction, re-read now with recheck.py (no explorer)
#   recheck.py, tools.sha256; driver/ (this run's scripts: out/run022/bin)
# Then: paths scrubbed (scripts/scrub_records.py), keys checked absent (ferrata-day1 secrets-check), both recorded in
# scrub.txt. Exit 1 if a check fails (the old record is left as it was).
set -uo pipefail
. $W/out/run022/bin/lib.sh
NAME=testnet041-bridge-1
R="$WT/e2e/runs/$NAME"; N="$R.new"
rm -rf "$N"; mkdir -p "$N"/{params,lez,reads,steps,gasdrop}
cp $WT/deploy/testnet041/inputs.json $P/identity.json $P/config.json $P/params-A.json "$N/params/"
cp $P/fork/summary.json "$N/params/fork-summary.json"; cp $P/sepolia/summary.json "$N/params/deploy-summary.json"
for x in "tx/deploy-bridge|s1-deploy-bridge" "init/tx/bridge-init|i4-bridge-init" "tusd/tx/bridge-init|i5-register-tusd" \
         "import-2/tx/bridge-import|i6-import-2"; do
  st="$S/${x%%|*}"; [ -d "$st" ] || continue
  mkdir -p "$N/lez/${x#*|}"; cp "$st"/*.json "$N/lez/${x#*|}/"
done
cp $O/raw/t0.json "$N/reads/"; cp $O/raw/node/*.json "$N/reads/" 2>/dev/null
for d in $O/raw/l1scan-cfg-*; do cp "$d/ops.jsonl" "$N/reads/config-op-$(basename "$d" | sed 's/l1scan-cfg-//').jsonl"; done
cp $O/raw/l1scan-1/ops.jsonl "$N/reads/channel-ops-6058000-on.jsonl"
[ -f $O/raw/record.json ] && cp $O/raw/record.json "$N/reads/record.json"
for f in G1.json B2-fund.json burn-recipients.tsv; do [ -f "$O/raw/$f" ] && cp "$O/raw/$f" "$N/reads/"; done
cp $O/raw/steps/*.log "$N/steps/"; cp $O/raw/steps.tsv "$N/steps/"
for f in inbound.log claims.log; do [ -f "$O/raw/$f" ] && cp "$O/raw/$f" "$N/steps/run-$f"; done
grep '^{' $O/raw/gasdrop/relayer.out > "$N/gasdrop/relayer.jsonl" 2>/dev/null
tail -n 200 $O/raw/gasdrop/relayer.err > "$N/gasdrop/relayer-stderr-tail.txt" 2>/dev/null
grep '^{' $W/gasdrop/fund.jsonl > "$N/gasdrop/fund.jsonl" 2>/dev/null
cp $O/bin/recheck.py "$N/"
for f in blocks-22230-22450.tsv head-lag.txt; do [ -f "$O/reads/$f" ] && cp "$O/reads/$f" "$N/reads/"; done
mkdir -p "$N/driver"   # the scripts that drove this run (no key in them), this machine's folders written $W, $V, $FW
for f in $O/bin/*.sh $O/bin/*.py; do
  sed -e "s|$W\b|\$W|g" -e "s|$V\b|\$V|g" -e "s|$FW\b|\$FW|g" "$f" > "$N/driver/$(basename "$f")"
done
{ echo "# a863f5af (the merge): S1 (the bridge program's deployment), G1, G2, the relayer's first start"
  cat $O/raw/bin-a863f5af.sha256
  echo "# 7026e95a (LEZ's wallet synced one paced getBlockRange at a time): the relayer from 22:50Z, I3-I9, I10's first attempt"
  cat $O/raw/bin-7026e95a.sha256
  echo "# 1f59cb56 (a replaced block read again; only ferrata changed): I10's wallet rewind and its resumed claim, I11, T1, B1, B2"
  cat $O/raw/bin.sha256
  echo "# the bridge program"; sha256sum "$BRIDGE_BIN" | sed "s|$BRIDGE_BIN|ferrata_bridge.bin|"; } > "$N/tools.sha256"
[ -f $O/raw/transactions.tsv ] && cp $O/raw/transactions.tsv "$N/"
[ -f $O/raw/README.md ] && cp $O/raw/README.md "$N/README.md"
# ---- checks ----
cd "$WT" || exit 1
# (two of the patterns written in two pieces, so this script's own copy in driver/ does not match them)
export FERRATA_SCRUB_DENY='"crypto" *: *\{|"cipher''text"|-----''BEGIN|@gmail\.|@users\.noreply'
{
  echo "\$ python3 -I scripts/scrub_records.py RECORD --map $W/=\$W/ --map $V/=\$V/ --map $FW/=\$FW/   (paths of this machine)"
  python3 -I scripts/scrub_records.py "$N" --map "$WT/=" --map "$W/=\$W/" --map "$V/=\$V/" --map "$FW/=\$FW/" 2>&1
  echo "(exit $?)"
} > "$O/raw/scrub-run.txt"
rc=0
python3 -I scripts/scrub_records.py "$N" --check-only > "$O/raw/scrub-check.txt" 2>&1 || rc=1
for k in "$LK" "$W/keys/rfp022-roles"; do
  [ -d "$k" ] || continue
  $BIN/ferrata-day1 secrets-check --keys "$k" --dir "$N" > "$O/raw/secrets-check-$(basename "$k").txt" 2>&1 || rc=1
done
# the seed-based wallets (user, recipient, gas-drop relayer) have no key files: their phrases' shape, without reading them
WL=/nix/store/ng7cdn3mbldnxr1sb9dffmh974mh1xdy-coins-bip39-0.12.0/src/wordlist/words/english.txt
python3 -I $O/bin/mnemonic-check.py "$N" "$WL" > "$O/raw/mnemonic-check.txt" 2>&1 || rc=1
{
  echo "\$ python3 -I scripts/scrub_records.py RECORD --map ...   (machine paths rewritten as \$W/, \$V/, \$FW/)"
  sed "s|$N|RECORD|g; s|$W/|\$W/|g; s|$V/|\$V/|g; s|$FW/|\$FW/|g" "$O/raw/scrub-run.txt" | tail -n 3
  echo; echo "\$ python3 -I scripts/scrub_records.py RECORD --check-only   (FERRATA_SCRUB_DENY: keystore and PEM contents, mail addresses)"
  sed "s|$N|RECORD|g; s|$(basename "$N")|$NAME|g" "$O/raw/scrub-check.txt"
  for k in rfp022 rfp022-roles; do
    [ -f "$O/raw/secrets-check-$k.txt" ] || continue
    echo; echo "\$ ferrata-day1 secrets-check --keys \$W/keys/$k --dir RECORD"; cat "$O/raw/secrets-check-$k.txt"
  done
  echo; echo "\$ python3 -I mnemonic-check.py RECORD BIP-39-english.txt   (no run of 12+ wordlist words: the seed phrases' shape)"
  cat "$O/raw/mnemonic-check.txt"
  echo; echo "Not copied: any file of \$W/keys (key files, keystores, seeds, passwords), the wallets' storage, the follower's state."
} > "$N/scrub.txt"
python3 -I scripts/scrub_records.py "$N" --check-only > /dev/null 2>&1 || rc=1
[ "$rc" = 0 ] || { echo "record: a check failed: $O/raw/scrub-check.txt, $O/raw/secrets-check-*.txt; $N left for inspection"; exit 1; }
rm -rf "$R"; mv "$N" "$R"
echo "record: $R ($(find "$R" -type f | wc -l) files), checks passed"
