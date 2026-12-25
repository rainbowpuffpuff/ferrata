#!/usr/bin/env python3
"""readme3.py RUN OUT: the page of e2e/runs/testnet041-return-3 from the run's own files. Steps not done yet show as pending. Local files only."""
import datetime as dt, glob, json, os, re, sys

RUN, OUT = sys.argv[1], sys.argv[2]
VA = "0xD29857FbC05f5F928015219C3dD4E2CA1c485d89"
REL = "0x727d18759b2F120e228275D00a9690450E896cfD"
ETH0 = "0x" + "0" * 40
SEP = "https://ethereum-sepolia-rpc.publicnode.com"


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
    t = {}
    for line in read(p).splitlines():
        m = re.match(r"(\w+) exit (\d+) ([\d.]+) s", line)
        if m:
            t[m.group(1)] = float(m.group(3))
        m = re.match(r"prove (START|DONE) (\S+)( \S+ (\d+) threads)?", line)
        if m:
            t[m.group(1)] = m.group(2)
            if m.group(4):
                t["threads"] = m.group(4)
        if line.startswith("made on the GPU"):
            t["gpu"] = True
    return t


def where(st):
    return "GPU" if st.get("gpu") else f"CPU, {st.get('threads', '?')} threads"


def units(tok, amt):
    a = int(amt)
    assert tok.lower() == ETH0
    return f"{a / 1e18:g} ETH"


V = kv(f"{RUN}/vars.sh")
TX = {r[1]: r for r in tsv(f"{RUN}/transactions.tsv")}   # name -> [utc, name, hash, block, time, gas, status]
PROBES = [r for r in tsv(f"{RUN}/probes.tsv") if len(r) >= 5]
rows = tsv(f"{RUN}/burns.tsv")
BURNS = [dict(zip(rows[0], r)) for r in rows[1:]]
BAL = {r[0]: r for r in tsv(f"{RUN}/balances.tsv")}       # name -> [name, token, recipient, before, after, got, expected]
done = {os.path.basename(f)[:-5]: read(f).strip() for f in glob.glob(f"{RUN}/state/*.done")}
b = BURNS[0]
assert len(BURNS) == 1 and b["name"] == "v32b1"
paid = f"release-{b['name']}" in TX and "done" in done
L = []
w = L.append
REPORTED = 28897                                          # the block LEZ first named for the burn (steps/b1-burn-wait.log of bridge-2)
moved = int(b["lezBlock"]) != REPORTED

w("# testnet041-return-3: the first way back through the vault on RISC Zero 3.2.0: one burn on LEZ's public testnet, one release on Sepolia")
w("")
if paid:
    got = units(b["token"], BAL[b["name"]][5])
    w(f"**Status, {done['done'][:10]}: done.** The vault of [`testnet041-bridge-2`](../testnet041-bridge-2/README.md) paid {got} to a fresh "
      f"address on Sepolia for {units(b['token'], b['amount'])} burned privately on LEZ, against one checkpoint under rule (A), with proofs of RISC Zero 3.2.0.")
else:
    w("**Status: running.** The steps done so far are in `steps/steps-done.tsv`; nothing is released yet.")
w("")
w(f"Written by `driver/readme3.py` at {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} from the files of this directory.")
w("")
w("| | |")
w("|---|---|")
w(f"| vault | `{VA}` (FerrataVaultV040, rule (A), delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3) |")
w("| verifier | RISC Zero's own deployment of `RiscZeroGroth16Verifier` 3.2.0, behind a stop whose owner was renounced |")
w("| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release "
  "`0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`: the first vault's, unchanged |")
w("| LEZ | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`\u00d732; inscriptions read from our own node (read only) |")
w(f"| Sepolia | chain id 11155111, through {SEP} |")
w(f"| the burn | {units(b['token'], b['amount'])}, {b['kind']}, LEZ transaction `{b['lezTx']}`, block {n(b['lezBlock'])}, to `{b['recipient']}` |")
if V.get("TIP"):
    w(f"| T, LAST | T = {V['TIP']} (the burn's block or the first after it inscribed by a key of the set), support complete at {V.get('LAST', '?')} |")
