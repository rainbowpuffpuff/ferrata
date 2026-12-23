#!/usr/bin/env python3
"""readme.py: e2e/runs/testnet041-return-1/README.md's text, written to out/returnrun/raw/README.md from the run's own
files (run/, rehearse/). Re-run it at any time: steps not done yet are shown as pending. Reads files only."""
import datetime as dt, glob, json, os, re

O = "$W/out/returnrun"
RUN, FORK, STAND = f"{O}/run", f"{O}/rehearse/fork1", f"{O}/rehearse/standin1"
VA = "0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112"
REL = "0x727d18759b2F120e228275D00a9690450E896cfD"


def read(p, default=""):
    try:
        return open(p).read()
    except OSError:
        return default


def jload(p):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return None


def kv(p):
    out = {}
    for line in read(p).splitlines():
        m = re.match(r"([A-Z_0-9]+)=(.*)", line)
        if m:
            out[m.group(1)] = m.group(2).strip("'\"")
    return out


def tsv(p):
    return [l.split("\t") for l in read(p).splitlines() if l.strip()]


def utc(ts):
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def n(x):
    return f"{int(x):,}"


def dur(s):
    s = int(round(float(s)))
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return (f"{h} h " if h else "") + (f"{m} min " if h or m else "") + f"{sec} s"


def last_json_line(p):
    for line in reversed(read(p).splitlines()):
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    return None


def steps_times(p):
    """prove.sh's steps file: {step: seconds}, and START/DONE times."""
    t = {}
    for line in read(p).splitlines():
        m = re.match(r"(\w+) exit (\d+) ([\d.]+) s", line)
        if m:
            t[m.group(1)] = float(m.group(3))
        m = re.match(r"prove (START|DONE) (\S+)", line)
        if m:
            t[m.group(1)] = m.group(2)
    return t


V = kv(f"{RUN}/vars.sh")
TX = {r[1]: r for r in tsv(f"{RUN}/transactions.tsv")}   # name -> [utc, name, hash, block, time, gas, status]
PROBES = tsv(f"{RUN}/probes.tsv")
done = {os.path.basename(f)[:-5]: read(f).strip() for f in glob.glob(f"{RUN}/state/*.done")}
L = []
w = L.append

w("# testnet041-return-1: the return leg under rule (A) on LEZ's public testnet (v0.4.1) and Sepolia: a candidate "
  "checkpoint, the wait, a beacon, the Echo, the finalisation, two releases")
w("")
w(f"Written by `driver/readme.py` at {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} from the files of "
  "this directory. Agent returnrun (wave 4). **Public networks:** Sepolia, sent to from the relayer key "
  f"`{REL}` only (`FERRATA_SEPOLIA_SEND=yes`); LEZ's public testnet, "
  + ("sent to once: the Echo, from payer-022" if V.get("ECHO_TX") else "to be sent to once, by the Echo step: the Echo, from payer-022 (not sent yet)")
  + " (`FERRATA_TESTNET_SEND=yes`). The coordinator authorized both sends. Nothing went to mainnet. **One unattended driver** (`driver/driver.sh run/public.conf`, tmux "
  "`t041-returnrun-driver`) "
  + ("ran every step." if "done" in done else
     f"runs every step. **This record is a snapshot while it runs: the steps done are those in the table below "
     f"({len(done)} of 20); the driver's last step rewrites this record when the leg ends.**")
  + " It keeps a step file and a log per step, and restarts from its last "
  "finished step. Every vault transaction was first made as an eth_call that had to be accepted. Every expected "
  "refusal was checked the same way (`probes.tsv`). Anything else would have stopped it.")
