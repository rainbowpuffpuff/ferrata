#!/usr/bin/env bash
# return2: the run's record, e2e/runs/testnet041-return-2/ in the worktree (branch testnet-041-return2), from
# out/return2/. Re-runnable: made again from scratch beside the old one, moved in place only when every check passed.
#   README.md          bin/readme.py's text (out/return2/raw/README.md, copied)
#   burns.tsv          the burns as volume handed them over, without the wallets' file paths (the wallet's name only)
#   transactions.tsv   every vault transaction of the public run (the driver's); balances.tsv; probes.tsv
#   steps/             the driver's log, each step's log, its kept values (vars.sh: public values only), progress
#   proofs/            candidate and finalisation: guest meta, prove steps (times), exec output (cycles), journal and seal;
#                      inputs only as sha256 and size; the releases' plan/call output, request, journal, seal and steps
#                      (never their inputs: a release input holds the burn's note)
#   reads/             the channel scan, the watch log, the Echo's stage and status (hash, nonce: no key)
#   measure/           the native run on the real span measured before the run (steps, exec output)
#   rehearsals/        the stand-in rehearsal's logs, probes and transactions
#   driver/            the scripts and configs that drove it, this machine's folders written $W, $V, $FW
#   tools.sha256       the binaries and guests used
# Then: paths scrubbed (scripts/scrub_records.py), keys checked absent (ferrata-day1 secrets-check), no seed phrase's
# shape (mnemonic-check.py); all recorded in scrub.txt. Exit 1 if a check fails (the old record is left as it was).
set -uo pipefail
W=$W; V=$V; O=$W/out/return2; WT=$V/wt-testnet041-return2
NAME=testnet041-return-2; R="$WT/e2e/runs/$NAME"; N="$R.new"; RUN=${RUN:-$O/run}; BIN=$O/tools
rm -rf "$N"; mkdir -p "$N"/{steps,proofs,reads,measure,rehearsals,driver}
cp "$O/raw/README.md" "$N/README.md" 2>/dev/null
# ---- the public run
for f in transactions.tsv probes.tsv balances.tsv; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/$f"; done
[ -f "$RUN/burns.tsv" ] && python3 -I - "$RUN/burns.tsv" "$N/burns.tsv" <<'PY'
import csv, os, sys
rows = list(csv.DictReader(open(sys.argv[1]), delimiter="\t"))
cols = ["name", "kind", "token", "amount", "denomIndex", "lezTx", "lezBlock", "recipient", "wallet", "counter"]
with open(sys.argv[2], "w") as f:
    f.write("\t".join(cols) + "\n")
    for r in rows:
        r["wallet"] = os.path.basename(os.path.dirname(r["lezWallet"])) if r.get("lezWallet", "-") not in ("", "-") else "-"
        f.write("\t".join(r.get(c, "") for c in cols) + "\n")
PY
cp "$RUN/driver.log" "$RUN/progress.txt" "$RUN/vars.sh" "$N/steps/" 2>/dev/null
[ -f "$RUN/driver.out" ] && cp "$RUN/driver.out" "$N/steps/"
[ -f "$RUN/wait.log" ] && cp "$RUN/wait.log" "$N/steps/"
cp "$RUN/logs/"*.log "$N/steps/" 2>/dev/null
ls "$RUN/state" 2>/dev/null | while read -r s; do printf '%s\t%s\n' "${s%.done}" "$(cat "$RUN/state/$s")"; done > "$N/steps/steps-done.tsv"
[ -f "$RUN/probes.log" ] && cp "$RUN/probes.log" "$N/steps/probes-raw.log"
for p in cand final; do
  d=$RUN/$p; [ -d "$d" ] || continue; mkdir -p "$N/proofs/$p"
  cp "$d/checkpoint-a.json" "$d/checkpoint-a.steps.txt" "$N/proofs/$p/" 2>/dev/null
  cp "$d/checkpoint-a.prove/exec.out" "$N/proofs/$p/exec.out" 2>/dev/null
  cp "$d/checkpoint-a.prove/receipts/journal.hex" "$d/checkpoint-a.prove/receipts/seal.hex" "$N/proofs/$p/" 2>/dev/null
  for f in lez.out l1.out node.out build.out; do [ -f "$d/$f" ] && cp "$d/$f" "$N/proofs/$p/"; done
  [ -f "$d/view/node-view.json" ] && cp "$d/view/node-view.json" "$N/proofs/$p/node-view.json"
  ( cd "$d" && sha256sum checkpoint-a.input lez/blocks.txt 2>/dev/null; stat -c '%s %n' checkpoint-a.input lez/blocks.txt 2>/dev/null ) > "$N/proofs/$p/inputs.sha256"
