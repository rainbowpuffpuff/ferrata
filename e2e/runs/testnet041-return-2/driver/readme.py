#!/usr/bin/env python3
"""readme.py [RUN]: e2e/runs/testnet041-return-2/README.md's text, written to out/return2/raw/README.md from the run's
own files (run/, rehearse/). Re-run it at any time: steps not done yet show as pending. Reads local files only."""
import datetime as dt, glob, json, os, re, sys

W = "$W"
O = f"{W}/out/return2"
RUN = sys.argv[1] if len(sys.argv) > 1 else f"{O}/run"
STAND = f"{O}/rehearse/standin1"
VA = "0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112"
REL = "0x727d18759b2F120e228275D00a9690450E896cfD"
TUSD = "0xd2aa6232a1c5ff2ef7543785f0f363257e11e02f"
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
    if tok.lower() == ETH0:
        return f"{a / 1e18:g} ETH"
    return f"{a / 1e6:g} TUSD"


V = kv(f"{RUN}/vars.sh")
TX = {r[1]: r for r in tsv(f"{RUN}/transactions.tsv")}   # name -> [utc, name, hash, block, time, gas, status]
PROBES = tsv(f"{RUN}/probes.tsv")
BURNS = [dict(zip(tsv(f"{RUN}/burns.tsv")[0], r)) for r in tsv(f"{RUN}/burns.tsv")[1:]] if read(f"{RUN}/burns.tsv") else []
BAL = {r[0]: r for r in tsv(f"{RUN}/balances.tsv")}       # name -> [name, token, recipient, before, after, got, expected]
done = {os.path.basename(f)[:-5]: read(f).strip() for f in glob.glob(f"{RUN}/state/*.done")}
L = []
w = L.append
nb = len(BURNS)
n_eth = sum(1 for b in BURNS if b["token"].lower() == ETH0)
n_priv = sum(1 for b in BURNS if b["kind"] == "private")
rel_done = sum(1 for b in BURNS if f"release-{b['name']}" in done)

w(f"# testnet041-return-2: one checkpoint over {nb} burns, then {nb} releases, under rule (A) on LEZ's public testnet "
  "(v0.4.1) and Sepolia")
w("")
w(f"Written by `driver/readme.py` at {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} from the files of "
  "this directory. Agent return2 (wave 6).")
w("")
w("## Summary")
w("")
w(f"- **What.** The lane volume burned {nb} notes on LEZ's public testnet ({n_eth} of ETH, {nb - n_eth} of the test "
  f"ERC-20 TUSD; {n_priv} private, {nb - n_priv} public), each to its own fresh Sepolia address. "
  + (f"This run released all {nb} under rule (A) with **one** checkpoint" if rel_done == nb and nb else
     f"This run is to release all {nb} under rule (A) with **one** checkpoint")
  + ": a candidate proof, the wait W, a beacon, the Echo on LEZ, the finalisation proof, then one release per burn. "
  f"{rel_done} of {nb} releases are done; {len(TX)} vault transaction{'' if len(TX) == 1 else 's'} sent so far.")
w("- **Whose accounts.** Every account in this record is the owner's test account: the relayer "
  f"`{REL}`, payer-022 (the Echo), the two LEZ wallets that burned (run022's user U and recipient R), and the {nb} "
  "Sepolia recipients (`keys/volume-burn/burn-NN`). No outside user took part.")
w("- **Sends (approved; what was sent is in `transactions.tsv`).** Sepolia: from the relayer only, to the vault only (`FERRATA_SEPOLIA_SEND=yes`): submitCandidate, "
  f"recordBeacon, finalize and {nb} releases. LEZ: the Echo, once, from payer-022 (`FERRATA_TESTNET_SEND=yes`). The "
  "owner approved these on 22 Dec (\"18 more round trips between Sepolia and the LEZ testnet from our test accounts, "
  "some with the test ERC-20\"). Nothing went to mainnet; no freeze, admin or role transaction.")
w("- **The parent.** The vault's finalState before this run was the state at LEZ 22448 "
  "(`e2e/runs/testnet041-return-1/`). The guest takes that state whole; this checkpoint's blocks start at 22449. The "
  "driver rebuilt it from the vault's genesis tip T0 = 21865 by the rule's own extension and checked its digest "
  "against finalState before anything else (`ferrata_rule_a parent`, `steps/preflight.log`).")
