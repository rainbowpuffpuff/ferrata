# zone-bridge-v040: the bridge's whole round trip on a LEZ v0.4.0 zone of four, with real proofs

**Run:** `checkpoint/attestor/zone-bridge.sh` stages `build zone input prove releases groth16 vault fixture verify` on a
Modal build box, 28 November 2026, the stages from zone on 11:10:59–12:49:24 UTC
([`logs/zone-bridge.log`](logs/zone-bridge.log); stage build, the bundle, ran before them, and the log's first line is
the bundle's sha256; its "crown-driver (this tree)" line names `ZB_DRIVER`'s driver, a label fixed since). The verify
stage's output is [`logs/verify.log`](logs/verify.log): stage verify run again over this directory as committed, with
the same tools, its output kept (paths shortened; it prints no times). Nothing was sent to any public network. The
inputs:
- `ZB_LEZ`: LEZ v0.4.0 `a255b42c`, unmodified; the bundle built from its tree (`zone-bundle.sh v0.4.0`) with this tree's
  v0.4.0 programs added (`zone-bundle.sh add-programs`): `ferrata_lez.bin` sha256 `66466e83…`, `ferrata_bridge.bin`
  `6c943d7f…` (`lez/results/v0.4.0/ids-v0.4.0.tsv`).
- `ZB_DRIVER`: crown-driver built from `lez-040-core` `ab7d51c4` with `lez-select.sh v0.4.0` (sha256 `d43837a8…`): it
  receives a private account's pending genesis credit before a private claim, waiting for its inclusion from its
  submission.
- `ZB_PROGRAMS`: the v0.4.0 checkpoint guests (`checkpoint/results/lez-0-4-0/README.md`): rule (B)
  `checkpoint_b_lez040` `0x04a6ba29…6e7f`, which the vault pins (`ZB_CHECKPOINT_B`), rule (A) `checkpoint_lez040`
  `0xfb78cb93…8b53` (`ZB_CHECKPOINT_A`, recorded, unused under rule (B)), and the unchanged `release_31` `0xf279af41…a6fd`.
- The checkpoint tools built with `checkpoint/`'s feature `lez-0-4-0` (the attestor, `attestor-refusals`,
  `realblocks-crown`: LEZ v0.4.0's block layout, checkpoint-core's `lez_0_4_0`); the build stage checked each prints
  layout `v0.4.0` (`zone-bridge.sh` `check_layouts`).

