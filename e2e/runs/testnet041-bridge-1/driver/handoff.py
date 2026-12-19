#!/usr/bin/env python3
"""run022: write out/run022/handoff.md for the rulea lane (the return leg), from this run's files only.

  python3 -I handoff.py OUT_DIR WORKTREE > handoff.md

Reads: params/ (the vault's params, its deployment summary and read-back record), the worktree's
deploy/testnet041/inputs.json (key set, T0, instance), raw/transactions.tsv (every transaction re-read by txs.py:
blocks, status, fees), raw/steps/*.log (the burns' notes and counters, the stages' hashes), raw/record.json (the
record the import used), raw/balances-handoff.json (balances read by handoff.sh just before). No secret is read:
key files are named by path only.
"""
import json, os, re, sys
from datetime import datetime, timezone

O, WT = sys.argv[1], sys.argv[2]
W = "$W"


def J(*p):
    f = os.path.join(*p)
    return json.load(open(f)) if os.path.exists(f) else {}


def log(name):
    f = os.path.join(O, "raw", "steps", name + ".log")
    return open(f).read() if os.path.exists(f) else ""


def last_sync(name):
    m = re.findall(r"Synced to block (\d+)", log(name))
    return m[-1] if m else "?"


params = J(O, "params", "params-A.json")
rec = J(O, "params", "sepolia", "record.json")
summ = J(O, "params", "sepolia", "summary.json")
inp = J(WT, "deploy", "testnet041", "inputs.json")
record = J(O, "raw", "record.json")
bal = J(O, "raw", "balances-handoff.json")
tx = {}
tsv = os.path.join(O, "raw", "transactions.tsv")
if os.path.exists(tsv):
    rows = [l.rstrip("\n").split("\t") for l in open(tsv)]
    head = rows[0]
    for r in rows[1:]:
        d = dict(zip(head, r))
        tx.setdefault(d["step"], []).append(d)


def txrow(step, what_re):
    for d in tx.get(step, []):
        if re.search(what_re, d["what"]):
            return d
    return {}


def burn(name):
    """The burn's note as `ferrata burn` printed it, its hash, and its counter."""
    s = log(name)
    out = {}
    for k, pat in [("r", r"note r (0x[0-9a-f]{64})"), ("cout", r"COut (0x[0-9a-f]{64})"),
                   ("sent", r"sent: ([0-9a-f]{64})"), ("counter", r"burn counter (\d+)"),
                   ("receives", r"the recipient receives ([0-9.]+ ETH)"),
                   ("checkpoint_fee", r"the checkpoint fee ([0-9.]+ ETH)"), ("relay_fee", r"relay fee ([0-9.]+ ETH)"),
                   ("burn_fee", r"the burn fee ([0-9.]+ ETH)"), ("fee_payer", r"^fee payer: (.*)$")]:
        m = re.findall(pat, s, re.M)
        out[k] = m[-1] if m else None
    return out


