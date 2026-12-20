#!/usr/bin/env bash
# returnrun: the run's record, e2e/runs/testnet041-return-1/ in the worktree (branch testnet-041-rulea), from
# out/returnrun/. Re-runnable: made again from scratch beside the old one, moved in place only when every check passed.
#   README.md          written by hand from these files (out/returnrun/raw/README.md, copied)
#   transactions.tsv   every vault transaction of the public run (the driver's), and the Echo on LEZ
#   probes.tsv         every expected refusal checked on the public vault (eth_call), and the executor's on the real span
#   steps/             the driver's log, each step's log, its kept values (vars.sh: public values only), progress
#   proofs/            the candidate's and the finalisation's: guest meta (journal, Y, support, sizes), prove steps (times),
#                      exec output (cycles), journal and seal (both public in the calldata); inputs only as sha256 and size;
#                      the releases' plan output, request, journal and seal (never their inputs: a release input holds
#                      the burn's note)
#   reads/             support and watch outputs, the Echo's stage and status (hash, nonce: no key), the node's views
#   negative/          the short-support inputs' meta and the guest's panic (the real span); public-probes/: the
#                      read-only probes run by hand on the public vault (bin/probes-public.sh)
#   rehearsals/        the fork (real vault) and stand-in rehearsals' logs, probes and transactions
#   driver/            the scripts and configs that drove it, this machine's folders written $W, $V, $FW
#   tools.sha256       the binaries and guests used
# Then: paths scrubbed (scripts/scrub_records.py), keys checked absent (ferrata-day1 secrets-check), no seed phrase's
# shape (mnemonic-check.py); all recorded in scrub.txt. Exit 1 if a check fails (the old record is left as it was).
set -uo pipefail
W=$W; V=$V; O=$W/out/returnrun; WT=$V/wt-testnet041-rulea
NAME=testnet041-return-1; R="$WT/e2e/runs/$NAME"; N="$R.new"; RUN=$O/run; BIN=$W/tmp/returnrun/bin
rm -rf "$N"; mkdir -p "$N"/{steps,proofs,reads,negative,rehearsals,driver}
cp "$O/raw/README.md" "$N/README.md" 2>/dev/null
# ---- the public run
for f in transactions.tsv probes.tsv balances.tsv; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/$f"; done
cp "$RUN/driver.log" "$RUN/progress.txt" "$RUN/vars.sh" "$N/steps/" 2>/dev/null
[ -f "$RUN/driver.out" ] && cp "$RUN/driver.out" "$N/steps/"
cp "$RUN/logs/"*.log "$N/steps/" 2>/dev/null
ls "$RUN/state" 2>/dev/null | while read -r s; do printf '%s\t%s\n' "${s%.done}" "$(cat "$RUN/state/$s")"; done > "$N/steps/steps-done.tsv"
[ -f "$RUN/probes.log" ] && cp "$RUN/probes.log" "$N/steps/probes-raw.log"
for p in cand final; do
  d=$RUN/$p; [ -d "$d" ] || continue; mkdir -p "$N/proofs/$p"
  cp "$d/checkpoint-a.json" "$d/checkpoint-a.steps.txt" "$N/proofs/$p/" 2>/dev/null
  cp "$d/checkpoint-a.prove/exec.out" "$N/proofs/$p/exec.out" 2>/dev/null
  cp "$d/checkpoint-a.prove/receipts/journal.hex" "$d/checkpoint-a.prove/receipts/seal.hex" "$N/proofs/$p/" 2>/dev/null
  for f in lez.out l1.out node.out build.out; do [ -f "$d/$f" ] && cp "$d/$f" "$N/proofs/$p/"; done
  [ -f "$d/lez/calls.json" ] && cp "$d/lez/calls.json" "$N/proofs/$p/lez-calls.json"
  [ -f "$d/view/node-view.json" ] && cp "$d/view/node-view.json" "$N/proofs/$p/node-view.json"
  ( cd "$d" && sha256sum checkpoint-a.input lez/blocks.txt 2>/dev/null; stat -c '%s %n' checkpoint-a.input lez/blocks.txt 2>/dev/null ) > "$N/proofs/$p/inputs.sha256"