w("")
w("| | |")
w("|---|---|")
w("| LEZ endpoint | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (127.0.0.1:8080, read only) |")
w("| Sepolia | chain id 11155111, through https://ethereum-sepolia-rpc.publicnode.com |")
w(f"| vault | `{VA}` (FerrataVaultV040, mode A, delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3), run022's (`e2e/runs/testnet041-bridge-1/`) |")
w("| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`; RISC Zero r0vm 3.1.0; Groth16 by RISC Zero's pinned prover image (podman) |")
w("| key set | the channel's creation configuration: `09f5c8bf…`, `491422db…`, `6704e6c2…`, `84691d3d…` (n = 4, t = 3), configTipHash `0x6f10f3ffc213e2d8f161142752e0bcabbe380b76b3904ee333f59c3cdf5f235d` |")
w("| T0, T | T0 = LEZ 21865 (the vault's genesis, run022's); T = 22448, the block of the last burn (B2), inscribed by `6704e6c2` at slot 6,089,881 (19 Dec 02:08:01Z) |")
w("| the burns | B1 (private, LEZ 22443, to `0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301`, the user's wallet) and B2 (public, LEZ 22448, to `0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75`, the recipient's wallet), 0.001 ETH each (run022's handoff) |")
if V.get("NEW"):
    w(f"| the checkpoint | parentState `{V.get('PARENT')}` (the genesis) → newState `{V['NEW']}`; burnRoot `{V.get('BURNROOT')}` over {V.get('BURNCOUNT')} burns |")
w(f"| prover named in the proofs | the relayer `{REL}` (journal word 17: the checkpoint-fee recipient) |")
w("")

w("## Trust")
w("")
w("- **The committee is the zone's 4 founding channel keys, with threshold t = 3.** A tip T counts only once 3 keys "
  "of the set, other than T's producer, have inscribed LEZ blocks after it (after Y, the Echo's block, for the "
  "finalisation). With 4 keys, t(4) = max(1, min(⌈2·4/3⌉, 4 − 1)) = 3, so every key but the producer must sign. "
  "**That is below the proposal's six keys for production.** It is a testnet with four founding operators.")
w("- **It uses the channel's creation configuration, not the live one.** The live configuration has 5 keys (t = 4). "
  "Its fifth key, `431e4ff1…`, inscribed nothing in this run's scan, from LEZ 21826 on. Under the live set, rule (A) "
  "would refuse every tip. That was the owner's decision before the vault was deployed (run022, "
  "`out/run022/NEEDS-OWNER.md` §1). The vault's genesis state binds this set (corrected on 22 December 2026: this line "
  "first named its lezConfigId). The builder refuses any span that contains a "
  "configuration change, and the driver watched for one during the wait (`reads/watch.log`).")
w("- **No key of ours can release anything.** A release needs a seal of the release guest over a burn root of a "
  "finalised checkpoint. A checkpoint is finalised only by two proofs over the zone's blocks under those channel "
  "keys: the candidate, then the finalisation, which echoes a beacon recorded at least W after the candidate. The "
  "vault's image ids, verifier, lezConfigId and genesis are immutable. The relayer key only pays gas, and is named as "
  "the checkpoint-fee recipient. The watchers and the freeze authority can cancel or pause, which delays a release; "
  "they cannot make one. None of the four channel keys is ours.")
w("")

w("## Steps")
w("")
w("| step | what | result | finished (UTC) |")
w("|---|---|---|---|")
what = {
    "preflight": "the vault's mode, delta, genesis and finalState; the relayer's balance; our node",
    "support": "T's support: the first block after T of each key other than T's producer (`driver/support.py`)",
    "cand-build": "LEZ blocks T0..LAST (paced getBlockRange), our node's blocks of their slots, the guest's input, run natively",
    "cand-prove": "the candidate's proof (STARK, p254, Groth16 wrap) on this PC",
    "cand-check": "the vault's verdicts on the proof, as eth_calls",
    "submit": "`submitCandidate(c, prover, seal)` from the relayer; W read back",
    "release-prep": "both releases planned and proven against the candidate's burn root (`FERRATA_RELEASE_ROOT`); refused while it waits",
    "wait-w": "the wait W, with the watchers' checks every 30 min",
    "beacon": "`recordBeacon()`: a nonce nobody knew before its block",
    "echo": "`Echo{nonce}` on LEZ from payer-022 (`ferrata-day1 sign --stage bridge-echo`, `send`, `status`)",
    "support-y": "the support after Y (the Echo's block)",
    "final-build": "LEZ blocks T0..LAST2, the finalisation's input with the beacon's nonce, run natively",
    "final-prove": "the finalisation's proof",
    "final-check": "the vault's verdicts on it, as eth_calls",
    "finalize": "`finalize(beacon, c, seal)` from the relayer",
    "release-wait": "the release delay (120 s), with a release inside it refused",
    "release-b1": "B1's release through the relayer",
    "release-b2": "B2's release through the relayer",
    "replay": "both releases again, refused",
    "done": "",
}
for s, d in what.items():
    if s == "done":
        continue
    w(f"| {s} | {d} | {'ok' if s in done else 'pending'} | {done.get(s, '')} |")