w("- **How.** One unattended driver (`driver/driver.sh driver/public.conf`, tmux `t041-return2-driver`), started by "
  "a poller when volume's handoff appeared. It keeps a file per finished step and restarts from the last one. Every "
  "vault transaction was first made as an eth_call that had to be accepted; every expected refusal was checked the "
  "same way (`probes.tsv`). Anything else stops it. "
  + ("It ran every step." if "done" in done else
     f"**This README is a snapshot while it runs: {len([s for s in done if not s.startswith(('release-', 'probe-'))])} "
     "steps done (`steps/steps-done.tsv`); the driver's last step rewrites it.**"))
w("")
w("| | |")
w("|---|---|")
w("| LEZ | https://testnet.lez.logos.co (LEZ v0.4.1), channel `04`×32; inscriptions read from our own node (read only) |")
w(f"| Sepolia | chain id 11155111, through {SEP} (the CLI's log reads through rpc.sepolia.ethpandaops.io and "
  "eth-sepolia.api.onfinality.io) |")
w(f"| vault | `{VA}` (FerrataVaultV040, mode A, delta 39,660 s, turnSeconds 900 s, nMin 4, tMin 3), run022's |")
w("| guests | checkpoint_lez040 `0x250c31cea8db607a4bb0f130603b3369fde3ffbf1259d59cb53157217e38f34f`, release "
  "`0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`; r0vm 3.1.0; Groth16 by RISC Zero's pinned "
  "prover image |")
if V.get("TIP"):
    w(f"| T, LAST | T = {V['TIP']} (the last burn's block or the first after it inscribed by a key of the set), "
      f"support complete at {V.get('LAST', '?')} |")
if V.get("NEW"):
    w(f"| the checkpoint | parentState `{V.get('PARENT')}` → newState `{V['NEW']}`; burnRoot `{V.get('BURNROOT')}` "
      f"over {V.get('BURNCOUNT')} burns ({V.get('PARENT_BURNS', '?')} before) |")
if V.get("Y"):
    w(f"| Echo | LEZ block Y = {V['Y']}" + (f" (reported in {V['Y_REPORTED']}: the testnet replaced blocks after "
      "reporting it; the driver found it again in the canonical chain)" if V.get("Y_REPORTED") and V["Y_REPORTED"] != V["Y"] else "")
      + f"; support after it complete at {V.get('LAST2', '?')} |")
w("")

w("## Trust")
w("")
w("- **The committee is the zone's 4 founding channel keys, with threshold t = 3.** A tip T counts only once 3 keys "
  "of the set, other than T's producer, have inscribed LEZ blocks after it (after Y, the Echo's block, for the "
  "finalisation). With 4 keys, every key but the producer must sign. **That is below the proposal's six keys for "
  "production.** It is a testnet with four founding operators.")
ops = [json.loads(l) for l in read(f"{RUN}/sup/ops.jsonl").splitlines() if l.strip()]
signers = sorted({o.get("signer", "")[:8] for o in ops if o.get("opcode") == 17})
cfg = sum(1 for o in ops if o.get("opcode") == 16)
w("- **It uses the channel's creation configuration, not the live one.** When the vault was deployed (18 Dec) the live "
  "configuration had 5 keys (t = 4) and its fifth key posted nothing, so the owner chose the creation set (ADR 0068; "
  f"run022). In this run's scan of the channel ({n(len(ops))} ops from slot 6,045,000) the only signers are "
  f"{', '.join('`' + s + '…`' for s in signers)}, and there {'is' if cfg == 1 else 'are'} {cfg} configuration "
  f"op{'' if cfg == 1 else 's'}. The vault's lezConfigId pins the creation set; the builder refuses a span with a "
  "configuration change it is not told of, and the driver watched for one during the wait (`reads/watch.log`).")
