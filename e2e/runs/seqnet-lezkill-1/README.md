# seqnet-lezkill-1: the module killed between a private claim's proof and its sending (RFP-022 R.7), 29 November 2026

`e2e/seqnet/run.sh lezkill lezkill-1` ([`hook-lezkill.sh`](../../seqnet/hook-lezkill.sh)) on a 20-core desktop, with
the tree at `d35c9c64` of `lez-040-lezcore` (the hook as reviewed three times; the files this mode runs are the same at
the branch's tip), after
`run.sh build-lezcore` ([`modules/results/lez-core-v04-2026-11-29/`](../../../modules/results/lez-core-v04-2026-11-29/README.md)):
`lez_core` `6b898abb…` (`cc73ebf` with our first patch) and `ferrata_bridge_module` `11e64b39…`
([`lezkill/lgx-sha256.txt`](lezkill/lgx-sha256.txt)). A LEZ v0.4.0-rc1 zone we ran (one sequencer, the Logos
Blockchain node; the crown-live-3 bundle with this tree's bridge program, [`programs.txt`](programs.txt)) and a local
anvil (chain id 11155111, the v5 vault, the vault tests' mock verifier). **Dev mode**: the sequencer accepts RISC Zero
dev receipts and LEZ's wallet makes fake ones; R.7 is about interruption, not proving. Nothing was sent to any public
network. Read [`lezkill/checks.txt`](lezkill/checks.txt) first: **18 passed, 0 failed**.

## What happened

1. A headless Logos Core (logosctl `66d098d`) with `ferrata_bridge_module` and `lez_core`; the user's LEZ wallet
   (the storage the chain service made from the seed) opened inside `lez_core`, its config naming
   [`e2e/netfault/holdproxy.py`](../../netfault/holdproxy.py) in front of the sequencer (every request forwarded unless
   the proxy is told otherwise). The module's private deposit (Ethereum block 9), the operator's import (Init, Register
   ETH, ImportRoot), the gas drop's stand-in (native LEZ to the private account, LEZ block 28): leaf 0 claimable.
2. **The kill.** The proxy told `trap sendTransaction`; the module's private claim started (19:16:53): LEZ's wallet
   inside `lez_core` executed and proved it, then sent it, and the proxy held that `sendTransaction` (19:16:54,
   [`lezkill/holdproxy.jsonl`](lezkill/holdproxy.jsonl): `trapped (not forwarded)`). Three seconds later the hosts of
   `ferrata_bridge_module`, then `lez_core`, were SIGKILLed (the module first, so that it could not fall back to the
   chain service's own send; [`lezkill/kills.log`](lezkill/kills.log)). The proxy logged the client gone; it never
   forwarded the request. The claim's `logosctl call` did not return after its module died: stopped by the hook 120 s
   later (TERM, then KILL), its reply recorded as a failure.
3. **The chains, read directly** (not through the module: `ops.sh chain`, the sequencer's blocks through
   `seqnet-txs` and anvil through `cast`, [`lezkill/chain-before.json`](lezkill/chain-before.json),
   [`lezkill/chain-after-kill.json`](lezkill/chain-after-kill.json)): the zone went from block 28 to 44 meanwhile with no
   private transaction applied and no bridge `Issue` anywhere.
4. **After the restart.** The two modules reloaded in the same Logos Core, the session opened again on the same wallet
   files (nothing the kill left was removed or repaired): leaf 0 still claimable, no private holding. The claim made
   again was sent by `lez_core` (`lez.via = "lez_core"`, not the chain service's fallback) and applied once: **LEZ
   block 45**, one private transaction, not reverted, the bridge's `Read,Issue` visible; the private holding 0.001 ETH.
5. Then the private burn (LEZ block 46, through `lez_core` too), the checkpoint over blocks 21..=46 (`realblocks-crown`,
   `checkpoint_b` executed, the stand-in prover's acceptance on the mock verifier, the relayer's `finalizeAttested`),
   and the release, refused first by the vault's own delay (checked before sending) and sent after anvil's clock moved
   121 s: one `Release` of 0.001 ETH to a fresh address, which holds **997000000000000 wei** (the relay fee and the
   schedule's fees deducted, as every seqnet release).

132 LEZ transactions (LEZ's own per-block transactions among them) and 15 Ethereum transactions, none reverted
([`SUMMARY.md`](SUMMARY.md), [`lez/transactions.tsv`](lez/transactions.tsv), [`eth/transactions.tsv`](eth/transactions.tsv)).
The proxy forwarded two `sendTransaction`s after the trap, the claim made again and then the burn (the check ran
between them and counted the claim's alone). `session X`'s chain export failed on the gas drop stand-in's dev-mode
receipt (block 28, "Invalid privacy preserving execution circuit proof"): the export replays with full verification,
as every dev-mode seqnet run shows (`seqnet-lezcore-1`, `seqnet-gasdrop-5`, `seqnet-robust-7`); not a result of the kill.

## What this shows, and what it does not

- Shows, on a running LEZ sequencer and Logos Core: a private claim interrupted after `lez_core`'s wallet had made its
  proof and before that proof was sent (the module's and `lez_core`'s processes killed) consumed nothing (no
  transaction, the deposit's nullifier account absent: the deposit claimable), corrupted nothing (the same wallet
  files claimed it again, once, and the round trip went on to the release) and published nothing (the proven
  transaction never left the machine: the proxy held it and logged that it never forwarded it).
- Does not show: Basecamp (the modules run in a headless Logos Core, as in `seqnet-lezcore-1`, not inside Basecamp's
  window); real proofs (dev mode); a kill at other points of the claim (mid-proof, or after the send: the CLI's
  records, R.7's row); the burn interrupted the same way; anything about the test network.