done
[ -f "$RUN/parent/parent.json" ] && { mkdir -p "$N/proofs/parent"; cp "$RUN/parent/parent.json" "$N/proofs/parent/"; }
if [ -d "$RUN/release" ] && [ -f "$RUN/burns.tsv" ]; then
  mkdir -p "$N/proofs/release"
  for n in $(awk -F'\t' 'NR > 1 && $1 != "" {print $1}' "$RUN/burns.tsv"); do
    for f in "$n.plan.json" "$n.call.json" "$n.request.json" "$n.json" "$n.steps.txt" "$n.calldata"; do [ -f "$RUN/release/$f" ] && cp "$RUN/release/$f" "$N/proofs/release/"; done
    cp "$RUN/release/$n.prove/exec.out" "$N/proofs/release/$n.exec.out" 2>/dev/null
    cp "$RUN/release/$n.prove/receipts/journal.hex" "$N/proofs/release/$n.journal.hex" 2>/dev/null
    cp "$RUN/release/$n.prove/receipts/seal.hex" "$N/proofs/release/$n.seal.hex" 2>/dev/null
    ( cd "$RUN/release" && sha256sum "$n.input" 2>/dev/null; stat -c '%s %n' "$n.input" 2>/dev/null ) >> "$N/proofs/release/inputs.sha256"
  done
fi
for f in watch.log echo-status.out; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/reads/"; done
for st in echo-store echo-store-2; do
  [ -d "$RUN/$st/tx/bridge-echo" ] && { mkdir -p "$N/reads/$st-stage"; cp "$RUN/$st/tx/bridge-echo/"*.json "$N/reads/$st-stage/" 2>/dev/null; }
done
[ -d "$RUN/echo-find" ] && cp "$RUN/echo-find/lez.out" "$N/reads/echo-find-lez.out" 2>/dev/null
[ -f "$RUN/sup/ops.jsonl" ] && cp "$RUN/sup/ops.jsonl" "$N/reads/channel-ops.jsonl"
[ -f "$RUN/sup/windows.jsonl" ] && cp "$RUN/sup/windows.jsonl" "$N/reads/channel-scan-windows.jsonl"
# The channel configuration transactions our node served (the one at slot 6,398,272 lies in the span), and the
# native builds of the candidate with that change named and not named
[ -d "$RUN/sup/config-txs" ] && { mkdir -p "$N/reads/config-txs"; cp "$RUN/sup/config-txs/"*.json "$N/reads/config-txs/" 2>/dev/null; }
for m in named unnamed; do
  [ -f "$O/tests/config-seen-native/$m/build.out" ] && { mkdir -p "$N/reads/config-seen-native/$m"; cp "$O/tests/config-seen-native/$m/build.out" "$N/reads/config-seen-native/$m/"; }
done
for f in keys-activity.txt channel-config-check.txt gpu-check.txt burn-blocks.txt payer-022-balance.txt vault-freeze-state.txt test-echo-find.txt parent-replay-22448.json test-config-seen.txt test-owner-gate.txt; do
  [ -f "$O/raw/$f" ] && cp "$O/raw/$f" "$N/reads/"
done
# ---- the measurement before the run, and the rehearsal
for m in "$O"/measure/m-*; do
  [ -d "$m" ] || continue; mkdir -p "$N/measure/$(basename "$m")"
  for f in steps.txt exec.out checkpoint-a.json build.out; do [ -f "$m/$f" ] && cp "$m/$f" "$N/measure/$(basename "$m")/"; done
done
for r in standin1; do
  d=$O/rehearse/$r; [ -d "$d" ] || continue; mkdir -p "$N/rehearsals/$r"
  for f in driver.log progress.txt vars.sh transactions.tsv probes.tsv balances.tsv; do [ -f "$d/$f" ] && cp "$d/$f" "$N/rehearsals/$r/"; done
  for p in cand final; do [ -f "$d/$p/checkpoint-a.steps.txt" ] && cp "$d/$p/checkpoint-a.steps.txt" "$N/rehearsals/$r/$p.steps.txt"; done
  for p in cand final; do [ -f "$d/$p/checkpoint-a.prove/exec.out" ] && cp "$d/$p/checkpoint-a.prove/exec.out" "$N/rehearsals/$r/$p.exec.out"; done