FOUNDING = ("09f5c8bf", "491422db", "6704e6c2", "84691d3d")
cmeta, fmeta = jload(f"{RUN}/cand/checkpoint-a.json") or {}, jload(f"{RUN}/final/checkpoint-a.json") or {}
seen = {c["tx"]: c for c in (cmeta.get("configSeen") or []) + (fmeta.get("configSeen") or [])}
approved = os.path.exists(f"{RUN}/owner-approval.txt") and "owner-gate" in done
for c in seen.values():
    added = [k[:8] for k in c["keys"] if k[:8] not in FOUNDING]
    by_added = sum(1 for o in ops if o.get("opcode") == 17 and o.get("signer", "")[:8] in added)
    w(f"- **A configuration change inside the span, seen and not applied.** At L1 slot {n(c['slot'])} (22 Dec, about "
      f"15:48Z; tx `{c['tx'][:8]}…`) the testnet's operators set {len(c['keys'])} keys: the four founding keys and "
      f"besides them {' and '.join('`' + k + '…`' for k in added)}" + (" (the first in the live configuration since 18 Dec, "
      "the second new)" if added == ["431e4ff1", "64314349"] else "") + f"; the posting timeframe ({c['postingTimeframe']} "
      "s) unchanged. ADR 0068 "
      "says a span with a configuration change is refused. "
      + (f"The owner let this one through (the driver read their answer at {done['owner-gate']}; its time and sha256 are in "
         "`steps/owner-gate.log`): " if approved else
         "**The owner's decision is pending (NEEDS-OWNER): nothing was sent before it.** If it is yes: ")
      + "the builder names it (`--config-seen`), checks that it keeps every founding key and the posting timeframe, and "
      "records it in the inputs' metadata as not applied (`configSeen`). The guest's input carries no configuration "
      "change, so the rule's committee stays the four founding keys. Under rule (A) with the channel's new 6-key set a tip "
      "would need 4 keys besides its producer; this run's tips have 3, all founding keys. The keys besides the founding "
      f"ones inscribed {by_added} times in this run's scan. Any other configuration op stops the driver.")
w("- **No key of ours can release anything.** A release needs a seal of the release guest over a burn root of a "
  "finalised checkpoint. A checkpoint is finalised only by two proofs over the zone's blocks under those channel "
  "keys: the candidate, then the finalisation, which echoes a beacon recorded at least W after the candidate. The "
  "vault's image ids, verifier, lezConfigId and genesis are immutable. The relayer key only pays gas, and is named as "
  "the checkpoint-fee recipient. The watchers and the freeze authority can cancel or pause, which delays a release; "
  "they cannot make one. None of the four channel keys is ours.")
w("- **But RISC Zero 3.1.0 accepts forged receipts.** RISC Zero's advisory of 15 December 2026 (GHSA-2hwm-f3w3-mqh4) "
  "says that in RISC Zero 3.1.0 and earlier a prover can forge receipts of every kind. This vault verifies with "
  "RISC Zero's 3.1.0 verifier, so it would also accept a forged checkpoint or release seal. Until the Ethereum side "
  "moves to 3.2.0, the vault's escrow is protected by nobody forging, not by the proofs. The proofs of this record were "
  "made from the zone's public blocks by the guests, and each guest's journal equals the native rule's output over the "
  "same input (`journal_equals_native` in `proofs/*/exec.out`), which anyone can re-run without the proof system.")
w("")

w(f"## The {nb} releases")
w("")
w("Amounts in the token's units; the recipient's balance read before and after its release, in its own token "
  "(`balances.tsv`, base units). Expected: the denomination less the burn fee, the checkpoint fee and the relay fee.")
w("")
w("| # | burn | kind | amount | LEZ burn (block) | Sepolia recipient | release transaction (block) | gas | received | expected |")
w("|---|---|---|---|---|---|---|---|---|---|")
for i, b in enumerate(BURNS, 1):
    t = TX.get(f"release-{b['name']}")
    bal = BAL.get(b["name"])
    tx = f"`{t[2]}` ({n(t[3])})" if t else "pending"
    gas = n(t[5]) if t else ""
    got = units(b["token"], bal[5]) if bal else ""
    exp = units(b["token"], bal[6]) if bal else ""
    w(f"| {i} | {b['name']} | {b['kind']} | {units(b['token'], b['amount'])} | `{b['lezTx'][:16]}…` ({n(b['lezBlock'])}) | "
      f"`{b['recipient']}` | {tx} | {gas} | {got} | {exp} |")