w("")

w("The candidate's input was built at 13:33Z and proven from 13:34:11Z to 14:28:54Z (tmux `t041-returnrun-prove`), "
  "before the driver started at 14:29:16Z; the driver adopted both (the input's sha256 `d0feceb7…`, rebuilt the same "
  "on the fork).")
w("")
w("## Every transaction")
w("")
w("| network | what | transaction | block | block time (UTC) | gas | status |")
w("|---|---|---|---|---|---|---|")
for name in ["submit-candidate", "record-beacon", "finalize", "release-b1", "release-b2"]:
    r = TX.get(name)
    if r:
        w(f"| Sepolia | {name} | `{r[2]}` | {n(r[3])} | {utc(r[4])} | {n(r[5])} | {'1 (success)' if r[6] == '0x1' else r[6]} |")
    else:
        w(f"| Sepolia | {name} | pending | | | | |")
es = read(f"{RUN}/echo-status.out")
m = re.search(r"([0-9a-f]{64}) in-block \(block (\d+)\)", es)
er = jload(f"{RUN}/echo-store/tx/bridge-echo/00.result.json") or {}   # ferrata-day1 send's own record of the receipt
if m:
    gas = f"exec {n(er['gas_exec'])}, storage {n(er['gas_stor'])}" if "gas_exec" in er and "gas_stor" in er else ""
    stt = er.get("status") or "in a block (`reads/echo-status.out`)"
    w(f"| LEZ | the Echo (payer-022, nonce {V.get('NONCE', '')[:18]}…) | `{m.group(1)}` | {m.group(2)} | "
      f"{('settled ' + er['settled_utc']) if er.get('settled_utc') else ''} | {gas} | {stt} |")
else:
    w("| LEZ | the Echo (payer-022) | pending | | | | |")
w("")
w("Re-read any of them without an explorer: `cast receipt <hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com`; "
  "the LEZ one with `getTransactionReceipt` (below).")
if read(f"{RUN}/balances.tsv"):
    w("")
    w("The recipients' balances around their releases (`balances.tsv`, wei):")
    w("")
    for r in tsv(f"{RUN}/balances.tsv"):
        w(f"- {r[0]}: `{r[1]}` {n(r[2])} → {n(r[3])} (+{n(int(r[3]) - int(r[2]))})")
w("")

w("## Proofs: sizes, cycles, times (this PC, 14 threads, nice 5)")
w("")
w("| proof | LEZ blocks in the input (after T0), bytes | input | user cycles | segments | STARK | p254 | Groth16 wrap | seal |")
w("|---|---|---|---|---|---|---|---|---|")
for label, d in [("candidate", f"{RUN}/cand"), ("finalisation", f"{RUN}/final")]:
    st = steps_times(f"{d}/checkpoint-a.steps.txt")
    ex = last_json_line(f"{d}/checkpoint-a.prove/exec.out")
    bk = (jload(f"{d}/checkpoint-a.json") or {}).get("blocks") or {}
    lz = [f"{n(bk['count'])} blocks ({bk['from']}–{bk['to']})", f"{n(bk['bytes'])} B"] if bk.get("count") else ["", ""]
    seal = read(f"{d}/checkpoint-a.prove/receipts/seal.hex").strip()
    if ex and "DONE" in st:
        w(f"| {label} | {', '.join(x.strip() for x in lz)} | {n(ex['input_bytes'])} B | {n(ex['user_cycles'])} | {ex['segments']} | "
          f"{dur(st.get('prove', 0))} | {dur(st.get('p254', 0))} | {dur(st.get('wrap', 0))} | {(len(seal) - 2) // 2} B |")
    else:
        w(f"| {label} | pending | | | | | | | |")