done
cp "$O/rehearse/inputs/plan.tsv" "$N/rehearsals/standin-plan.tsv" 2>/dev/null
# ---- the scripts and configs
for f in "$O"/bin/*.sh "$O"/bin/*.py "$RUN/public.conf" "$O"/rehearse/*.conf; do
  [ -f "$f" ] || continue
  sed -e "s|$W\b|\$W|g" -e "s|$V\b|\$V|g" -e "s|$FW\b|\$FW|g" "$f" > "$N/driver/$(basename "$f")"
done
{ echo "# tools: ferrata and ferrata-day1 as the lane returnrun built them (d75355fc), ferrata_rule_a built by this lane from"
  echo "# testnet-041-return2 at 4e4480d8 (its parent replay, find-echo and --config-seen: checkpoint/attestor/src/rule_a.rs)"
  ( cd "$BIN" && sha256sum ferrata ferrata-day1 ferrata_rule_a )
  sha256sum "$V/wt-rt/bridge/target/release/ferrata-e2e" "$V/rt-programs/checkpoint_lez040.bin" "$V/rt-programs/release.bin" | sed "s|$V/|\$V/|"
  echo "# the GPU prover (bin/prove-gpu.sh, from the owner's other window: out/trips/bin/prove-gpu.sh): r0vm 3.1.0 built with CUDA"
  echo "# from crates.io (--locked), and ferrata-e2e reading FERRATA_SEGMENT_PO2"
  sha256sum "$W/tmp/r0vm-cuda/bin/r0vm" "$W/tmp/trips-gpu/wt/bridge/target/release/ferrata-e2e" | sed "s|$W/|\$W/|"
  echo "# image ids: checkpoint_lez040 0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f, release 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd"
} > "$N/tools.sha256"
# ---- checks
cd "$WT" || exit 1
# keystore and PEM contents, and any mail address (a generic pattern: no address is written here)
export FERRATA_SCRUB_DENY='"crypto" *: *\{|"cipher''text"|-----''BEGIN|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}'
python3 -I scripts/scrub_records.py "$N" --map "$WT/=" --map "$W/=\$W/" --map "$V/=\$V/" --map "$FW/=\$FW/" > "$O/raw/scrub-run.txt" 2>&1
rc=0
python3 -I scripts/scrub_records.py "$N" --check-only > "$O/raw/scrub-check.txt" 2>&1 || rc=1
for k in "$W/keys/rfp022" "$W/keys/rfp022-roles"; do
  [ -d "$k" ] || continue
  "$BIN/ferrata-day1" secrets-check --keys "$k" --dir "$N" > "$O/raw/secrets-check-$(basename "$k").txt" 2>&1 || rc=1
done
WL=$O/tools/bip39-english.txt   # BIP-39s own list, sha256 2f5eed53…dbda (the Nix copy used before was cleaned away)
python3 -I "$W/out/run022/bin/mnemonic-check.py" "$N" "$WL" > "$O/raw/mnemonic-check.txt" 2>&1 || rc=1
# no release input (a burn's note) and no key file came along
if find "$N" -name '*.input' -o -name 'seed.txt' -o -name '*.pass' -o -name 'lez-wallet' | grep -q .; then echo "an input or key file is in the record" >> "$O/raw/scrub-check.txt"; rc=1; fi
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
  sed "s|$N|RECORD|g" "$O/raw/mnemonic-check.txt"
  echo; echo "Not copied: any file of \$W/keys (key files, keystores, seeds, passwords), the wallets' storage, the follower's state, the signed Echo's bytes, the release inputs (they hold the burns' notes)."
} > "$N/scrub.txt"
python3 -I scripts/scrub_records.py "$N" --check-only > /dev/null 2>&1 || rc=1
[ "$rc" = 0 ] || { echo "record: a check failed: $O/raw/scrub-check.txt, $O/raw/secrets-check-*.txt, $O/raw/mnemonic-check.txt; $N left for inspection"; exit 1; }
rm -rf "$R"; mv "$N" "$R"
echo "record: $R ($(find "$R" -type f | wc -l) files), checks passed"
