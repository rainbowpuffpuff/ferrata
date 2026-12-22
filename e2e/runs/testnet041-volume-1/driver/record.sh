#!/usr/bin/env bash
# volume: the record e2e/runs/testnet041-volume-1/ in the worktree, built from out/volume/ (re-runnable: made again
# from scratch beside it, then moved in place only when every check passed). From run022's record.sh, changed:
#   README.md          bin/readme.py (written from this folder's files)
#   transactions.tsv   every transaction, re-read with recheck.py (bin/txs.py; no explorer)
#   state/tx/          the ImportRoot stage (bridge-import: stage.json, NN.json, NN.result.json; no key) and, in the
#                      same layout, payer-022's transfers and every queue transaction (written from their records)
#   done/              the queues' done markers (one JSON per claim, burn and funding move, written after the
#                      transaction was read back applied)
#   reads/             the record used by the import, the vault's denominations, the burn recipients (addresses),
#                      the deposits as the other coordinator session logged them (out/trips: deposits.log and the
#                      per-deposit logs), progress.json and handoff.md as handed to return2
#   steps/             every step's command and output (raw/steps/*.log), steps.tsv, the queues' and the inbound
#                      lane's own logs
#   recheck.py, tools.sha256; driver/ (this lane's scripts, machine paths written $W, $V, $FW)
# Then: paths scrubbed (scripts/scrub_records.py), keys checked absent (ferrata-day1 secrets-check over payer-022's
# key folder; the seed phrases' shape; keystore contents), recorded in scrub.txt. Exit 1 if a check fails.
set -uo pipefail
. $W/out/volume/bin/lib.sh
NAME=testnet041-volume-1
R_="$WT/e2e/runs/$NAME"; N="$R_.new"
TR=$W/out/trips/raw
rm -rf "$N"; mkdir -p "$N"/{done,reads/trips,steps,state/tx}
# state/tx/: the layout ferrata-day1 stores a stage in (NN.json: hash, label, signers; NN.result.json: block, status,
# gas, fee), which verify-testnet041.py's recorded-txs and l1-inscription checks read. bridge-import is the ImportRoot as
# ferrata-day1 stored it; transfer-F1..F3 and queue-<task> are written here from this lane's own records (the transfer
# records and transactions.tsv; the done markers), so that the verifier holds each block, outcome and fee to the chain.
[ -d "$S/import-20/tx/bridge-import" ] && { mkdir -p "$N/state/tx/bridge-import"; cp "$S"/import-20/tx/bridge-import/*.json "$N/state/tx/bridge-import/"; }
python3 -I - "$O" "$N/state/tx" <<'PY'
import csv, glob, json, os, sys
O, dst = sys.argv[1:]
tsv = {r["transaction"].lower(): r for r in csv.DictReader(open(os.path.join(O, "raw", "transactions.tsv")), delimiter="\t")}
def bh(x):  # the layout's form: lower-case hex, no 0x (as ferrata-day1 writes it)
    return x.lower().removeprefix("0x") if isinstance(x, str) else x
def put(name, meta, res):
    d = os.path.join(dst, name); os.makedirs(d, exist_ok=True)
    json.dump(meta, open(os.path.join(d, "00.json"), "w"), indent=1)
    json.dump(res, open(os.path.join(d, "00.result.json"), "w"), indent=1)
for n, f in (("F1", "f1-fund-U"), ("F2", "f2-fund-R"), ("F3", "f3-fund-U2")):
    p = os.path.join(O, "raw", f + ".json")
    if not os.path.exists(p):
        continue
    t = json.load(open(p)); h = t["hash"].lower(); r = tsv.get(h, {})
    put(f"transfer-{n}", {"hash": h, "label": r.get("what", n), "signers": [{"account": t["from"], "nonce": str(t["nonce"])}],
                          "written_from": f"raw/{f}.json (ferrata-day1 transfer --record) and transactions.tsv"},
        {"hash": h, "block": int(r["block"]), "block_hash": bh(r.get("block_hash")), "status": "applied", "fee_base": r.get("fee")})
for p in sorted(glob.glob(os.path.join(O, "state", "done", "*.json"))):
    d = json.load(open(p)); fee = d.get("fee") or {}
    put(f"queue-{d['name']}", {"hash": d["tx"], "label": f"{d['name']} ({d['wallet']}): {d['kind']} {' '.join(d['args'])}",
                               "signers": [], "written_from": f"done/{d['name']}.json (bin/q.sh, after recheck.py read it applied)"},
        {"hash": d["tx"], "block": d["block"], "block_hash": bh(d.get("block_hash")), "status": "applied",
         **{k: fee.get(k) for k in ("gas_exec", "gas_stor", "fee_base") if fee.get(k) is not None}})
PY
cp "$S"/done/*.json "$N/done/" 2>/dev/null
for f in record.json denominations-read.txt burn-recipients.tsv f1-fund-U.json f2-fund-R.json f3-fund-U2.json \
         f4-fund-R2.json slots.log changes.log gpu-log-volume.txt burns-recheck-1603Z.txt remark-final.txt balances-1205Z.txt balances-end.txt recover-end-U.txt recover-end-R.txt; do
  [ -f "$O/raw/$f" ] && cp "$O/raw/$f" "$N/reads/"
done
[ -d "$O/fetch/import" ] && { mkdir -p "$N/reads/fetch-import"; cp -r "$O/fetch/import/." "$N/reads/fetch-import/"; }
cp "$TR/deposits.log" "$N/reads/trips/"
cp "$TR"/steps/deposit-*.log "$TR"/steps/b-fund-depositor2.log "$TR"/steps/b-mint-tusd.log "$N/reads/trips/" 2>/dev/null
cp "$TR/eth-addresses.tsv" "$N/reads/trips/" 2>/dev/null
for f in progress.json handoff.md; do [ -f "$O/$f" ] && cp "$O/$f" "$N/reads/"; done
cp "$O"/raw/steps/*.log "$N/steps/"; cp "$O/raw/steps.tsv" "$N/steps/"
for f in q-U.log q-R.log inbound.log topup.log retries.log handoff.log; do [ -f "$O/raw/$f" ] && cp "$O/raw/$f" "$N/steps/run-$f"; done
cp "$O/bin/recheck.py" "$N/"
mkdir -p "$N/driver"
for f in "$O"/bin/*.sh "$O"/bin/*.py; do
  sed -e "s|$W\b|\$W|g" -e "s|$V\b|\$V|g" -e "s|$FW\b|\$FW|g" "$f" > "$N/driver/$(basename "$f")"
done
cp "$S"/tasks-*.tsv "$N/driver/"
mkdir -p "$N/driver/tasks-history"; cp "$O"/raw/tasks-*.before-*.tsv "$N/driver/tasks-history/" 2>/dev/null
[ -d "$O/raw/probe" ] && { mkdir -p "$N/reads/probe"; cp "$O"/raw/probe/* "$N/reads/probe/"; }
{ echo "# the binaries this lane ran (copies of run022's: ferrata at 1f59cb56, ferrata-day1 and seqnet-fund at a863f5af)"
  cat "$O/raw/bin.sha256"
  echo "# the bridge program"; sha256sum "$BRIDGE_BIN" | sed "s|$BRIDGE_BIN|ferrata_bridge.bin|"
  echo "# r0vm 3.1.0 on the CPU (every proof until 16:06Z; after it, whenever the GPU was taken)"
  C0=$V/risc0-home-lez/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm
  sha256sum "$C0" | sed "s|$C0|r0vm|"
  echo "# from 16:06Z RISC0_SERVER_PATH was the launcher (GPU when free, else the CPU r0vm above) and the CUDA r0vm 3.1.0 behind it"
  sha256sum $W/tmp/r0vm-auto/r0vm | sed "s|$W/tmp/r0vm-auto/r0vm|r0vm-auto (launcher script)|"
  sha256sum $W/tmp/r0vm-cuda/bin/r0vm-kcpu | sed "s|$W/tmp/r0vm-cuda/bin/r0vm-kcpu|r0vm-kcpu (CUDA)|"; } > "$N/tools.sha256"
[ -f "$O/raw/transactions.tsv" ] && cp "$O/raw/transactions.tsv" "$N/"
# the checks (bin/check.sh): verify-testnet041.py and leakscan-testnet041.py outputs, paths scrubbed below
for f in verify-volume.txt verify-volume.json leakscan-volume.txt; do
  [ -f "$O/raw/$f" ] && { mkdir -p "$N/checks"; cp "$O/raw/$f" "$N/checks/"; }
done
# its verdict files only; its public/ folder (the 20 MB of public chain data it read) stays out, as in freezes-1 and -2
for f in leakscan.json leakscan.txt; do
  [ -f "$O/raw/leakscan-volume/$f" ] && { mkdir -p "$N/checks/leakscan-volume"; cp "$O/raw/leakscan-volume/$f" "$N/checks/leakscan-volume/"; }
done
[ -f "$O/raw/README.md" ] && cp "$O/raw/README.md" "$N/README.md"
# ---- checks ----
cd "$WT" || exit 1
export FERRATA_SCRUB_DENY='"crypto" *: *\{|"cipher''text"|-----''BEGIN|@gmail\.|@users\.noreply'
{
  echo "\$ python3 -I scripts/scrub_records.py RECORD --map $W/=\$W/ --map $V/=\$V/ --map $FW/=\$FW/   (paths of this machine)"
  python3 -I scripts/scrub_records.py "$N" --map "$WT/=" --map "$W/=\$W/" --map "$V/=\$V/" --map "$FW/=\$FW/" --map "$HOME/=\$HOME/" 2>&1
  echo "(exit $?)"
} > "$O/raw/scrub-run.txt"
rc=0
python3 -I scripts/scrub_records.py "$N" --check-only > "$O/raw/scrub-check.txt" 2>&1 || rc=1
for k in "$LK"; do
  $BIN/ferrata-day1 secrets-check --keys "$k" --dir "$N" > "$O/raw/secrets-check-$(basename "$k").txt" 2>&1 || rc=1
done
WL=/nix/store/ng7cdn3mbldnxr1sb9dffmh974mh1xdy-coins-bip39-0.12.0/src/wordlist/words/english.txt
python3 -I $W/out/run022/bin/mnemonic-check.py "$N" "$WL" > "$O/raw/mnemonic-check.txt" 2>&1 || rc=1
grep -r -l -E '"crypto" *: *\{|"cipher''text"' "$N" > "$O/raw/keystore-check.txt" 2>&1 && rc=1
{
  echo "\$ python3 -I scripts/scrub_records.py RECORD --map ...   (machine paths rewritten as \$W/, \$V/, \$FW/, \$HOME/)"
  sed "s|$N|RECORD|g; s|$W/|\$W/|g; s|$V/|\$V/|g; s|$FW/|\$FW/|g" "$O/raw/scrub-run.txt" | tail -n 3
  echo; echo "\$ python3 -I scripts/scrub_records.py RECORD --check-only   (FERRATA_SCRUB_DENY: keystore and PEM contents, mail addresses)"
  sed "s|$N|RECORD|g; s|$(basename "$N")|$NAME|g" "$O/raw/scrub-check.txt"
  echo; echo "\$ ferrata-day1 secrets-check --keys \$W/keys/rfp022 --dir RECORD   (payer-022's key, the only key file this lane's tools read)"
  cat "$O/raw/secrets-check-rfp022.txt"
  echo; echo "\$ python3 -I mnemonic-check.py RECORD BIP-39-english.txt   (no run of 12+ wordlist words: the seed phrases' shape)"
  cat "$O/raw/mnemonic-check.txt"
  echo; echo "\$ grep -r -l -E (a keystore's crypto object or its cipher text field) RECORD   (no keystore content: the 18 burn recipients' keystores)"
  if [ -s "$O/raw/keystore-check.txt" ]; then sed "s|$N|RECORD|g" "$O/raw/keystore-check.txt"; else echo "(none)"; fi
  echo; echo "Not copied: any file of \$W/keys (key files, keystores, seeds, passwords), the wallets' storage, ferrata-day1's state (its wallet holds payer-022's key)."
} > "$N/scrub.txt"
python3 -I scripts/scrub_records.py "$N" --check-only > /dev/null 2>&1 || rc=1
[ "$rc" = 0 ] || { echo "record: a check failed: $O/raw/scrub-check.txt, secrets-check-*.txt, mnemonic-check.txt, keystore-check.txt; $N left for inspection"; exit 1; }
rm -rf "$R_"; mv "$N" "$R_"
echo "record: $R_ ($(find "$R_" -type f | wc -l) files), checks passed"