if V.get("NEW"):
    w(f"| the checkpoint | parentState `{V.get('PARENT')}` (the vault's genesis, LEZ block 28,394) \u2192 newState `{V['NEW']}`; burnRoot "
      f"`{V.get('BURNROOT')}` over {V.get('BURNCOUNT')} burn |")
if V.get("Y"):
    w(f"| Echo | LEZ block Y = {V['Y']}" + (f" (first reported in {V['Y_REPORTED']}: LEZ replaced its newest blocks afterwards, and the driver "
      "found it again)" if V.get("Y_REPORTED") and V["Y_REPORTED"] != V["Y"] else "") + f"; support after it complete at {V.get('LAST2', '?')} |")
w("")

w("## Every transaction")
w("")
w("| network | what | transaction | block | block time (UTC) | gas | status |")
w("|---|---|---|---|---|---|---|")
for name in ["submit-candidate", "record-beacon", "finalize", f"release-{b['name']}"]:
    r = TX.get(name)
    w(f"| Sepolia | {name} | `{r[2]}` | {n(r[3])} | {utc(r[4])} | {n(r[5])} | {'1 (success)' if r[6] == '0x1' else r[6]} |" if r else
      f"| Sepolia | {name} | pending | | | | |")
m = re.search(r"([0-9a-f]{64}) in-block \(block (\d+)\)", read(f"{RUN}/echo-status.out"))
w(f"| LEZ | the Echo (payer-022, nonce `{V.get('NONCE', '')[:18]}\u2026`) | `{m.group(1)}` | {n(V.get('Y') or m.group(2))} | | | applied |" if m else
  "| LEZ | the Echo (payer-022) | pending | | | | |")
bad = [r[1] for r in TX.values() if r[6] != "0x1"]
w("")
w("The four on Sepolia are sent by the relayer `" + REL + "`, to the vault only. " + ("None failed." if not bad else f"**Failed: {', '.join(bad)}.**"))
if BAL:
    x = BAL[b["name"]]
    w("")
    w(f"The recipient's balance, read before and after (`balances.tsv`): {n(x[3])} \u2192 {n(x[4])} wei, so {units(x[1], x[5])}; expected {units(x[1], x[6])}, "
      "the burned amount less the checkpoint fee and the relay fee.")
w("")

w("## Blocks that LEZ replaced on the way")
w("")
w(f"LEZ first reported the burn in block {n(REPORTED)}, then replaced its newest blocks, as it does before they are final; the burn is in block "
  f"{n(b['lezBlock'])}. The first candidate, built up to block {n(REPORTED)}, therefore held no burn. The driver stopped there: nothing was proven or sent for it "
  "(`proofs/cand-28897-replaced/`). It now asks for each burn's block again before and after it waits (`driver/patch-moved-burns.py`), "
  "and was started again for the block the burn is in." if moved else "It did not.")
w("")
w("The copy of LEZ's state that signs the `Echo` had the same trouble. It was saved right after block 28,864, and LEZ replaced that block later, so the "
  "first try to bring it up to date stopped (`steps/wait-w.log`, 25 December, 04:18Z). With older states beside it, it went back to block 28,851 and followed "
  "the chain, but slowly on a busy PC. The driver was then given the up-to-date copy that our light-client updater keeps of the same chain. "
  "Nothing was signed or sent from the old copy.")
w("")

w("## Proofs: sizes and times (this PC, nice 5)")
w("")
w("| proof | input | user cycles | segments (2^20, executor) | STARK on | STARK | p254 | Groth16 wrap (CPU) | seal |")
w("|---|---|---|---|---|---|---|---|---|")
for label, d, stem in [("candidate", f"{RUN}/cand", "checkpoint-a"), ("finalisation", f"{RUN}/final", "checkpoint-a"), ("release", f"{RUN}/release", b["name"])]:
    st, ex = steps_times(f"{d}/{stem}.steps.txt"), last_json_line(f"{d}/{stem}.prove/exec.out")
    bk = (jload(f"{d}/{stem}.json") or {}).get("blocks") or {}
    seal = read(f"{d}/{stem}.prove/receipts/seal.hex").strip()
    if ex and "DONE" in st:
        span = f" (LEZ {bk['from']}\u2013{bk['to']})" if bk.get("from") else ""
        w(f"| {label}{span} | {n(ex['input_bytes'])} B | {n(ex['user_cycles'])} | {ex['segments']} | {where(st)} | {dur(st.get('prove', 0))} | "
          f"{dur(st.get('p254', 0))} | {dur(st.get('wrap', 0))} | {(len(seal) - 2) // 2} B |")
    else:
        w(f"| {label} | pending | | | | | | | |")