done
if [ -d "$RUN/release" ]; then
  mkdir -p "$N/proofs/release"
  for n in b1 b2; do
    for f in "$n.plan.json" "$n.call.json" "$n.request.json" "$n.json" "$n.steps.txt" "$n.calldata"; do [ -f "$RUN/release/$f" ] && cp "$RUN/release/$f" "$N/proofs/release/"; done
    cp "$RUN/release/$n.prove/exec.out" "$N/proofs/release/$n.exec.out" 2>/dev/null
    cp "$RUN/release/$n.prove/receipts/journal.hex" "$N/proofs/release/$n.journal.hex" 2>/dev/null
    cp "$RUN/release/$n.prove/receipts/seal.hex" "$N/proofs/release/$n.seal.hex" 2>/dev/null
    ( cd "$RUN/release" && sha256sum "$n.input" 2>/dev/null; stat -c '%s %n' "$n.input" 2>/dev/null ) >> "$N/proofs/release/inputs.sha256"
  done
fi
for f in watch.log echo-status.out node-info.json; do [ -f "$RUN/$f" ] && cp "$RUN/$f" "$N/reads/"; done
[ -d "$RUN/echo-store/tx/bridge-echo" ] && { mkdir -p "$N/reads/echo-stage"; cp "$RUN/echo-store/tx/bridge-echo/"*.json "$N/reads/echo-stage/"; }
[ -f "$RUN/sup/ops.jsonl" ] && cp "$RUN/sup/ops.jsonl" "$N/reads/channel-ops.jsonl"
[ -f "$RUN/sup/windows.jsonl" ] && cp "$RUN/sup/windows.jsonl" "$N/reads/channel-scan-windows.jsonl"
# ---- the executor's refusals on the real span
for m in 1 2; do
  for f in short-$m.json short-$m.build.out short-$m.exec.err; do [ -f "$RUN/probe-short/$f" ] && cp "$RUN/probe-short/$f" "$N/negative/"; done
  ( cd "$RUN/probe-short" && sha256sum short-$m.input; stat -c '%s %n' short-$m.input ) >> "$N/negative/inputs.sha256" 2>/dev/null
done
# ---- the read-only probes run by hand on the public vault during W (bin/probes-public.sh: eth_calls only)
if [ -d "$RUN/probes-extra" ]; then
  mkdir -p "$N/negative/public-probes"; cp "$RUN/probes-extra/"*.tsv "$RUN/probes-extra/"*.log "$N/negative/public-probes/" 2>/dev/null
fi
# ---- rehearsals
for r in fork1 standin1; do
  d=$O/rehearse/$r; [ -d "$d" ] || continue; mkdir -p "$N/rehearsals/$r"
  for f in driver.log progress.txt vars.sh transactions.tsv probes.tsv balances.tsv; do [ -f "$d/$f" ] && cp "$d/$f" "$N/rehearsals/$r/"; done
  for p in cand final; do [ -f "$d/$p/checkpoint-a.steps.txt" ] && cp "$d/$p/checkpoint-a.steps.txt" "$N/rehearsals/$r/$p.steps.txt"; done
  for p in cand final; do [ -f "$d/$p/checkpoint-a.prove/exec.out" ] && cp "$d/$p/checkpoint-a.prove/exec.out" "$N/rehearsals/$r/$p.exec.out"; done
done
[ -f "$O/rehearse/anvil/returnrun-standin/record.json" ] && cp "$O/rehearse/anvil/returnrun-standin/record.json" "$N/rehearsals/standin-vault.json"
# ---- the scripts and configs
for f in "$O"/bin/*.sh "$O"/bin/*.py "$RUN/public.conf" "$O"/rehearse/*.conf; do
  [ -f "$f" ] || continue
  sed -e "s|$W\b|\$W|g" -e "s|$V\b|\$V|g" -e "s|$FW\b|\$FW|g" "$f" > "$N/driver/$(basename "$f")"
done
{ echo "# tools built on this PC from testnet-041-rulea (bfe9d9fd: run022's merge; d75355fc: the Echo stage, FERRATA_RELEASE_ROOT)"
  ( cd "$BIN" && sha256sum ferrata ferrata-day1 )
  sha256sum "$V/wt-testnet041-rulea/checkpoint/target/release/ferrata_rule_a" "$V/wt-rt/bridge/target/release/ferrata-e2e" \
    "$V/rt-programs/checkpoint_lez040.bin" "$V/rt-programs/release.bin" | sed "s|$V/|\$V/|"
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
WL=/nix/store/ng7cdn3mbldnxr1sb9dffmh974mh1xdy-coins-bip39-0.12.0/src/wordlist/words/english.txt
python3 -I "$W/out/run022/bin/mnemonic-check.py" "$N" "$WL" > "$O/raw/mnemonic-check.txt" 2>&1 || rc=1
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