def ms(t):
    return datetime.fromtimestamp(int(t) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else "?"


def blk(d):
    if not d:
        return "pending"
    return f"{d.get('block') or '?'} ({d.get('status', '?')}, Bedrock {d.get('bedrock') or '?'})"


b1, b2 = burn("b1-burn"), burn("b2-burn")
t1, t2 = txrow("B1", "burn"), txrow("B2", "burn 0.001")
vault_tx = next((s for s in summ.get("steps", []) if s.get("step") == "vault"), {})
vrow = next((d for d in tx.get("S3", []) if d["what"] == "vault"), {})
keys = inp.get("channel", {}).get("keys", [])
lc = params.get("lezConfig", {})
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
L = []
P = L.append
P("# Handoff from run022 to the rulea lane: the return leg's inputs")
P("")
P(f"Written {now} by `out/run022/bin/handoff.py` from this run's files (`out/run022/params/`, `raw/transactions.tsv`, "
  "`raw/steps/`), each transaction re-read with `bin/recheck.py` (the testnet's and Sepolia's JSON-RPC, no explorer). "
  "Follow-head mode: LEZ blocks are counted from the sequencer's head; Bedrock finalizes them about 8 h later "
  "(the Bedrock column is that block's status when read).")
P("")
P("## The burns: what the return leg releases")
P("")
P("Both burns are 0.001 ETH (10^15 wei) of the bridge's ETH on LEZ, each to a fresh "
  "Sepolia address made for this run (`$W/keys/run022-burn`, keystores; only the addresses are recorded).")
P("")
P("| | B1: private burn | B2: public burn |")
P("|---|---|---|")
P(f"| LEZ transaction | `{b1['sent'] or 'pending'}` | `{b2['sent'] or 'pending'}` |")
P(f"| LEZ block | {blk(t1)} | {blk(t2)} |")
P(f"| block hash | `{t1.get('block_hash', '')}` | `{t2.get('block_hash', '')}` |")
P(f"| fee (native LEZ, as charged) | {int(t1.get('fee') or 0):,} | {int(t2.get('fee') or 0):,} |")
P("| holder | the user's private /0 (a private account: not shown on the zone) | the recipient's public /0 "
  "`5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno` (= 0x475363e3…0280) |")
P("| Sepolia recipient | burn1 `0x2E7C6Bdd9D5F77DDdbA0Ed1263D6c39687B5D301` | burn2 "
  "`0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75` |")
P(f"| note r | `{b1['r']}` | `{b2['r']}` |")
P(f"| COut | `{b1['cout']}` | `{b2['cout']}` |")
P(f"| burn counter (the wallet's) | {b1['counter']} | {b2['counter']} |")
P(f"| at release (fees in force at the burn) | burn fee {b1['burn_fee']}, checkpoint fee {b1['checkpoint_fee']}, "
  f"relay fee {b1['relay_fee']}: the recipient receives {b1['receives']} | burn fee {b2['burn_fee']}, checkpoint fee "
  f"{b2['checkpoint_fee']}, relay fee {b2['relay_fee']}: the recipient receives {b2['receives']} |")
P("| the wallet that releases (`ferrata release`) | `--seed $W/keys/run022-user/seed.txt --lez-wallet "
  "$W/keys/run022-user/lez-wallet --lez-password-file $W/keys/run022-user/lez.pass` | `--seed "
  "$W/keys/run022-recipient/seed.txt --lez-wallet $W/keys/run022-recipient/lez-wallet --lez-password-file "
  "$W/keys/run022-recipient/lez.pass` |")
P("")
bs = [int(d["block"]) for d in (t1, t2) if d.get("block", "").isdigit()]
P(f"**B** (rulea's RUN-ORDER R1, the last burn's LEZ block) = **{max(bs) if bs else 'pending'}**. "
  "`ferrata --json recover` with either wallet lists its unreleased burn (`raw/steps/b1-recover.log`, "
  "`b2-recover.log`).")
P("")
P("## The vault (Sepolia, chain id 11155111)")
P("")
P("| | | source |")
P("|---|---|---|")
P(f"| vault (FerrataVaultV040, mode {rec.get('mode')}) | `{rec.get('vault')}`: deployment tx `{vault_tx.get('hash')}`, "
  f"block {vrow.get('block', '?')} | `params/sepolia/summary.json`, `record.json` |")
P(f"| deltaFloor (rule (A)'s wait W) | {rec.get('delta')} s = 11 h 01 min (the derived value; the design default "
  f"{rec.get('designDelta')} s was not used) | `record.json` `delta`; read back on chain after S3 |")
P(f"| lezConfigId | `{params.get('lezConfigId')}` (the vault's slot 2) | `params-A.json` |")
P(f"| genesisState (= finalState until the first finalize) | `{params.get('genesisState')}` | `params-A.json` |")
P(f"| nMin, tMin, postingTimeframe | {params.get('nMin')}, {params.get('tMin')}, {params.get('postingTimeframe')} s "
  "| `params-A.json` |")
P(f"| checkpoint image id (A), release image id | `{params.get('checkpointImageIdA')}`, "
  f"`{params.get('releaseImageId')}` | `params-A.json` |")
P(f"| Groth16 verifier, registry, emergency stop | `{rec.get('groth16Verifier')}`, `{rec.get('registry')}`, "
  f"`{rec.get('emergencyStop')}` | `record.json` |")
P(f"| TUSD (test ERC-20, 6 decimals) | `{rec.get('token')}` | `record.json` |")
P(f"| freeze authority; fee recipient | `{rec.get('freezeAuthority')}`; `{rec.get('feeRecipient')}` (the deployer) "
  "| `record.json` |")
P(f"| watchers | {', '.join('`' + w + '`' for w in inp.get('sepolia', {}).get('watchers', []))} | `inputs.json` |")
P(f"| bedrockGenesisId (fork digest) | `{lc.get('bedrockGenesisId')}` | `params-A.json` |")
P(f"| channel | `{lc.get('channelId')}` | `params-A.json` |")
P(f"| bridge program | header `{inp.get('bridge', {}).get('header')}` (`{lc.get('bridgeHeader')}`), image id "
  f"`{lc.get('bridgeImageId')}` | `inputs.json`, `params-A.json` |")
P(f"| attestationRootId | `{lc.get('attestationRootId')}` | `params-A.json` |")
P("")
P("**The key set (NEEDS-OWNER.md §1): the channel's creation configuration**, 4 keys in this order, threshold 3, "
  f"configTipHash `{inp.get('channel', {}).get('configTipHash')}`:")
P("")
for k in keys:
    P(f"- `{k}`")
P("")
P("Pass `--keys` (these four, in this order) and `--config-tip "
  f"{inp.get('channel', {}).get('configTipHash')}` to every rule (A) `build` (rulea's RUN-ORDER P2). The live "
  "configuration (5 keys, t = 4, tip `64941f56…662d`) is **not** the vault's: its candidates would not chain from "
  "genesisState.")
P("")
t0 = inp.get("t0", {})
P(f"**T0:** LEZ block {t0.get('id')}, hash `{t0.get('hash')}` (the newest Finalized block at 21:56:06Z, read just "
  "before the bridge program was deployed; `raw/t0.json`).")
P("")
P("## The relayer key's role")
P("")
P("- **Sepolia relayer `0x727d18759b2F120e228275D00a9690450E896cfD`** (`$W/keys/sepolia/relayer` keystore and "
  "`relayer.pass`): the return leg's relayer and prover. It sends `submitCandidate`, `recordBeacon`, `finalize` and "
  "the releases, and is paid the checkpoint fee (0.000001 ETH a release) and the relay fee. S4 gave it 0.02 ETH"
  + (f"; it held {bal['sepolia_relayer_eth']} ETH at {bal.get('read_utc')}" if bal.get("sepolia_relayer_eth") else "")
  + ". It holds no power over the vault: a release needs a finalized checkpoint (rule (A)) and the burn's proof.")
P("- **Watchers** `0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916`, `0xD43A5241E754C7D792418895f732e436a929Fc90` "
  "(0.01 ETH each): cancel a candidate whose tip is not final during W. **Freeze authority** "
  "`0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23` (0.01 ETH). **Depositor** `0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f`.")
P("- **Not the LEZ gas-drop relayer.** That is a separate LEZ key (`$W/keys/gasdrop`; public /0 "
  "`CX7YkKmFptwNn1Ep9Vuo48fYyPgWocQbTkc37C2peWWd`, drop account its private /0): it paid the inbound claims' LEZ "
  "fees through sealed drops and has no role in the return leg.")
P("")
P("## The Echo payer (rulea's RUN-ORDER P6)")
P("")
P("The recipient's public /0 `5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno` (keys `$W/keys/run022-recipient`) was "
  "funded with 50,000,000 native LEZ by payer-022 (`raw/B2-fund.json`) and sent the public burn"
  + (f"; it held {int(bal['recipient_public0_lez']):,} native LEZ at {bal.get('read_utc')}" if bal.get("recipient_public0_lez") else "")
  + ". It can send the Echo. payer-022 (`ih7EF1FJkuzwhjNroA6HkBmviE68pRpBNe2X89wk5tb`, `$W/keys/rfp022/payer.key`)"
  + (f" held {int(bal['payer_lez']):,}" if bal.get("payer_lez") else "") + ".")
P("")
P("## The bridge on LEZ: what the return leg reads")
P("")
P("| step | transaction | block | fee |")
P("|---|---|---|---|")
for step in ["I4", "I5", "I6"]:
    for d in tx.get(step, []):
        P(f"| {step} {d['what']} | `{d['transaction']}` | {d['block']} ({d['status']}) | {d['fee']} |")
P("")
if record:
    P(f"ImportRoot (I6) imported the vault's deposit root under run021's record of slot {record.get('slot')} "
      f"(execution block `{record.get('block_hash')}`; `raw/record.json`).")
    P("")
P("## Settings for every `ferrata` command (sepolia2's RUN-ORDER, as this run used them)")
P("")
P("```sh")
P(". $V/env.sh   # foundry; RISC0_SERVER_PATH (r0vm 3.1.0)")
P("export FERRATA_ETH_RPC=https://rpc.sepolia.ethpandaops.io FERRATA_CHAIN_ID=11155111 \\")
P(f"  FERRATA_VAULT={rec.get('vault')} FERRATA_FROM_BLOCK={vrow.get('block', '12365517')} \\")
P(f"  FERRATA_SEQUENCER=https://testnet.lez.logos.co FERRATA_BRIDGE_ACCOUNT={lc.get('bridgeHeader')} \\")
P("  FERRATA_ZONE_ID=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb FERRATA_RPC_PACE_MS=600 \\")
P("  FERRATA_SEQUENCER_REMOTE=https://testnet.lez.logos.co FERRATA_DAY1_MAX_FEE_CAP=100000000")
P("BIN=$W/tmp/run022/bin   # ferrata at 1f59cb56; ferrata-day1, the relayer: a863f5af/7026e95a")
P("```")
P("")
P("- **Use `ferrata` from commit `1f59cb56`** (`$BIN/ferrata`, sha256 `d99b2983…`, `raw/bin.sha256`) for anything "
  "that follows the testnet's head. The sequencer stalls and can replace its newest blocks (22248 and 22388 this run); "
  "LEZ's own wallet never reads a block twice, so a wallet that read the first version of a block the sequencer then "
  "replaced never sees what the new version holds (I10's claim waited on block 22388). "
  "`1f59cb56` keeps the hashes of the blocks it synced near the head (`ferrata-synced-blocks.json` beside the wallet) "
  "and goes back to the newest one the zone still holds; `FERRATA_WALLET_REWIND_TO=<block>` does it by hand. With it, "
  f"the user's wallet was last synced to block {last_sync('b1-recover')} (`raw/steps/b1-recover.log`), the "
  f"recipient's to {last_sync('b2-recover')} (`b2-recover.log`).")
P("- **Sepolia's RPC.** https://rpc.sepolia.ethpandaops.io answered HTTP 429 to a burst of `eth_chainId` (its "
  "per-method limits). This run's claims read through https://ethereum-sepolia-rpc.publicnode.com instead; its "
  "backends can be a block apart (\"block range extends beyond current head\"): make the call again.")
P("")
P("## Where the rest is")
P("")
import subprocess  # noqa: E402
_c = subprocess.run(["git", "-C", WT, "log", "-1", "--format=%h", "--", "e2e/runs/testnet041-bridge-1"],
                    capture_output=True, text=True).stdout.strip()
P(f"- The run's record: `e2e/runs/testnet041-bridge-1/` on branch testnet-041-sepolia (local commit "
  f"`{_c or 'not yet'}`, not pushed): README, every transaction with its block (`transactions.tsv`), `recheck.py`.")
P("- The report: `out/run022/REPORT.md`. Raw logs: `out/run022/raw/` (steps, relayer, claims).")
print("\n".join(L))