w("")
w("Prover: RISC Zero 3.2.0 (`driver/prove.sh`, `tools.sha256`). \"GPU\": the STARK and `identity_p254` steps ran on this PC's graphics card with r0vm 3.2.0 "
  "built with CUDA from crates.io; each GPU receipt was verified against its image id and the expected journal on the CPU before it was used. Each guest's "
  "journal equals the native rule's output over the same input (`journal_equals_native` in `proofs/*/exec.out`), which anyone can re-run without the proof system.")
w("")

w("## Refusals checked on the public vault")
w("")
w("Each is an eth_call with the expected answer (`probes.tsv` in order; `steps/probes-raw.log` has the raw answers).")
w("")
w("| what | expected | got | verdict |")
w("|---|---|---|---|")
for r in PROBES:
    w(f"| {r[1]} | {r[2].replace('|', ' or ')} | {r[3]} | {r[4]} |")
w("")

ops = [json.loads(l) for l in read(f"{RUN}/sup/ops.jsonl").splitlines() if l.strip()]
signers = sorted({o.get("signer", "")[:8] for o in ops if o.get("opcode") == 17})
cfg = sum(1 for o in ops if o.get("opcode") == 16)
w("## Trust")
w("")
w("- **The committee is the zone's 4 founding channel keys, t = 3**, as for the first vault ([ADR 0068]"
  "(../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)): a block counts once 3 of them, other than its producer, have "
  f"inscribed blocks after it. That is below the proposal's six keys for production. In this run's scan of the channel ({n(len(ops))} operations) the signers are "
  f"{', '.join('`' + s + '\u2026`' for s in signers)}, with {cfg} configuration changes. The testnet's own list has had six keys since 22 December "
  "([`testnet041-return-2`](../testnet041-return-2/README.md)); that change lies before this vault's starting block.")
w("- **No key of ours can release anything.** A release needs a proof over the burn root of a finalised checkpoint, and a checkpoint needs two proofs over the "
  "zone's blocks, the second echoing a beacon recorded after the wait. The relayer key only pays gas. The watchers and the freeze authority can delay a release, not make one.")
w("- **Only our side is on 3.2.0.** RISC Zero's advisory of 15 December says that versions up to 3.1.0 accept forged proofs. This vault's verifier has the fix; "
  "LEZ v0.4.1 still checks private transactions with 3.1.0. A forged private burn that LEZ accepted would be a burn to this vault too, so it is for test tokens only.")
w("- **Every account is ours**, and nothing here has been audited.")
w("")
w("## Check it again")
w("")
w("From public endpoints, with no key; nothing is sent:")
w("")
w("```sh")
w("python3 -I scripts/verify-testnet041.py e2e/runs/testnet041-1 e2e/runs/testnet041-bridge-2 e2e/runs/testnet041-return-3 --expect-delta 39660")
w(f"cast call {VA} 'finalState()(bytes32)' --rpc-url {SEP}")
if V.get("BURNROOT"):
    w(f"cast call {VA} 'burnRootStatus(bytes32)(bool,uint256)' {V['BURNROOT']} --rpc-url {SEP}")
w("```")
w("")
w("## Files")
w("")
w("`burns.tsv` (no wallet files), `transactions.tsv`, `balances.tsv`, `probes.tsv`; `steps/` (the driver's log, each step's log and kept values); `proofs/` (meta, "
  "steps, executor output, journals and seals; inputs as sha256 and size only); `reads/` (channel scan, watch log, the Echo's stage and status); `driver/` "
  "(what differs from [`testnet041-return-2/driver/`](../testnet041-return-2/driver/), this machine's folders written `$W`, `$V`), `tools.sha256`, `scrub.txt`.")
open(OUT, "w").write("\n".join(L) + "\n")
print(f"{OUT}: {len(L)} lines")
