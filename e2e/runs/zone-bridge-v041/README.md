# zone-bridge-v041: the bridge's whole round trip on a LEZ v0.4.1 zone of four, with real proofs

**Run:** `checkpoint/attestor/zone-bridge.sh` stages `build zone input prove releases`, the Groth16 wraps, then
`wraps vault fixture verify`, on a build desktop (12 cargo jobs, 12 prover threads), 1 December 2026: the zone stage
09:36–09:55 UTC, the checkpoint's proof 09:55–10:23, the releases, wraps, vault, fixture and verify stages 10:23–10:26
([`logs/zone-bridge.log`](logs/zone-bridge.log); each stage exited 0). The tree: `4396708d` with
`lez/scripts/lez-select.sh v0.4.1` applied (its `git status`: only the selector's rewrite of lez/'s manifests and
lockfiles). Nothing was sent to any public network. The inputs:
- `ZB_LEZ`: LEZ v0.4.1 `34782113`, unmodified; the bundle built from its tree (`zone-bundle.sh v0.4.1`, sha256
  `703ebe43…d466d`: LEZ v0.4.1's `sequencer_service`, `wallet` and standalone build, the Logos Blockchain node 0.4.0 its
  resolver fetched (commit `445493b0`), r0vm 3.1.0) with this tree's v0.4.1 programs added (`zone-bundle.sh
  add-programs`, sha256 `ddef59d0…f42e`): `ferrata_lez` `0x2a01b42b…e4c2` and `ferrata_bridge` `0xb6cafbf7…6c3c`
  ([`lez/results/v0.4.1/ids-v0.4.1.tsv`](../../../lez/results/v0.4.1/ids-v0.4.1.tsv); the deployed ids are
  [`lez/session-a/session-a.json`](lez/session-a/session-a.json)'s).
- `ZB_DRIVER`: crown-driver built by stage build from this tree with `lez-select.sh v0.4.1` (feature `lez-041`: it
  speaks the v0.4.1 bridge build, 8497d81f2, and its follower replays genesis in the channel's zone, 4396708d).
- The checkpoint programs: the v0.4.0 ones after internal review F-1 (ADR 0063), not rebuilt for v0.4.1 (ADR 0067):
  rule (B) `checkpoint_b_lez040` `0x839ee9f3…c61b` (binary sha256 `2f388bde…777c`,
  [`docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`](../../../docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/)),
  which the vault pins; rule (A) `checkpoint_lez040` `0x250c31ce…f34f` (recorded, unused under rule (B)); `release_31`
  `0xf279af41…a6fd`.
- The vault: `FerrataVaultV040` (`FERRATA_VAULT_CONTRACT`; the post-F-1 programs' 18-word journals name the
  checkpoint-fee recipient, here the run's deployer `0x30aaBBF5…Dfb682`), over the zone's four keys (nMin 4, tMin 3),
  configuration `0x40d5b398…7030`.
- The checkpoint tools: checkpoint/'s `lez-0-4-0` build (the attestor, `attestor-refusals`, `realblocks-crown`), the
  build v0.4.0's zones use; stage build checked each prints layout `v0.4.0`, the layout a v0.4.1 zone's blocks are read
  as (`zl_lez_layout`).

The zone is upstream's four-key devnet at v0.4.1 on a Logos Blockchain 0.4.0 node (V2 deployment settings, dev-mode
leader proofs). As in every zone-bridge run, two parts are STAND-INs: the beacon chain on LEZ (the driver's committee)
and the Ethereum side (a local anvil with Sepolia's chain id; W and the release delay warped). Real: the four
sequencers and their gossip, the node's channel and turns, the programs deployed through v0.4.1's loader, every
signature bound to the zone (LEZ #1168), the attestors and their certificates, the checkpoint's and the releases'
proofs and Groth16 wraps (RISC Zero 3.1's prover image, run with podman), RISC Zero's verifier 3.1.0 in the vault.

| Step | Where | Result |
|---|---|---|
| The zone: four v0.4.1 sequencers on a node 0.4.0, the programs deployed (T0 = block 25), two deposits on the vault, their claims and burns | LEZ, anvil | applied; the final round signed tip 107 by all four attestors ([`zone/attestor-*/final.json`](zone/)) |
| The node's answers from the first slot read to its LIB, after the sequencers stopped | node | [`zone/node-answers.tar.zst`](zone/node-answers.tar.zst): the checkpoint's input is built from these alone |
| realblocks-crown (the v0.4.0 parser on v0.4.1's blocks): blocks 2..=108's inscriptions parsed, re-hashed, linked and verified under the fork digest and the channel's four keys | | all 107 accepted; the checkpoint's span 25..=107: 82 blocks, 180 transactions, 802,702 bytes; burns 2, root `0x20401500…132c` ([`checkpoint/realblocks-crown.txt`](checkpoint/realblocks-crown.txt)) |
| The collector: all 4 attestations accepted; 2 of 4 refused | native | `InsufficientAttestations { have: 2, need: 3 }` ([`checkpoint/collect-below.txt`](checkpoint/collect-below.txt)) |
| `checkpoint_b_lez040` in r0vm's executor on the input | r0vm 3.1.0 | journal (576 bytes, 18 words) equal to the native one; 21,546,794 user cycles, 23 segments ([`checkpoint/exec.json`](checkpoint/exec.json)) |
| F.7's refusals over the run's real attestations: below t, an outsider's key, a repeated attestor, a stale tip (block 27) | native and guest | each refused by both with the same error ([`checkpoint/refusals/guest.txt`](checkpoint/refusals/guest.txt)) |
| The checkpoint's proof (CPU, not dev mode) and its Groth16 wrap | | 1,654.5 s, succinct receipt 224,378 bytes; seal of selector `0xe71e6620` (verifier 3.1.0) ([`checkpoint/receipts/`](checkpoint/receipts/)) |
| The two release statements, their proofs and Groth16 wraps | | 12.9 s and 12.7 s ([`releases/`](releases/)) |
| **submitCandidate** (block 11, gas 384,230), W warped, **finalizeAttested** (block 13, 225,497) | anvil | mined; the vault's final state `0xe302bd22…172c` is the journal's new state; the burn root accepted ([`vault-checks.json`](vault-checks.json)) |
| The release delay warped; **release 0** (block 15, gas 452,061) and **release 1** (block 16, 390,337) | anvil | each paid 999,000,000,000,000 wei to the recipient, nullifier used ([`manifest.json`](manifest.json)) |
| Each release's and the candidate's mined calldata called again from its sender (an `eth_call`: nothing sent) | anvil | each reverted: `NullifierAlreadyUsed`, `NullifierAlreadyUsed`, `ParentNotFinal` |
| `zone-bridge.sh verify`: the input, journal and burns re-derived from the recorded node answers and attestations; every receipt verified | | exited 0 (it stops at the first difference; it keeps no log of its own here) |

**What this shows:** on LEZ v0.4.1, with a zone of four sequencers on a Logos Blockchain 0.4.0 node, the bridge's
whole round trip works with the v0.4.0 checkpoint programs and vault: the v0.4.0 block parser reads every inscribed
v0.4.1 block (the condition under which ADR 0067 keeps those programs, docs/port-v0.4.1.md C10), and the checkpoint
over the zone's real blocks, proven by `checkpoint_b_lez040`, and both releases are accepted and paid by the vault
through RISC Zero's real verifier.

**Check it:** `python3 -I scripts/verify.py lez041-run-zone-bridge` (offline: every attestation's certificate and
signature re-verified, the burn leaves and root recomputed, the three Groth16 seals verified under RISC Zero 3.1.0
against `checkpoint_b_lez040` and `release_31` and their journals, the 18-word journal's words against the run's
records with word 17 the deployer, the vault's records reconciled; `scripts/verifylib/checks_lez041.py`, through
`checks_zone_v040.roundtrip`). The vault fixture made from this run is not in the tree.

**Not in this record:** the chain's genesis salt and zone id. The run's tree (`4396708d`) predates the zone scripts'
salt record (`02bf57d43`), so its zone stage wrote no `zone/genesis-salt.txt`; the signatures were bound to the
chain's zone all the same (the run would not have applied a transaction otherwise). Earlier attempts on the same day
(the zone stage stopping when the follower replayed genesis in LEZ's default zone, fixed by `4396708d`; crown-driver
refusing v0.4.1's bridge build, fixed by `8497d81f2`) recorded nothing kept here.