w("")
w("The other vault transactions:")
w("")
w("| what | transaction | block | block time (UTC) | gas | status |")
w("|---|---|---|---|---|---|")
for name in ["submit-candidate", "record-beacon", "finalize"]:
    r = TX.get(name)
    w(f"| {name} | `{r[2]}` | {n(r[3])} | {utc(r[4])} | {n(r[5])} | {'1' if r[6] == '0x1' else r[6]} |" if r else
      f"| {name} | pending | | | | |")
es = read(f"{RUN}/echo-status.out")
m = re.search(r"([0-9a-f]{64}) in-block \(block (\d+)\)", es)
w(f"| the Echo on LEZ (payer-022, nonce `{V.get('NONCE', '')[:18]}…`) | `{m.group(1)}` | {m.group(2)} (LEZ) | | | in a block |"
  if m else "| the Echo on LEZ (payer-022) | pending | | | | |")
bad = [r[1] for r in TX.values() if r[6] != "0x1"]
w("")
w("Failed transactions on the public networks: " + ("none: no vault transaction sent yet." if not TX else
  "none (`transactions.tsv`: every status 1)." if not bad else
  f"{len(bad)}: {', '.join(bad)}."))
w("")

w("## Proofs: sizes and times (this PC, nice 5)")
w("")
w("| proof | input | user cycles | segments (2^20, executor) | STARK on | STARK | p254 | Groth16 wrap (CPU) | seal |")
w("|---|---|---|---|---|---|---|---|---|")
for label, d in [("candidate", f"{RUN}/cand"), ("finalisation", f"{RUN}/final")]:
    st = steps_times(f"{d}/checkpoint-a.steps.txt")
    ex = last_json_line(f"{d}/checkpoint-a.prove/exec.out")
    bk = (jload(f"{d}/checkpoint-a.json") or {}).get("blocks") or {}
    seal = read(f"{d}/checkpoint-a.prove/receipts/seal.hex").strip()
    if ex and "DONE" in st:
        span = f" (LEZ {bk['from']}–{bk['to']})" if bk.get("from") else ""
        w(f"| {label}{span} | {n(ex['input_bytes'])} B | {n(ex['user_cycles'])} | {ex['segments']} | {where(st)} | "
          f"{dur(st.get('prove', 0))} | {dur(st.get('p254', 0))} | {dur(st.get('wrap', 0))} | {(len(seal) - 2) // 2} B |")
    else:
        w(f"| {label} | pending | | | | | | | |")