for nme in ["b1", "b2"]:
    st = steps_times(f"{RUN}/release/{nme}.steps.txt")
    ex = last_json_line(f"{RUN}/release/{nme}.prove/exec.out")
    seal = read(f"{RUN}/release/{nme}.prove/receipts/seal.hex").strip()
    if ex and "DONE" in st:
        w(f"| release {nme} | | {n(ex['input_bytes'])} B | {n(ex['user_cycles'])} | {ex['segments']} | {dur(st.get('prove', 0))} | "
          f"{dur(st.get('p254', 0))} | {dur(st.get('wrap', 0))} | {(len(seal) - 2) // 2} B |")
w("")
mx = last_json_line(f"{RUN}/measure/exec.out")
if mx:
    w(f"Measured during the wait to plan the finalisation (executed, not proven): T0..22985 (1,121 LEZ blocks read, "
      f"T0's included, 8,183,447 B) is {n(mx['user_cycles'])} user cycles in {mx['segments']} segments. The blocks after 22484 cost "
      "about 3.7 cycles a byte, not the 36 that `cost.py` measured on spans of public transactions.")
    w("")
w("Each proof covers every LEZ byte from T0. The vault keeps no state between checkpoints but the newState, so each "
  "checkpoint proves the whole span from the genesis it names.")
w("")

w("## Refusals checked on the public deployment")
w("")
w("Each line is an eth_call to the public vault (or its verifier) with the expected error, or the guest in the "
  "executor on the real span. `probes.tsv` lists them in order; `steps/probes-raw.log` has the raw answers.")
w("")
w("| what | expected | got | verdict |")
w("|---|---|---|---|")
for r in PROBES:
    w(f"| {r[1]} | {r[2]} | {r[3]} | {r[4]} |")
for k in (1, 2):
    e = read(f"{RUN}/probe-short/short-{k}.exec.err")
    m = re.search(r"Guest panicked: (.*)", e)
    if m:
        w(f"| support from {k + 1} of the 4 keys (T's producer and {k}), the real span T0..LAST, in the zkVM executor (`negative/short-{k}.*`) | the guest refuses | panic: {m.group(1)} | PASS |")
w("")
extra = sorted(glob.glob(f"{RUN}/probes-extra/*.tsv"))
if extra:
    w("More refusals, run by hand on the public vault while the driver waited (`driver/probes-public.sh STAGE`, "
      "eth_calls only, nothing sent; `negative/public-probes/STAGE.tsv` and `.log`). The watcher's cancel is a dry run: "
      "it shows the watchers could cancel.")
    w("")
    w("| stage | what | expected | got | verdict |")
    w("|---|---|---|---|---|")
    for f in extra:
        for r in tsv(f):
            if len(r) >= 4:
                w(f"| {os.path.basename(f)[:-4]} | {r[0]} | {r[1].replace('|', ' or ')} | {r[2]} | {r[3]} |")
    w("")

w("## Rehearsed first")
w("")
w("- **On my anvil fork of Sepolia, with the real vault** (`rehearsals/fork1/`): the same driver with the relayer "
  "impersonated and FAST=1 (anvil's clock moved over the wait). It rebuilt the candidate's input from the public "
  "zone, byte for byte the one proven (sha256 `d0feceb7…`). It ran cand-check and submitCandidate (status 1, "
  "474,857 gas on anvil), the pending-root refusals, the wait with the watchers' checks, and recordBeacon. It stopped "
  "before the Echo, which may only go to the public zone. The public driver started at 14:29:16Z, 14 s after the "
  "fork's submitCandidate, and sent its own at 14:29:24Z. The fork rehearsed recordBeacon at 14:33:02Z, and the "
  "stand-in run below rehearsed every step end to end by 14:52:26Z; the public driver's later steps can run only "
  "after W ends, at 02:00Z on 20 Dec. One step ran on the public run before any rehearsal of it: release-prep (proofs and "
  "eth_calls only, nothing sent), at 14:29:26–14:32:49Z; the fork then reused its files (14:33:02Z), and the stand-in "
  "run rehearsed it at 14:43:59Z. The Echo's send could not be rehearsed (it may only go to the public zone); its "
  "signing was tested on the public zone at 14:04Z (sign only; the signed bytes were deleted, never sent).")
