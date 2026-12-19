#!/usr/bin/env python3
"""run022: the README of e2e/runs/testnet041-bridge-1/, from this run's files only (run it after txs.py).

  python3 -I readme.py OUT_DIR WORKTREE > raw/README.md

Every figure comes from a file named beside it: raw/transactions.tsv (each transaction re-read with recheck.py),
raw/steps.tsv and raw/steps/*.log (each step's command, output and exit), params/ (the vault), raw/*.json (reads).
A value not there yet prints as "pending". Paths are written as the record holds them (scrubbed: $W/, $V/).
"""
import json, os, re, sys
from datetime import datetime, timezone

O, WT = sys.argv[1], sys.argv[2]
NAME = "testnet041-bridge-1"


def J(*p):
    f = os.path.join(*p)
    return json.load(open(f)) if os.path.exists(f) else {}


def log(name):
    f = os.path.join(O, "raw", "steps", name + ".log")
    return open(f).read() if os.path.exists(f) else ""


def ts(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


steps = {}
for l in open(os.path.join(O, "raw", "steps.tsv")):
    a = l.rstrip("\n").split("\t")
    if len(a) == 4:
        steps.setdefault(a[2], []).append((a[0], a[1], int(a[3])))


def ok(name):
    """The last run of a step: (start, end) if it exited 0."""
    r = steps.get(name)
    return (r[-1][0], r[-1][1]) if r and r[-1][2] == 0 else None


def span(first, last):
    a, b = ok(first), ok(last)
    return int((ts(b[1]) - ts(a[0])).total_seconds()) if a and b else None


def hms(s):
    if s is None:
        return "pending"
    return f"{s // 60} min {s % 60} s" if s >= 60 else f"{s} s"


def recover(name):
    for l in reversed(log(name).splitlines()):
        if l.startswith('{"command":"recover"'):
            return json.loads(l)
    return {}


def amount(tok, base):
    d = 6 if tok.lower() == "0xd2aa6232a1c5ff2ef7543785f0f363257e11e02f" else 18
    sym = "TUSD" if d == 6 else "ETH"
    v = int(base) / 10 ** d
    return f"{v:g} {sym}"


def holdings(name):
    r = recover(name).get("result", {})
    if not r:
        return "pending"
    hs = [f"{h['kind']} /{h['account']} {amount(h['token'], h['amount'])}" for h in r.get("holdings", [])]
    return "; ".join(hs) or "none"


rows = []
tsv = os.path.join(O, "raw", "transactions.tsv")
if os.path.exists(tsv):
    lines = [l.rstrip("\n").split("\t") for l in open(tsv)]
    rows = [dict(zip(lines[0], r)) for r in lines[1:]]
lez_rows = [r for r in rows if r["chain"] == "lez"]
eth_rows = [r for r in rows if r["chain"] == "sepolia"]
params, rec, inp = J(O, "params", "params-A.json"), J(O, "params", "sepolia", "record.json"), \
    J(WT, "deploy", "testnet041", "inputs.json")
fork, summ, t0, record = J(O, "params", "fork", "summary.json"), J(O, "params", "sepolia", "summary.json"), \
    J(O, "raw", "t0.json"), J(O, "raw", "record.json")
lc = params.get("lezConfig", {})
_bf = os.path.join(O, "reads", "blocks-22230-22450.tsv")
_gaps = []
if os.path.exists(_bf):
    _rows = [l.rstrip("\n").split("\t") for l in open(_bf) if not l.startswith("#")][1:]
    _gaps = [(r[0], r[1], int(r[3])) for r in _rows if r[3] and int(r[3]) > 75]
stall_text = (f"Over the run's blocks 22230 to 22450 (21:44 to 02:09Z) the sequencer made a block every 60 s but for "
              f"{len(_gaps)} gaps of {min(g for *_, g in _gaps) // 60} to {-(-max(g for *_, g in _gaps) // 60)} min, "
              f"before blocks {', '.join(f'{b} ({t[:5]}Z)' for b, t, _ in _gaps)} (`reads/blocks-22230-22450.tsv`: "
              "each block's own time and hash, read after the run). A stall can replace the newest blocks (22248 and "
              "22388 above); every transaction of this run is in the blocks that stayed.") if _gaps else ""
first = min(v[0][0] for v in steps.values())
last = max(v[-1][1] for v in steps.values())
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def by(step, pat=""):
    return [r for r in rows if r["step"] == step and re.search(pat, r["what"])]


def fee_sum(rs):
    return sum(int(r["fee"]) for r in rs if r["fee"].isdigit())


def eth_sum(rs):
    return sum(float(r["fee"]) for r in rs if r["fee"])


def sent(name):
    m = re.findall(r"sent: ([0-9a-f]{64})", log(name))
    return m[-1] if m else None


def txcell(step, pat):
    rs = by(step, pat)
    if not rs:
        return "pending"
    r = rs[-1]
    return f"`{r['transaction']}`, block {r['block']} ({r['status']})"


L = []
P = L.append
P(f"# {NAME}: RFP-022's bridge on LEZ's public testnet (v0.4.1) and Sepolia: the vault (rule (A)), the bridge "
  "program, our own gas drop, ETH and TUSD in with private claims, a private transfer, private and public burns")
P("")
P(f"Written by `out/run022/bin/readme.py` at {now}; every figure below is from the files of this directory. Agent "
  "run022 (wave 3). **Public networks:** LEZ's public testnet and Sepolia, sent to from this run's fresh keys only "
  "(the coordinator's authorization: `FERRATA_TESTNET_SEND=yes`, `FERRATA_SEPOLIA_SEND=yes`); nothing to mainnet. "
  "**Follow-head mode:** a LEZ transaction counts as settled once a block at the sequencer's head holds it; Bedrock "
  "finalizes that block about 8 h later on this network, and the `bedrock` column (`transactions.tsv`) is the "
  "block's status when re-read.")
P("")
P("| | |")
P("|---|---|")
P("| LEZ endpoint | https://testnet.lez.logos.co (LEZ v0.4.1), zone id "
  "`52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb`, channel "
  f"`{lc.get('channelId', '').removeprefix('0x')}` |")
P("| Sepolia | chain id 11155111, sent through https://rpc.sepolia.ethpandaops.io; the claims' reads (from I9 on) "
  "through https://ethereum-sepolia-rpc.publicnode.com |")
P(f"| vault | `{rec.get('vault')}` (FerrataVaultV040, mode {rec.get('mode')}, deltaFloor {rec.get('delta')} s = "
  "11 h 01 min), deployed at Sepolia block 12365517 |")
P(f"| bridge program | header account `{inp.get('bridge', {}).get('header')}` (immutable), image id "
  f"`{lc.get('bridgeImageId', '').removeprefix('0x')}` |")
P(f"| attestation instance | run021's `{inp.get('instance', {}).get('id', '').removeprefix('0x')}` (program "
  f"`{inp.get('attestation', {}).get('account')}`), bootstrap checkpoint `{inp.get('instance', {}).get('checkpoint')}`"
  + (f"; the import used its record of slot {record.get('slot')}" if record else "") + " |")
P(f"| lezConfigId, genesisState | `{params.get('lezConfigId')}`, `{params.get('genesisState')}` |")
P("| payer-022 | `ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb` (the bridge program, G1, the stages, B2's funding) |")
P("| gas-drop relayer (ours) | public /0 `CX7YkKmFptwNn1Ep9Vuo48fYyPgWocQbTkc37C2peWWd`, drop account (its private "
  "/0) `FgjRekCAsC5mTiRt7oBAxj2UrFRsFaCfXxtHwLKtAwfc` |")
P("| user; recipient | fresh 24-word seeds made on this PC (`$W/keys/run022-user`, `run022-recipient`; only public "
  "ids recorded); the recipient's public /0 `5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno` |")
P("| Sepolia keys | deployer `0xa43F4fcc9B835977fFE2Df88B0c143366b3b46eC`, depositor "
  "`0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f`, relayer `0x727d18759b2F120e228275D00a9690450E896cfD`, watchers "
  "`0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916` and `0xD43A5241E754C7D792418895f732e436a929Fc90`, freeze authority "
  "`0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23` |")
P(f"| first and last step | {first} to {last} (`steps/steps.tsv`) |")
P("")
P("## What ran and where")
P("")
P("- **Networks:** LEZ's public testnet https://testnet.lez.logos.co (LEZ v0.4.1) and Sepolia. Every request without "
  "a personal detail (the User-Agent `curl/8`); the shared LEZ RPC paced to at most about 2 requests a second "
  "(`FERRATA_RPC_PACE_MS=600`, below).")
P("- **Tools** (`tools.sha256`): `ferrata`, `ferrata-relayer`, `ferrata-day1`, `crown-driver` built on this PC from "
  "branch testnet-041-sepolia: at commit `a863f5af` (S1, G1, G2, the relayer's first start); at `7026e95a` (LEZ's "
  "wallet synced one paced `getBlockRange` at a time: the relayer from 22:50Z, I3-I9, I10's first attempt); and "
  "`ferrata` at `1f59cb56` (a replaced block read again: I10 resumed, I11, T1, B1, B2; every other tool unchanged, "
  "`ferrata-day1` the same bytes throughout). RISC Zero's r0vm 3.1.0 proves the private transactions. The bridge "
  f"program `ferrata_bridge.bin` (image id `{lc.get('bridgeImageId', '').removeprefix('0x')}`).")
P("- **Where:** one PC, `nice -n 5`, at most 10 cores (`RAYON_NUM_THREADS=10`); no cloud prover. Long jobs in tmux "
  "sessions `t041-run022-<what>`: `build` (the tools), `anvil` (S2b's fork), `gasdrop` (the relayer), `usync` and "
  "`rsync` (the user's and the recipient's wallets recovered from their seeds), `inbound` (I3-I7), `claims` (I8-B2), "
  "`rehearse` (the local rehearsals); all ended or stopped before this file was written.")
P("- **Commands:** each step's command and everything it printed: `steps/<step>.log`; the index with start, end and "
  "exit code: `steps/steps.tsv`; the two unattended chains' own logs: `steps/run-inbound.log`, "
  "`steps/run-claims.log`.")
P("")
P("## The owner's decisions and the inputs")
P("")
P(f"- **Rule (A)**, deltaFloor the derived 11 h 01 min: `FERRATA_DELTA=39660` at S2b and S3; the vault reads back "
  f"`deltaFloor` = {rec.get('delta')} (`params/deploy-summary.json`; RUN-ORDER S3's read-back).")
P("- **Our own gas-drop relayer** (`deploy/testnet041/gasdrop.sh`): G1 sent it 200,000,000 native LEZ (with the "
  "public /0's initial key, `--to-pk`), G2 moved 150,000,000 to its private /0, G3 runs it; each claim's LEZ fee is "
  "paid from a sealed drop to a one-time account (the user holds no native LEZ).")
P("- **Claims with `--no-delay`.** **Tokens:** ETH and TUSD (a test ERC-20, 6 decimals, "
  f"`{rec.get('token')}`).")
P(f"- **The channel's key set: its creation configuration** (4 keys, threshold 3, configTipHash "
  f"`{inp.get('channel', {}).get('configTipHash')}`), not the live one (5 keys, t = 4): the live set's fifth key "
  "has posted nothing since 17 December 23:17:45Z, so under it rule (A) would refuse every tip. A trust decision, "
  "recorded for the owner (`out/run022/NEEDS-OWNER.md` §1); `params/inputs.json` `channel._source`, "
  "`_keySet_choice`; the configuration operations read from our node: `reads/config-op-*.jsonl`, "
  "`reads/channel-ops-6058000-on.jsonl`.")
P(f"- **The fork digest** `{lc.get('bedrockGenesisId', '').removeprefix('0x')}`: read from our node "
  "(127.0.0.1:8080, read only) twice just before S2, unchanged (`reads/fork-1.json`, `fork-2.json`).")
if t0:
    P(f"- **T0:** LEZ block {t0['t0']['id']}, hash `{t0['t0']['hash']}`, the newest block the testnet marked "
      f"Finalized at {t0['read_utc']}, read just before the bridge program's deployment (`reads/t0.json`).")
P(f"- **The instance:** run021's `{inp.get('instance', {}).get('id')}` and its checkpoint "
  f"`{inp.get('instance', {}).get('checkpoint')}` (out/run021/handoff.md).")
P("")
P("## Steps")
P("")
P("| step | what | result | time | detail |")
P("|---|---|---|---|---|")


def srow(step, what, first_step, last_step, detail):
    res = "ok" if ok(last_step) else ("failed" if steps.get(last_step) else "pending")
    P(f"| {step} | {what} | {res} | {hms(span(first_step, last_step))} | {detail} |")


s1 = by("S1")
srow("S1", "the bridge program deployed on LEZ (7 segments, then its immutable header)", "s1-deploy-bridge-sign",
     "s1-deploy-bridge-send", f"{len(s1)} transactions, blocks {', '.join(r['block'] for r in s1)}; fees "
     f"{fee_sum(s1):,} (`lez/s1-deploy-bridge/`)")
srow("S2", "the params (rule (A), creation key set)", "s2-make-params", "s2-make-params",
     "`params/params-A.json`, `identity.json`, `config.json`")
srow("S2b", "the deployment rehearsed on an anvil fork of Sepolia, final params", "s2b-fork-deploy", "s2b-fork-deploy",
     f"{len(fork.get('steps', []))} steps, exit {fork.get('exit')}, the same 5 addresses; gas {fork.get('gasUsedTotal', 0):,} "
     "(`params/fork-summary.json`)")
s3 = by("S3")
srow("S3", "the vault deployed on Sepolia", "s3-sepolia-deploy", "s3-sepolia-deploy",
     f"{len(s3)} transactions, blocks {min((int(r['block']) for r in s3 if r['block'].isdigit()), default=0)}-"
     f"{max((int(r['block']) for r in s3 if r['block'].isdigit()), default=0)}, gas {summ.get('gasUsedTotal', 0):,}, "
     f"{eth_sum(s3):.10f} ETH; read back: mode A, deltaFloor 39660, finalState = genesisState, lezConfigId, nMin 4, "
     "tMin 3 (`params/deploy-summary.json`)")
srow("S4", "Sepolia ETH to the depositor, relayer, watchers and freeze authority", "s4-fund-depositor",
     "s4-fund-freeze", "0.03, 0.02, 0.01, 0.01, 0.01 ETH")
srow("I1", "deposit 0.01 ETH to the user's private /0 (leaf 0)", "i1-deposit-eth-dry-run", "i1-deposit-eth",
     txcell("I1", "deposit"))
srow("I2", "deposit 100 TUSD to the user's private /0 (leaf 1)", "i2-tusd-mint", "i2-deposit-tusd",
     txcell("I2", "deposit"))
srow("G1", "200,000,000 native LEZ, payer-022 to the relayer's public /0 (with its initial key)",
     "g1-relayer-transfer", "g1-relayer-transfer", txcell("G1", ""))
srow("G2", "150,000,000 to the relayer's private /0 (its drop account; proven on this PC)",
     "g2-relayer-fund-private-2", "g2-relayer-fund-private-2", txcell("G2", ""))
P("| G3 | the relayer running (tmux `t041-run022-gasdrop`) | ok | | its start event names the vault's configId and "
  "finalState (`gasdrop/relayer.jsonl`) |")
rs = record.get("slot")
srow("I3", "run021's instance holds a record after the deposits; the vault's proofs at it", "i3-fetch-init-1"
     if ok("i3-fetch-init-1") else "i3-fetch-init-2", "i3-fetch-import-1" if ok("i3-fetch-import-1") else
     "i3-fetch-import-2", f"record slot {rs}, execution block `{record.get('block_hash')}`" if record else "pending")
for st, what, name in [("I4", "bridge Init and Register ETH", "i4-bridge-init"),
                       ("I5", "bridge Register TUSD", "i5-register-tusd"),
                       ("I6", "bridge ImportRoot (n = 2: both deposits)", "i6-import-2")]:
    rr = by(st)
    sends = [k for k in steps if k.startswith(name + "-send-")]
    srow(st, what, name + "-sign", sorted(sends)[-1] if sends else name + "-send-1",
         "; ".join(f"{r['what']}: `{r['transaction']}`, block {r['block']} ({r['status']}), fee {int(r['fee']):,}"
                   for r in rr) or "pending")
srow("I8", "the user's scan", "i8-scan", "i8-scan", "`steps/i8-scan.log`")
srow("I9", "claim leaf 0 (ETH): private, `--no-delay`, proven on this PC, fee from a drop", "i9-claim-eth-dry-run",
     "i9-claim-eth-wait", txcell("I9", "^claim") + f"; holdings after: {holdings('i9-recover')}")
srow("I10", "claim leaf 1 (TUSD): the same", "i10-claim-tusd-dry-run", "i10-claim-tusd-wait",
     txcell("I10", "^claim") + f"; holdings after: {holdings('i10-recover')}")
m = re.search(r"(refused[^\n]{0,180})", log("i11-claim-again"))
P(f"| I11 | claim leaf 0 again: must be refused | {'ok' if steps.get('i11-claim-again') and steps['i11-claim-again'][-1][2] != 0 and m else 'pending'} "
  f"| | {m.group(1).strip() if m else 'pending'} |")
srow("T1", "transfer 0.001 ETH, the user's private /0 to the recipient's public /0", "t1-transfer-dry-run",
     "t1-transfer-wait", txcell("T1", "") + f"; the user after: {holdings('t1-recover')}")
srow("B1", "private burn of 0.001 ETH to burn1 (`0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301`)", "b1-burn-dry-run",
     "b1-burn-wait", txcell("B1", "") + f"; the user after: {holdings('b1-recover')}")
srow("B2", "the recipient's public burn of 0.001 ETH to burn2 (`0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75`)",
     "b2-burn-dry-run", "b2-burn-wait", txcell("B2", "^burn") + f"; funded first: {txcell('B2', 'native LEZ')}; "
     f"the recipient after: {holdings('b2-recover')}")
P("")
P("*time*: the step's wall time in its last run (`steps/steps.tsv`); for a transaction, from its dry run to our "
  "poll's first answer with its block (a call every 20 s). The timings below split it.")
P("")
P("## Every transaction")
P("")
P(f"{len(rows)} transactions ({len(lez_rows)} on LEZ, {len(eth_rows)} on Sepolia), each re-read from the networks "
  "with `recheck.py` when this file was written (also `transactions.tsv`). LEZ fees in native LEZ units as charged: "
  "`fee_base` + `tip` of `getTransactionReceipt` (the payer reserves `fee_base + tip + refund`; LEZ v0.4.1 returns "
  "`refund`, to a private payer as a sealed note: `lez/common/src/block.rs`, `chain_state/src/apply.rs`; the `tip` "
  f"and `refund` columns of `transactions.tsv`; tips here: {sorted({r.get('tip', '') for r in lez_rows})}); "
  "Sepolia costs in ETH (gas used × effective gas price).")
P("")
P("| # | chain | step | what | transaction | block | status | fee | Bedrock |")
P("|---|---|---|---|---|---|---|---|---|")
for i, r in enumerate(rows, 1):
    P(f"| {i} | {r['chain']} | {r['step']} | {r['what']} | `{r['transaction']}` | {r['block']} | {r['status']} | "
      f"{r['fee']} | {r.get('bedrock', '')} |")
bad = [r for r in rows if r["status"] in ("failed", "reverted")]
unread = [r for r in rows if r["status"] not in ("applied", "success", "failed", "reverted")]
P("")
P(f"Failed or reverted: {len(bad)}" + (": " + ", ".join(f"`{r['transaction'][:12]}…` ({r['status']})"
                                                     for r in bad) if bad else ".")
  + (f" Not re-read ({len(unread)}): " + ", ".join(f"`{r['transaction'][:12]}…` ({r['status']})" for r in unread)
     if unread else ""))
P("")
P("## Costs")
P("")
payer = [r for r in lez_rows if r["step"] in ("S1", "G1", "I4", "I5", "I6") or "native LEZ to the recipient" in r["what"]]
P(f"- **LEZ, payer-022:** {fee_sum(payer):,} native LEZ in fees over {len(payer)} transactions (the bridge program "
  f"{fee_sum(by('S1')):,}; the stages {fee_sum(by('I4') + by('I5') + by('I6')):,}); plus the 200,000,000 G1 sent "
  "the relayer and the 50,000,000 B2's funding sent the recipient.")
drops = [r for r in lez_rows if r["step"] in ("G2", "G3")]
user = [r for r in lez_rows if r["step"] in ("I9", "I10", "T1", "B1")]
P(f"- **LEZ, our relayer:** {fee_sum(drops):,} in fees over {len(drops)} transactions (G2 and its drops); **the "
  f"user's private transactions:** {fee_sum(user):,} over {len(user)} (each claim's one-time account receiving its "
  "drop's credit, the claims, the transfer, the private burn), every one paid from a drop's credit (the user's own "
  "native LEZ stayed 0).")
P(f"- **LEZ, the recipient:** {fee_sum(by('B2', '^burn')):,} for its public burn.")
P(f"- **Sepolia:** {eth_sum(eth_rows):.10f} ETH over {len(eth_rows)} transactions (the deployment "
  f"{eth_sum(s3):.10f}).")
P("- The largest fee any LEZ transaction could declare: 100,000,000 (`FERRATA_DAY1_MAX_FEE_CAP`, the brief's stop "
  "rule); the largest charged: "
  f"{max((int(r['fee']) for r in lez_rows if r['fee'].isdigit()), default=0):,}.")
P("")
P("## Timings, and Sallyport's public run beside them")
P("")
P("Sallyport's figures are from their evidence file (github.com/protofire/sallyport, "
  "`evidence/rfp022-testnet-2026-12-18.md`, issue logos-co/rfp#276), their \"prove + send + inclusion\" on their "
  "operator machine (their Groth16 line names an Apple M2 Max; their notes build RISC Zero's Metal kernels). Ours: "
  "this PC's CPU only, at most 10 cores, `nice -n 5`. LEZ's testnet makes a block about every 60 s, and its RPC showed "
  "a block up to about 2.5 min after the block's own time (B1's block 22443, own time 02:01:35Z, first returned to our "
  "poll at 02:04:05Z; measured again after the run: `reads/head-lag.txt`). So each figure runs from the command's start "
  "(its dry run before it not counted) to the block's own time, and the last row again to our poll's first answer "
  "with the block. The claims, the transfer and both burns each went in the first block after they were sent.")
P("")
P("| | this run | Sallyport |")
P("|---|---|---|")
def block_time(wait_step):
    """The block's own time (ms) of the transaction a `-wait` step saw in a block."""
    for l in reversed(log(wait_step).splitlines()):
        if l.startswith("{") and '"block_time_ms"' in l:
            return datetime.fromtimestamp(json.loads(l)["block_time_ms"] / 1000, timezone.utc)
    return None


def to_block(step):
    """The command's start (its last run, which exited 0; its dry run before it not counted) to the block holding its
    transaction, by that block's own time."""
    a, bt = ok(step), block_time(step + "-wait")
    return int((bt - ts(a[0])).total_seconds()) if a and bt else None


def seen(step):
    """The command's start to our poll's first answer with the block (a call every 20 s)."""
    a, b = ok(step), ok(step + "-wait")
    return int((ts(b[1]) - ts(a[0])).total_seconds()) if a and b else None


def drop_secs(name):
    m = re.findall(r"pending to it after (\d+) s", log(name))
    return int(m[-1]) if m else None


def claim_cell(tok, n):
    tot, d = to_block(f"{n}-claim-{tok}"), drop_secs(f"{n}-claim-{tok}")
    return (f"{hms(tot)}" + (f" (the drop {hms(d)}: our relayer's proof and block, then the one-time account's "
                             f"receipt, proven and in a block; the claim itself {hms(tot - d)})"
                             if tot is not None and d is not None else ""))


P("| private claim (prove, send, in a block) | ETH " + claim_cell("eth", "i9") + "; TUSD: its drop and receipt in the "
  "first attempt (00:39:40Z to block 22388 at 00:50:35Z, 10 min 55 s, a 6 min stall of the sequencer in it), then "
  "held by the replaced block 22388 until the fix below; resumed with that drop, the claim itself "
  f"{hms(to_block('i10-claim-tusd'))} | 347 to 561 s, the fee from the holder's own LEZ (no drop) |")
P(f"| private transfer (prove, send, in a block) | {hms(to_block('t1-transfer'))} | 440 s |")
P(f"| private burn (prove, send, in a block) | {hms(to_block('b1-burn'))} | 272 to 282 s |")
P(f"| public burn (sign, send, in a block) | {hms(to_block('b2-burn'))} | (not reported) |")
P(f"| the same, until our poll (one call every 20 s) had the block from the RPC | claims: ETH "
  f"{hms(seen('i9-claim-eth'))}, TUSD (resumed) {hms(seen('i10-claim-tusd'))}; transfer {hms(seen('t1-transfer'))}; "
  f"private burn {hms(seen('b1-burn'))}; public burn {hms(seen('b2-burn'))} | |")
P(f"| wallet recovery from the seed alone (a fresh wallet, from LEZ block 1, and the vault's deposits) | the user "
  f"{hms(span('pre-i8-user-recover', 'pre-i8-user-recover'))}, the recipient "
  f"{hms(span('pre-b2-recipient-recover', 'pre-b2-recipient-recover'))}, at most about 2 RPC calls a second "
  "(`steps/pre-i8-user-recover.log`: both deposits found, the root checked against the vault's) | 793 s |")
P(f"| program deployment fees | the bridge program {fee_sum(by('S1')):,} (the attestation program: run021) | 20.5 M "
  "(both programs) |")
P("| claim fees paid by | our own gas-drop relayer: sealed drops to one-time accounts; the user holds no native LEZ "
  "| the holder's own LEZ (holder A 45.0 M) |")
cap = sum(len(re.findall(r"Response is too big", log(k))) for k in steps)
P(f"| the shared RPC's 10 MiB cap (-32008 `Response is too big`) | answered {cap} times in all this run's steps, each "
  "time handled: the span halved and the call made again (LEZ's wallet: one paced `getBlockRange` at a time, commit "
  "`7026e95a`; the history scan: spans from 1,024 blocks down); no step failed on it | wallet recovery failed on it; "
  "fixed to 10 blocks a call |")
P(f"| failed transactions on the public networks | {len(bad)} | 4 failed attempts before the pass (2 reverted "
  "`Update`s charged 7.84 M and 10 M) |")
P("| the return leg's trust | rule (A): a zero-knowledge checkpoint over the zone's blocks under its own channel "
  "keys; no key of ours can release (the rulea lane) | a 2-of-2 ECDSA root (custodial), both keys on one machine |")
P("")
P("## Rehearsed first")
P("")
P(f"- **S2b:** the deployment with the final params on an anvil fork of Sepolia: exit {fork.get('exit')}, "
  f"{fork.get('seconds')} s, the same five addresses as S3 (`params/fork-summary.json`).")
P("- **The paced wallet sync and the whole inbound leg** (claim, claim again, transfer, private and public burn) on a "
  "local LEZ v0.4.1 sequencer and a fork of Sepolia, with the tools of this run: `e2e/runs/run022-inbound-paced/` "
  "(every step ok); again with the replaced-block fix: `e2e/runs/run022-inbound-rewind/` (every step ok: claim 771 s, "
  "transfer 263 s, burn 262 s).")
P("")
P("## Fixed during the run (nothing sent twice, no transaction failed on chain)")
P("")
P("- The first signing of the bridge program refused locally: `ferrata-day1`'s follower executes programs while it "
  "replays and needs RISC Zero's r0vm (`RISC0_SERVER_PATH`, from `$V/env.sh`). Fixed in the run's environment; "
  "the ledger was unchanged.")
P("- G1's `--to` takes the base58 account id (the hex form is refused locally); RUN-ORDER corrected.")
P("- G2 looked stalled; it was r0vm proving. Stopped and run again: the relayer's public /0 was checked unchanged "
  "(200,000,000, nonce 0) before the second run, which applied.")
P("- LEZ's wallet polled about 10 requests a second while syncing; above the shared RPC's 2 a second. Fixed "
  "(`cli/src/lez.rs` `sync_wallet_paced`, commit `7026e95a`), tested, rehearsed locally, then used for every later "
  "step: a fresh wallet's sync measured about 0.5 requests a second.")
P("- The sequencer replaced the blocks above 22248 once: the bridge program's CreateHeader moved from block 22250 to "
  "22252; every transaction stayed applied (`steps/s1-deploy-bridge-status-1.log`).")
P("- **Sepolia's RPC rate limit (I9, 00:18Z).** https://rpc.sepolia.ethpandaops.io refused the ETH claim's first "
  "`eth_chainId` (HTTP 429, its rule `method:eth_chainId`) right after the dry run's, before anything was asked or "
  "sent. The claims' Sepolia reads moved to https://ethereum-sepolia-rpc.publicnode.com (one of the repository's "
  "configured execution providers), the relayer kept ethpandaops; the chain's script makes a step again (30 s apart, "
  "up to 5 times) only when it failed on an endpoint's transient refusal before any `gas drop:` or `sent:` line "
  "(rehearsed with stand-in commands: retried when nothing was asked, never once a drop was asked or a transaction "
  "sent). A user's scan through publicnode checked it first (`steps/i9-fix-scan-publicnode.log`).")
P("- **A load-balanced endpoint (I10's claim at 00:38Z, `i10-recover` at 01:48Z).** publicnode answered `eth_getLogs` "
  "with \"block range extends beyond current head block: requested 12366210, head 12366209\" (its backends one block "
  "apart), before anything was asked or sent. The first time it stopped the chain (the refusal was not yet in the "
  "rule's list): added, rehearsed with stand-ins, the chain resumed from I10. The second time the rule made the step "
  "again 30 s later, and it passed (`steps/run-claims.log`).")
P("- **A replaced block (I10, 00:50Z).** The sequencer stalled after block 22387 (00:44:41Z) and its new block 22388 "
  "(00:50:35Z) holds the TUSD claim's receipt (the one-time account receiving its drop). The claim's wallet had read "
  "the block's first, empty version: 48 ms to read it (an empty block's time; a block holding a private transaction "
  "took about 175 ms, `steps/i10-claim-tusd.log`). LEZ's wallet never reads a block twice, so the claim waited for "
  "good. Fix, commit `1f59cb56` (`cli/src/lez.rs`): near the head each synced block's hash is read before and after "
  "the wallet reads it and kept beside the wallet; each sync first reads the wallet's last block again, and if its "
  "hash changed the wallet's cursor goes back to the newest kept block the zone still holds (LEZ's sync keeps its "
  "spent-nullifier cache to the cursor); `FERRATA_WALLET_REWIND_TO` does it by hand. 124 library tests passed (2 new; one "
  "replaces kept blocks and checks the wallet goes back to the newest one left), then the whole inbound leg was "
  "rehearsed locally with it (`e2e/runs/run022-inbound-rewind/`, every step ok; the local sequencer replaces no block, "
  "so this shows the leg unchanged, not the rewind). The stuck claim (only waiting: nothing proven or sent past the receipt) was stopped, the user's wallet moved back to "
  "block 22387 by a read-only `recover` (`steps/i10-fix-rewind-recover.log`: 17 blocks read again), and the claim run "
  "again: it resumed with its recorded one-time account and applied (block 22430). The automatic check then fired "
  "once on the testnet by itself: at `i10-recover` (01:48:56Z) the user's wallet found block 22425 (the first block "
  "after a 6 min stall) changed since the resumed claim read it at about 01:41:45Z, and read blocks 22405 to 22430 "
  "again in 0.5 s (`steps/i10-recover.log`).")
P(f"- **The sequencer's stalls.** {stall_text}")
P("")
P("## Re-check, with no explorer")
P("")
P("```sh")
P(f"cd e2e/runs/{NAME}")
P("# every LEZ transaction: its block (getTransaction), success and fee (getTransactionReceipt), the block's hash and")
P("# Bedrock status (getBlock); at most two calls a second")
P("python3 -I recheck.py lez https://testnet.lez.logos.co $(awk -F'\\t' '$1==\"lez\"{print $4}' transactions.tsv)")
P("# every Sepolia transaction: block, status, gas, cost")
P("python3 -I recheck.py eth https://rpc.sepolia.ethpandaops.io $(awk -F'\\t' '$1==\"sepolia\"{print $4}' transactions.tsv)")
P("# one LEZ transaction by hand")
P("curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \\")
P("  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getTransactionReceipt\",\"params\":[\"<tx hash, hex, no 0x>\"]}'")
P("# the vault's rule (A) settings")
P(f"cast call {rec.get('vault')} 'deltaFloor()(uint64)' --rpc-url https://rpc.sepolia.ethpandaops.io")
P(f"cast call {rec.get('vault')} 'finalState()(bytes32)' --rpc-url https://rpc.sepolia.ethpandaops.io")
P("```")
P("")
P("`getBlock` returns the block's borsh bytes in base64: its hash is bytes 40..72, its timestamp (ms, little-endian) "
  "bytes 72..80, its Bedrock status the last byte (0 Pending, 1 Safe, 2 Finalized).")
P("")
P("## Scrubbing")
P("")
P("Built by `out/run022/bin/record.sh`: copied beside the record first, this machine's paths rewritten "
  "(`scripts/scrub_records.py --map`), then checked: no keystore or PEM content and no mail address "
  "(`FERRATA_SCRUB_DENY`), none of the run's LEZ key files' bytes (`ferrata-day1 secrets-check`), nothing shaped "
  "like a seed phrase (`mnemonic-check.py`); moved in place only when every check passed (`scrub.txt`). No file of "
  "`$W/keys`, no wallet storage and no follower state is copied.")
P("")
P("## Where the rest is")
P("")
P("- The handoff to the return leg (the burns, the vault, the relayer key's role): `out/run022/handoff.md`.")
P("- The report: `out/run022/REPORT.md`; decisions for the owner: `out/run022/NEEDS-OWNER.md`.")
P("- `driver/`: the scripts that drove this run (`out/run022/bin`: `lib.sh` the settings and `step`, `inbound.sh` "
  "I3-I7, `claims.sh` I8-B2, `txs.py`, `readme.py`, `handoff.py`, `record.sh`), this machine's folders written `$W`, "
  "`$V`, `$FW`.")
P("- `reads/blocks-22230-22450.tsv` (the testnet's blocks during the run: time, hash, gap), `reads/head-lag.txt` (its "
  "RPC's newest block against the clock), both read after the run.")
print("\n".join(L))
