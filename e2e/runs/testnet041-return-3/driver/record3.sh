#!/usr/bin/env bash
# record3.sh: e2e/runs/testnet041-return-3 (the second vault's way back) from out/vault2/return/, into out/vault2/rec/. Re-runnable: made beside
# the old one and put in its place only when every check passed. From out/return2/bin/record.sh, less what this run has not got.
# Never copied: key files, wallets, the signed Echo's bytes, a release's input (it holds the burn's note).
set -uo pipefail
W=$W; V=$V; O=$W/out/vault2; RUN=${RUN:-$O/return}; T=$O/ret/tools; WT=$V/wt-risc0-32
NAME=testnet041-return-3; R=$O/rec/$NAME; N=$R.new; L=$O/rec/raw
rm -rf "$O/rec/testnet041-return-3.new"; mkdir -p "$N"/{steps,proofs,reads,driver} "$L"
python3 -I "$O/rec/readme3.py" "$RUN" "$N/README.md" || exit 1
for f in transactions.tsv probes.tsv balances.tsv; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/$f"; done
python3 -I - "$RUN/burns.tsv" "$N/burns.tsv" <<'PY'
import csv, os, sys
cols = ["name", "kind", "token", "amount", "denomIndex", "lezTx", "lezBlock", "recipient", "wallet", "counter"]
with open(sys.argv[2], "w") as f:
    f.write("\t".join(cols) + "\n")
    for r in csv.DictReader(open(sys.argv[1]), delimiter="\t"):
        r["wallet"] = os.path.basename(os.path.dirname(r["lezWallet"]))
        f.write("\t".join(r.get(c, "") for c in cols) + "\n")