w("- **End to end on the stand-in zone** (`rehearsals/standin1/`): `ferrata_rule_a standin` builds blocks from a "
  "real public block, inscribed by 4 test keys (t = 3), with crown-synthetic burns. It ran against a stand-in "
  "FerrataVaultV040 (mode A, delta 39,660 s) on a second anvil fork, with real proofs: candidate, submit, the wait "
  "(FAST), beacon, Echo, finalisation, finalize, both releases, and the replays.")
for label, d in [("fork", FORK), ("stand-in", STAND)]:
    t = tsv(f"{d}/transactions.tsv"); p = tsv(f"{d}/probes.tsv")
    if t or p:
        st = "all status 1" if all(r[6] == "0x1" for r in t) else "NOT all status 1"
        w(f"  - {label}: {len(t)} transactions, {st}: {', '.join(r[1] + ' ' + n(r[5]) + ' gas ' + r[6] for r in t)}; "
          f"{sum(1 for r in p if r[4] == 'PASS')} probes PASS, {sum(1 for r in p if r[4] != 'PASS')} not.")
w("")

w("## Beside Sallyport")
w("")
w("- **Trust of the return leg.** Here, a zero-knowledge checkpoint over the zone's own blocks under its channel keys, "
  "two proofs and a wait; no key of ours can release. Sallyport's public run releases against a 2-of-2 ECDSA root, "
  "custodial, both keys on one machine (as read from their evidence file by run022: "
  "`e2e/runs/testnet041-bridge-1/README.md`, its last timing row; not re-checked here).")
_bad = [r[1] for r in TX.values() if r[6] != "0x1"]
w("- **Failed transactions on the public networks:** " + ("none in this run (`transactions.tsv`: every status 1)." if not _bad
  else f"{len(_bad)} not status 1: {', '.join(_bad)} (`transactions.tsv`)."))
w("")
w("## Re-check, with no explorer")
w("")
w("```sh")
w(f"cast call {VA} 'finalState()(bytes32)' --rpc-url https://ethereum-sepolia-rpc.publicnode.com")
if V.get("NEW"):
    w(f"cast call {VA} 'candidates(bytes32)(bytes32,bytes32,uint64,uint32,uint48,uint32,uint64,address)' {V['NEW']} --rpc-url https://ethereum-sepolia-rpc.publicnode.com")
    w(f"cast call {VA} 'burnRootStatus(bytes32)(bool,uint256)' {V.get('BURNROOT')} --rpc-url https://ethereum-sepolia-rpc.publicnode.com")
w("cast receipt <transaction hash> --rpc-url https://ethereum-sepolia-rpc.publicnode.com")
w("curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \\")
w("  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getTransactionReceipt\",\"params\":[\"<the Echo's hash, hex, no 0x>\"]}'")
w("```")
w("")
w("## Files")
w("")
w("- `steps/`: the driver's log (`driver.log`), each step's log, the values it kept (`vars.sh`: public values only), "
  "`steps-done.tsv`.")
w("- `proofs/cand`, `proofs/final`: the guest's meta (journal, Y, support, burn root), the prove steps and their times, "
  "the executor's output (cycles), the journal and the seal; the inputs as sha256 and size only. `proofs/release`: "
  "each release's plan and call (the CLI's JSON), its request, journal and seal; never its input, which holds the "
  "burn's note.")
w("- `reads/`: the channel scan, the watch log, the Echo's stage (hash, nonce; no key) and status.")
w("- `negative/`, `rehearsals/`, `driver/` (this machine's folders written `$W`, `$V`, `$FW`), `tools.sha256`, `scrub.txt`.")
open(f"{O}/raw/README.md", "w").write("\n".join(L) + "\n")
print(f"{O}/raw/README.md: {len(L)} lines")