rel = []
for b in BURNS:
    st = steps_times(f"{RUN}/release/{b['name']}.steps.txt")
    ex = last_json_line(f"{RUN}/release/{b['name']}.prove/exec.out")
    if ex and "DONE" in st:
        rel.append((ex, st, (len(read(f"{RUN}/release/{b['name']}.prove/receipts/seal.hex").strip()) - 2) // 2))
if rel:
    def rng(xs, f=lambda x: x):
        return f(min(xs)) if min(xs) == max(xs) else f"{f(min(xs))}–{f(max(xs))}"
    w(f"| {len(rel)} releases (one each) | {rng([e['input_bytes'] for e, _, _ in rel], n)} B | "
      f"{rng([e['user_cycles'] for e, _, _ in rel], n)} | {rng([e['segments'] for e, _, _ in rel])} | "
      f"{', '.join(sorted({where(s) for _, s, _ in rel}))} | {rng([s.get('prove', 0) for _, s, _ in rel], dur)} | "
      f"{rng([s.get('p254', 0) for _, s, _ in rel], dur)} | {rng([s.get('wrap', 0) for _, s, _ in rel], dur)} | {rng([z for _, _, z in rel])} B |")
w("")
w("Each checkpoint proof covers every LEZ byte after its parent's tip (here 22448). The releases' proofs were made "
  "while the candidate waited, against its burn root (`FERRATA_RELEASE_ROOT`); per-release times are in "
  "`proofs/release/*.steps.txt`.")
if any(steps_times(f).get("gpu") for f in glob.glob(f"{RUN}/*/*.steps.txt")):
    w("")
    w("\"GPU\": the STARK and `identity_p254` steps ran on this PC's GPU (`driver/prove-gpu.sh`: r0vm 3.1.0 built with "
      "CUDA from crates.io, 2^19-cycle segments; `tools.sha256`), the Groth16 wrap on the CPU. Each GPU receipt was "
      "verified against its image id and the expected journal with this lane's own `ferrata-e2e` before it was used, "
      "and the public vault's verifier accepted a GPU seal of each guest before the driver relied on it "
      "(`reads/gpu-check.txt`). The prover falls back to the CPU, step by step, when the GPU is busy or a step fails.")
w("")

w("## Refusals checked on the public deployment")
w("")
w("Each is an eth_call to the public vault with the expected error (`probes.tsv` in order; `steps/probes-raw.log` has "
  "the raw answers). Repeated per burn, they are counted here.")
w("")
w("| what | expected | got | verdict |")
w("|---|---|---|---|")
groups = {}
order = []
for r in PROBES:
    if len(r) < 5:
        continue
    key = re.sub(r"^release \S+ ", "release <burn> ", r[1])
    if key not in groups:
        groups[key] = []
        order.append(key)
    groups[key].append(r)
for key in order:
    rs = groups[key]
    got = sorted({r[3] for r in rs})
    ok = sum(1 for r in rs if r[4] == "PASS")
    w(f"| {key}{f' ({len(rs)} burns)' if len(rs) > 1 else ''} | {rs[0][2].replace('|', ' or ')} | {', '.join(got)} | "
      f"{'PASS' if ok == len(rs) else 'FAIL'}{f' ({ok} of {len(rs)})' if len(rs) > 1 else ''} |")
w("")

w("## Rehearsed first")
w("")
t = tsv(f"{STAND}/transactions.tsv")
p = tsv(f"{STAND}/probes.tsv")
w(f"- **End to end on the stand-in zone** (`rehearsals/standin1/`): `ferrata_rule_a standin` blocks inscribed by 4 "
  "test keys (t = 3), a parent with 2 burns, then 18 synthetic burns (9 ETH, 9 of a stand-in ERC-20; two "
  "denominations each), against a stand-in FerrataVaultV040 (mode A, delta 39,660 s) on my anvil fork of Sepolia, "
  "with real proofs (4 threads) and anvil's clock moved over the waits: "
  + (f"{len(t)} transactions, {'all status 1' if all(r[6] == '0x1' for r in t) else 'NOT all status 1'}; "
     f"{sum(1 for r in p if r[4] == 'PASS')} probes PASS, {sum(1 for r in p if r[4] != 'PASS')} not." if t else "pending."))
w("")
w("## Re-check, with no explorer")
w("")
w("```sh")
w(f"cast call {VA} 'finalState()(bytes32)' --rpc-url {SEP}")
if V.get("BURNROOT"):
    w(f"cast call {VA} 'burnRootStatus(bytes32)(bool,uint256)' {V['BURNROOT']} --rpc-url {SEP}")
w(f"cast receipt <transaction hash> --rpc-url {SEP}")
w("curl -s -H 'Content-Type: application/json' https://testnet.lez.logos.co \\")
w("  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"getTransactionReceipt\",\"params\":[\"<hash, hex, no 0x>\"]}'")
w("```")
w("")
w("## Files")
w("")
w("`burns.tsv` (the burns as volume handed them over; no wallet files), `transactions.tsv`, `balances.tsv`, "
  "`probes.tsv`; `steps/` (the driver's log, each step's log, its kept values); `proofs/` (meta, steps, executor "
  "output, journals and seals; inputs as sha256 and size only, never a release input, which holds the burn's note); "
  "`reads/` (channel scan, watch log, the Echo's stage and status: no key); `rehearsals/`, `driver/` (this machine's "
  "folders written `$W`, `$V`, `$FW`), `tools.sha256`, `scrub.txt`.")
os.makedirs(f"{O}/raw", exist_ok=True)
open(f"{O}/raw/README.md", "w").write("\n".join(L) + "\n")
print(f"{O}/raw/README.md: {len(L)} lines")