The zone is upstream's four-key devnet at v0.4.0 on a Logos Blockchain 0.4.0-rc.2 node (V2 deployment settings, dev-mode
leader proofs), fork digest `0xadcd39fb…2411` ([`zone/chain-fork.json`](zone/chain-fork.json)), which session A takes as
`bedrockGenesisId`. As in every zone-bridge run, two parts are STAND-INs: the beacon chain on LEZ (the driver's committee)
and the Ethereum side (a local anvil with Sepolia's chain id; W and the release delay warped; `zone/logs/anvil.log` lists
anvil's public development accounts, from Foundry's test mnemonic). Real: the four sequencers and their gossip, the
node's channel and turns, the programs, LEZ's private proofs, the attestors and their certificates, the checkpoint's and
the releases' proofs and Groth16 wraps, RISC Zero's verifier 3.1.0 in the vault.

| Step | Where | Result |
|---|---|---|
| Four sequencers in phase with the node's epochs; four keys accredited | LEZ, node 0.4.0-rc.2 | heights 3/2/2/2 at the start ([`logs/zone-bridge.log`](logs/zone-bridge.log)) |
| crown-a: the attestation and bridge programs deployed; the STAND-IN Init in two steps | LEZ | T0 = block 25 ([`lez/session-a/`](lez/session-a/)) |
| The v5 vault over the zone's four keys (nMin 4, tMin 3), pinning `checkpoint_b_lez040` and `release_31`; deposits j0 (public) and j1 (private) and their captures | anvil | [`deploy.json`](deploy.json), [`params.json`](params.json), [`lez/inputs/`](lez/inputs/); `crown-driver check` accepted both |
| Four attestors, each certified by its sequencer's channel key for this deployment, a round every 60 s | | they signed every new tip from block 27 on (15 tips, [`zone/attestor-0/tips-signed.txt`](zone/attestor-0/tips-signed.txt)); 0.14–0.81 s wall and 18 MB peak per round, all four ([`zone/attestor-0/resources.tsv`](zone/attestor-0/resources.tsv) and the others) |
| crown-b: two light-client finality updates; bridge Init, Register ETH, ImportRoot n=1, **Claim (public)** of deposit 0, ImportFees, ImportRoot n=2 | LEZ | applied, blocks 29–50 ([`zone/logs/driver-b.log`](zone/logs/driver-b.log)) |
| The private test account's pending genesis credit received into its note (real proof, 150.7 s) | LEZ | applied, block 67 |
| **ClaimPrivately** of deposit 1 (real proof by LEZ's wallet, 224.3 s, 238,416 bytes) | LEZ | applied, block 91 |
| **Burn (public)** 0.001 ETH; **Burn (private)** 0.001 ETH (real proof, 189.0 s) | LEZ | applied, blocks 93 and 114 = T1; two burn notes |
| The final round, each attestor against its own sequencer's LEZ node | LEZ → attestors | all four signed tip 114 = T1 in round 1; each attestation verifies ([`zone/attestor-*/final.json`](zone/)) |
| The node's answers from the first slot read to its LIB, after the sequencers stopped | node | [`zone/node-answers.tar.zst`](zone/node-answers.tar.zst): the checkpoint's input is built from these alone |
| realblocks-crown (v0.4.0 build): blocks 26..=114 parsed, re-hashed, linked; all 114 inscriptions checked under the fork digest and the channel's four keys | | [`checkpoint/realblocks-crown.txt`](checkpoint/realblocks-crown.txt): 89 blocks, 194 transactions, 808,346 bytes; burns 2, root `0xe3a8e115…c237` |
| The collector: 3 of 4 attestations (the last attestor's left out) into the input; all 4 accepted; 2 of 4 refused | native | [`checkpoint/collect-all.txt`](checkpoint/collect-all.txt), [`checkpoint/collect-below.txt`](checkpoint/collect-below.txt): `InsufficientAttestations { have: 2, need: 3 }` |
| `checkpoint_b_lez040` in r0vm's executor on the input | r0vm 3.1.0 | journal equal to the native one; 21,530,810 user cycles, 23 segments ([`checkpoint/exec.json`](checkpoint/exec.json)) |
| F.7's refusals over the run's real attestations: below t, an outsider's key, a repeated attestor, a stale tip (block 27, an earlier round) | native and guest | each refused by both with the same error ([`checkpoint/refusals/guest.txt`](checkpoint/refusals/guest.txt)) |
| The checkpoint's proof (CPU, not dev mode), `identity_p254`, Groth16 with RISC Zero 3.1's prover image (`v2026-10-20.1`, `e2e/crown/wrap.py`) | | 1,700.8 s, succinct receipt 224,314 bytes; seal 260 bytes, selector `0xe71e6620` (verifier 3.1.0), verified ([`checkpoint/receipts/`](checkpoint/receipts/)) |
| The two release statements (`crown-release`), their proofs and Groth16 wraps | | 14.4 s and 14.0 s each; seals of selector `0xe71e6620`, verified ([`releases/`](releases/)) |
| **submitCandidate** (block 11, gas 375,245), W warped, **finalizeAttested** (block 13, 218,373) | anvil, RISC Zero's Groth16 verifier 3.1.0 | mined; the vault's final state `0x3cdaa772…4271` is the journal's new state; the burn root accepted ([`vault-checks.json`](vault-checks.json)) |
| The release delay warped; **release 0** (public burn; block 15, gas 452,110) and **release 1** (private burn; block 16, 390,374) | anvil | each paid 999,000,000,000,000 wei to the recipient, nullifier used ([`manifest.json`](manifest.json)) |
| Each release's and the candidate's mined calldata called again from its sender (`cast call`, an `eth_call` against the vault's state after them: nothing signed, sent or mined) | anvil | each reverted: `NullifierAlreadyUsed`, `NullifierAlreadyUsed`, `ParentNotFinal` |
| `zone-bridge.sh verify`: the input and journal re-derived from the recorded node answers and attestations; every receipt verified | | identical input, journal and burns; the checkpoint's and both releases' succinct and Groth16 receipts verify ([`logs/verify.log`](logs/verify.log)) |

**What this shows:** on LEZ v0.4.0, with a zone of four sequencers on node 0.4.0-rc.2, the bridge's whole round trip works:
deposit, claim (public and private, real proofs), burn (public and private, real proof), the attestors' signatures of
the zone's final tier, the rule (B) checkpoint over the zone's real blocks proven by `checkpoint_b_lez040`, and the
releases paid by the vault through RISC Zero's real verifier.

**Check it:** `python3 -I scripts/verify.py lez040-run-zone-bridge` (offline: every attestation's certificate and
signature re-verified, the burn leaves and root recomputed, the three Groth16 seals verified under RISC Zero 3.1.0
against `checkpoint_b_lez040` and `release_31` and their journals, the vault's records reconciled;
`scripts/verifylib/checks_zone_v040.py`). The vault fixture made from this run: `vault/test/real/fixtures/zone-bridge-v040.json`.

**Earlier attempts (replaced by this record):** round 1's run (`6a539b7f`'s tree; this directory's earlier README) applied
both claims and both burns but stopped at the final rounds: its attestors read LEZ blocks with the release candidates'
parser, which refuses v0.4.0's (`NotStrictlyOrdered { what: "actors" }`), so they signed no tip. Today, two proving attempts
were lost when the build box restarted from a snapshot (a detached job's hold had started on another container), and one
stopped at the executor (the restored box's default r0vm was 3.0.5; `RISC0_SERVER_PATH` then named the bundle's r0vm
3.1.0); a Groth16 wrap with the image of RISC Zero 3.0.x was refused by its circuit (the image of 3.1 then wrapped all
three). The zone stage ran once; the input stage's result was the same each time it ran.