PY
for f in driver.log driver.out progress.txt vars.sh wait.log; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/steps/"; done
cp "$RUN/logs/"*.log "$N/steps/"
for s in "$RUN"/state/*.done; do printf '%s\t%s\n' "$(basename "$s" .done)" "$(cat "$s")"; done > "$N/steps/steps-done.tsv"
[ -f "$RUN/probes.log" ] && cp "$RUN/probes.log" "$N/steps/probes-raw.log"
for p in cand final cand-28897-replaced; do
  d=$RUN/$p; [ -d "$d" ] || continue; mkdir -p "$N/proofs/$p"
  for f in checkpoint-a.json checkpoint-a.steps.txt lez.out l1.out node.out build.out; do [ -f "$d/$f" ] && cp "$d/$f" "$N/proofs/$p/"; done
  [ -f "$d/checkpoint-a.prove/exec.out" ] && cp "$d/checkpoint-a.prove/exec.out" "$N/proofs/$p/exec.out"
  for f in journal.hex seal.hex; do [ -f "$d/checkpoint-a.prove/receipts/$f" ] && cp "$d/checkpoint-a.prove/receipts/$f" "$N/proofs/$p/"; done
  [ -f "$d/view/node-view.json" ] && cp "$d/view/node-view.json" "$N/proofs/$p/node-view.json"
  ( cd "$d" && sha256sum checkpoint-a.input lez/blocks.txt; stat -c '%s %n' checkpoint-a.input lez/blocks.txt ) > "$N/proofs/$p/inputs.sha256" 2>/dev/null
done
mkdir -p "$N/proofs/parent" "$N/proofs/release"; cp "$RUN/parent/parent.json" "$N/proofs/parent/"
for n in $(awk -F'\t' 'NR > 1 && $1 != "" {print $1}' "$RUN/burns.tsv"); do
  for f in "$n.plan.json" "$n.call.json" "$n.request.json" "$n.json" "$n.steps.txt" "$n.calldata"; do [ -f "$RUN/release/$f" ] && cp "$RUN/release/$f" "$N/proofs/release/"; done
  [ -f "$RUN/release/$n.prove/exec.out" ] && cp "$RUN/release/$n.prove/exec.out" "$N/proofs/release/$n.exec.out"
  for f in journal seal; do [ -f "$RUN/release/$n.prove/receipts/$f.hex" ] && cp "$RUN/release/$n.prove/receipts/$f.hex" "$N/proofs/release/$n.$f.hex"; done
  ( cd "$RUN/release" && sha256sum "$n.input"; stat -c '%s %n' "$n.input" ) >> "$N/proofs/release/inputs.sha256" 2>/dev/null
done
for f in watch.log echo-status.out; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/reads/"; done
for st in echo-store echo-store-2; do [ -d "$RUN/$st/tx/bridge-echo" ] && { mkdir -p "$N/reads/$st-stage"; cp "$RUN/$st/tx/bridge-echo/"*.json "$N/reads/$st-stage/"; }; done
[ -f "$RUN/echo-find/lez.out" ] && cp "$RUN/echo-find/lez.out" "$N/reads/echo-find-lez.out"
[ -f "$RUN/sup/ops.jsonl" ] && cp "$RUN/sup/ops.jsonl" "$N/reads/channel-ops.jsonl"; [ -f "$RUN/sup/windows.jsonl" ] && cp "$RUN/sup/windows.jsonl" "$N/reads/channel-scan-windows.jsonl"
for f in "$O/ret/bin/driver.sh" "$O/ret/bin/patch-moved-burns.py" "$O/ret/bin/prove.sh" "$RUN/return.conf" "$RUN/base.conf" "$O/rec/record3.sh" "$O/rec/readme3.py"; do
  sed -e "s|$W\b|\$W|g; s|$V\b|\$V|g; s|$FW\b|\$FW|g" "$f" > "$N/driver/$(basename "$f")"
done
{ echo "# ferrata, ferrata-day1 and ferrata_rule_a: the first vault's second trip's (e2e/runs/testnet041-return-2/tools.sha256)"
  ( cd "$T" && sha256sum ferrata ferrata-day1 ferrata_rule_a )
  echo "# the guests, as before; the prover: ferrata-e2e and r0vm of RISC Zero 3.2.0, r0vm also built with CUDA from crates.io (--locked)"
  sha256sum "$V/rt-programs/checkpoint_lez040.bin" "$V/rt-programs/release.bin" "$V/wt-risc0-32/bridge/target/release/ferrata-e2e" "$W/tmp/risc0-320/r0vm" "$W/tmp/r0vm-cuda-32/bin/r0vm" | sed "s|$V/|\$V/|; s|$W/|\$W/|"
  echo "# image ids: checkpoint_lez040 0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f, release 0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd"
} > "$N/tools.sha256"
cd "$WT" || exit 1; rc=0
export FERRATA_SCRUB_DENY='"crypto" *: *\{|"cipher''text"|-----''BEGIN|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}'
python3 -I scripts/scrub_records.py "$N" --map "$W/=\$W/" --map "$V/=\$V/" --map "$FW/=\$FW/" > "$L/scrub-run.txt" 2>&1 || rc=1
python3 -I scripts/scrub_records.py "$N" --check-only > "$L/scrub-check.txt" 2>&1 || rc=1
for k in rfp022 rfp022-roles; do "$T/ferrata-day1" secrets-check --keys "$W/keys/$k" --dir "$N" > "$L/secrets-check-$k.txt" 2>&1 || rc=1; done
python3 -I "$W/out/run022/bin/mnemonic-check.py" "$N" "$T/bip39-english.txt" > "$L/mnemonic-check.txt" 2>&1 || rc=1
if find "$N" -name '*.input' -o -name 'seed.txt' -o -name '*.pass' -o -name 'lez-wallet' -o -name '*.tx' | grep -q .; then echo "an input, a signed transaction or a key file is in the record" >> "$L/scrub-check.txt"; rc=1; fi
clean() { sed "s|$N|RECORD|g; s|$NAME.new|$NAME|g; s|$W/|\$W/|g; s|$V/|\$V/|g" "$1"; }
{ echo "\$ python3 -I scripts/scrub_records.py RECORD --map ...   (machine paths rewritten as \$W/, \$V/, \$FW/)"; clean "$L/scrub-run.txt" | tail -n 2
  echo; echo "\$ python3 -I scripts/scrub_records.py RECORD --check-only   (FERRATA_SCRUB_DENY: keystore and PEM contents, mail addresses)"; clean "$L/scrub-check.txt"
  for k in rfp022 rfp022-roles; do echo; echo "\$ ferrata-day1 secrets-check --keys \$W/keys/$k --dir RECORD"; clean "$L/secrets-check-$k.txt"; done
  echo; echo "\$ python3 -I mnemonic-check.py RECORD BIP-39-english.txt   (no run of 12+ wordlist words: the seed phrases' shape)"; clean "$L/mnemonic-check.txt"
  echo; echo "Not copied: any file of \$W/keys, the wallets' storage, the signed Echo's bytes, the release's input (it holds the burn's note)."; } > "$N/scrub.txt"
python3 -I scripts/scrub_records.py "$N" --check-only > /dev/null 2>&1 || rc=1
[ "$rc" = 0 ] || { echo "a check failed: see $L"; tail -n 3 "$L"/*.txt; exit 1; }
rm -rf "$O/rec/testnet041-return-3"; mv "$N" "$R"; echo "record: $R ($(find "$R" -type f | wc -l) files), checks passed"
