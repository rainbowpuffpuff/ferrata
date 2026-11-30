# The real-proof suites under RISC Zero 3.1

Since the move to RISC Zero 3.1 ([migration plan](../../../docs/design/risc0-3.1-migration.md), phase 1; RISC Zero's
advisories of 11 November 2026, [security note](../../../docs/security/risc0-groth16-advisory-2026-11-21/README.md)),
the vault is tested against RISC Zero's `RiscZeroGroth16Verifier` **3.1.0** (risc0-ethereum v3.1.0, `vault/lib.lock`;
selector `0xe71e6620`), which refuses every seal of risc0-zkvm 3.0.5 (`SelectorMismatch(0x73c457ba, 0xe71e6620)`,
`test/Verifier31.t.sol`). So every committed seal was made again.

## Proven again under RISC Zero 3.1

`scripts/reprove_fixtures.py` with the jobs of [`reprove-31.json`](reprove-31.json): for each seal, the recorded input
of its run, the guest of this tree built with risc0-zkvm 3.1.0 ([`docs/image-ids.md`](../../../docs/image-ids.md),
`*_31` rows), a succinct proof on the CPU through `r0vm` 3.1.0 (`ferrata-e2e prove`), `identity_p254`
(`ferrata-e2e p254`), RISC Zero's Groth16 prover image `v2026-10-20.1` (risc0-groth16 3.0.6) as a Modal function
(`e2e/crown/groth16_app.py`, `e2e/crown/wrap.py`), the Groth16 receipt verified against the program's id and the
journal the run recorded (`ferrata-e2e groth16`, `verify`), then the seal and the id written into the fixture. The
guests' sources did not change, so neither did the journals: every new receipt is held to the journal its run recorded,
and the fixtures' other fields are the runs' own.

| Fixture | Run and inputs | Seals |
|---|---|---|
| `zone-bridge.json` | `e2e/runs/zone-bridge-1` (LEZ v0.4.0-rc1 zone, four sequencers) | checkpoint (`checkpoint_b_31`), two releases (`release_31`) |
| `zone-bridge-rotation.json` | `e2e/runs/zone-bridge-2` (the same, a key rotation) | the same |
| `zone-bridge-3.json`, `zone-bridge-4.json` | `e2e/runs/zone-bridge-3`, `-4` | the same |
| `zone-bridge-rc3.json`, `zone-bridge-rc3-2.json` | `e2e/runs/zone-bridge-rc3`, `-rc3-2` (LEZ v0.4.0-rc3, Logos Blockchain 0.3.5-rc.1) | checkpoint (`checkpoint_b_0_3_5_31`), two releases |
| `zone-bridge-rc3-multi.json` | `e2e/runs/zone-bridge-rc3-multi` (LEZ v0.4.0-rc3, four sequencers, three of four keys; proven on Modal's GPU) | checkpoint (`checkpoint_b_0_3_5_31`), two releases (`release_31`) |
| `zone-bridge-rc3-erc20.json` | `e2e/runs/zone-bridge-rc3-erc20` (the same four-sequencer, three-of-four-key rc3 configuration with the 6-decimal TestToken; proven on Modal's GPU) | checkpoint (`checkpoint_b_0_3_5_31`), two ERC-20 releases (`release_31`) |
| `zone-bridge-rc3-rotation.json` | `e2e/runs/zone-bridge-rc3-rotation` (the four-sequencer rc3 zone with a key rotation by its committee: five keys after it, four of five attestations; proven on Modal's GPU) | checkpoint (`checkpoint_b_0_3_5_31`), two releases (`release_31`) |
| `rule-b-multi.json` | `checkpoint/attestor/runs/devnet-n3/rbm-lab-n3-t2` | checkpoint (`checkpoint_b_31`) |
| `rule-b-zone.json` | `checkpoint/attestor/runs/zone/rbz-zone-n4-t3` | checkpoint (`checkpoint_b_31`) |
| `crown-live-3-releases.json` (new) | `e2e/runs/crown-live-3`'s two releases: inputs rebuilt by `ferrata-e2e crown-release` from the run's `burns.json` and `burn-notes.json` ([`inputs/crown-live-3/`](inputs/crown-live-3/); both metas byte for byte the run's) | two releases, read by `test/standin/` and `test/Verifier31.t.sol` |

Which inputs reproduce their recorded journal under this tree's guests was checked first with the executor
(`reprove_fixtures.py survey`, r0vm 3.1.0): the ones above do.

## LEZ v0.4.0: a new program, proven under RISC Zero 3.1

| Fixture | Run and inputs | Seals |
|---|---|---|
| `zone-bridge-v040.json` (**pre-F-1**) | `e2e/runs/zone-bridge-v040` (the zone piece's run: four LEZ v0.4.0 sequencers on Logos Blockchain 0.4.0-rc.2, the v0.4.0 bridge and attestation programs, a public and a private claim and burn, four attestors certified by their sequencers' channel keys, three of four attestations; proven on the build box) | pre-F-1 checkpoint (`checkpoint_b_lez040`, 17-word journal), two releases (`release_31`) |
| `zone-bridge-v040-f1.json` | `e2e/runs/zone-bridge-v040-f1` (the round trip's checkpoint proven again after F-1, with the checkpoint-fee recipient as journal word 17; its two release seals are unchanged) | post-F-1 checkpoint (`checkpoint_b_lez040`), two releases (`release_31`) |
| `zone-v040-four-keys.json` (**pre-F-1**) | `e2e/runs/zone-v040-four-keys-1` (four LEZ v0.4.0 sequencers on Logos Blockchain 0.4.0-rc.2): its real blocks 1..=26 and the real inscription of T = 24; three stand-in attestors certified by stand-in channel keys; the input written and held by checkpoint-core's test `the_v040_vault_fixture_is_this_rule_b_checkpoint` ([`inputs/zone-v040-four-keys-1/`](inputs/zone-v040-four-keys-1/)); proven on the build box's CPU, wrapped by RISC Zero's Groth16 prover image (`checkpoint/results/lez-0-4-0/proof-four-keys/`) | pre-F-1 checkpoint (`checkpoint_b_lez040`); the zone ran no bridge program, so no burn and no release |
| `zone-v040-rule-a-f1.json` | `e2e/runs/zone-v040-rule-a-f1` (rule (A) on the same zone with the post-F-1 program: its real blocks 1..=71, T = 24 with its producer's inscription and the first support inscription after T by each of the zone's other three keys, the zone's own four keys; the input and meta written and held by checkpoint-core's test `the_v040_rule_a_f1_fixture_is_this_checkpoint` ([`inputs/zone-v040-four-keys-1/`](inputs/zone-v040-four-keys-1/)); proven on a desktop's CPU, wrapped by RISC Zero's Groth16 prover image) | post-F-1 rule (A) candidate (`checkpoint_lez040`, echo nonce zero); no burn, no release |

`ZoneV040.t.sol` (15 cases, none skipped; **pre-F-1**): the deploy template at the time pinned this program (and the
unchanged release program); the journal (n = 4, t = 3, floors 3 and 2, tip 24); candidate, the wait, final; every journal
word bound by the real seal, each checkpoint field changed alone refused, the same seal on another chain refused; one
flipped byte in any proof word refused; vaults pinning rc3's or rc1's rule (B) program, other floors or three keys refuse
it; a vault pinning `checkpoint_b_lez040` refuses the rc3 zone's real proof (`zone-bridge-rc3.json`); a vault at another
address than the journal names refuses it; `ZoneV040Gas`.

A v0.4.0 release with a real seal needs a v0.4.0 zone's burns under a checkpoint. `ZoneBridgeV040.t.sol` (11 cases, none
skipped; **pre-F-1**) runs the four-key suite's seven tests (ZoneBridgeRc3Fixture) on `zone-bridge-v040.json`'s seals,
and four of its own: the run's parameters and the deploy template at the time pinned the proven programs; a vault pinning
rc3's rule (B) program refuses the checkpoint and no release passes before it; on another chain the checkpoint and a
release are refused; both releases are under its burn root. These old fixtures are not pinned by the current template.
Since F-1 the template pins rule (A) `0x250c31ce…` and rule (B) `0x839ee9f3…`, and `deploy_core.py` deploys
`FerrataVaultV040`.

`ZoneBridgeV040F1.t.sol` is the post-F-1 real-proof test, using `zone-bridge-v040-f1.json`. It deploys
`FerrataVaultV040`, submits the 18-word checkpoint with `submitCandidate(c, prover, seal)`, finalizes it, and pays both
releases. It also checks the prover binding and that the current template pins the post-F-1 rule (B) and unchanged
release programs. This test is not a post-F-1 fork rehearsal of the owner deployment.

`ZoneV040RuleAF1.t.sol` (17 cases in three suites, none skipped) is the real-seal test of rule (A) under 3.1, using `zone-v040-rule-a-f1.json`. It deploys `FerrataVaultV040` in mode (A) (`turnSeconds` 60, the zone's posting timeframe; floors 3 and 2) and checks: the 18-word journal (n = 4, t = 3, tip 24, no burn, echo nonce zero, word 17 the prover); the candidate accepted with `submitCandidate(c, prover, seal)`, naming the prover and recording a beacon; another or the zero prover and the two-argument call refused; each of the 18 journal words and each checkpoint field changed alone refused; a flipped bit in each proof word, a forged proof, rule (B)'s real seal, a 3.0.x selector and an empty seal refused; another chain, a tripped stop, vaults pinning rule (B)'s or the pre-F-1 rule (A) program, a v5 vault, other floors or keys and another address refused; a watcher's cancel and resubmission leaving the prover named. The candidate cannot be finalised with this one proof: a beacon before W = delta + (t - 1) × 60 s is too early, and after it, finalising needs a second proof whose journal echoes the beacon, which was not made.

`ZoneBridgeV040Exits.t.sol` (9 cases in one suite, none skipped; R.4's exits, ADR 0064) runs `ZoneBridgeV040F1.t.sol`'s six cases on `FerrataVaultV040Exits` under the real verifier 3.1.0, then trips the emergency stop and releases both burns of the LEZ v0.4.0 round trip from the release program's recorded private inputs (`e2e/runs/zone-bridge-v040/releases/release-*.input`), with no proof, to the recipients their COut binds.

## Kept as records of RISC Zero 3.0.5, skipped: 47 of the 182 cases, the return leg's rule (A) cases among them

Regenerated by summing the test names and suites in the JSON from `forge test --list --json --match-path 'test/real/*'`:
182 cases in 38 suites; **47 of them, in 11 suites, are skipped**
(forge counts each skipped suite as one skipped test, so a run shows 11 there). Their fixtures (13 seals in 6 files) are
of earlier programs, or their inputs are not in the repository, so they cannot be proven again with this tree's guests;
their setUp skips them with the reason (`vm.skip`), and their fixtures stay as the records of what ran under 3.0.5. The
return leg's 15 rule (A) cases are among them; the other 32 are rule (B) cases whose paths the suites above cover
under 3.1 (below), except those listed under "Not covered":

| Suite | Fixture | Why not proven again | Its cases under 3.1 |
|---|---|---|---|
| `CrownR1Test`, `CrownR4Test` | `crown-r1.json`, `crown-r4.json` | the crown programs of 10-11 November; inputs not recorded | rule (B) checkpoint and releases paid, replays refused: `ZoneBridge*Test` |
| `RealBlocksTest`, `RealBlocksWrongVaultTest`, `RealBlocksGas` | `real-blocks.json` | an earlier `checkpoint_b`; this tree's guest refuses the recorded input's layout (`BadLength`) | `RuleBMultiTest`, `RuleBMultiWrongVaultTest`, `RuleBMultiGas` |
| `ReturnLegTest`, `ReturnLegGas` | `return-leg.json` | earlier rule (A) and release programs; their inputs give other journals | a rule (A) candidate under 3.1: `ZoneV040RuleAF1Test` (above); no rule (A) finalisation or release with a real seal (below) |
| `RuleBRealTest`, `RuleBRealOnRuleAVaultTest`, `RuleBRealGas` | `rule-b.json` | input not recorded | `RuleBMultiTest`; the rule (A) refusal is `RuleBMultiOnRuleAVaultTest` |
| `RuleBRotationTest` | `rule-b-rotation.json` | input not recorded | `ZoneBridgeRotationTest` (a rotation, proven again) |

Not covered under 3.1 with a real seal: rule (A) end to end, that is its finalisation (a second proof over the same
checkpoint whose journal echoes a beacon recorded after the candidate's wait, and the finalisation's journal fields under
it) and a release against a rule (A) root; the vault's logic for each is covered with the mock verifier
(`Checkpoint.t.sol`, `JournalBinding.t.sol`). Rule (A)'s candidate has a real seal since `ZoneV040RuleAF1.t.sol` (its
journal words, checkpoint fields and prover bound; a beacon before the wait refused for finalisation); every checkpoint
journal word under a real rule (B) seal is `Rc3JournalWords.t.sol` and `ZoneV040.t.sol`. Ported to the rc3 fixtures
under 3.1 instead: a watcher cancelling a real candidate (`test_rc3_aWatcherCancelsTheRealCandidate`), a real proof
refused after the stop trips (`test_rc3_afterTheStop_aRealProofIsRefused`), a release's recipient, relayer, fee and
nullifier each bound (`test_rc3_aRedirectedRepricedOrReplayedReleaseIsRefused`). Rule (A) end to end needs that second
proof (in a test, for a beacon recorded at a chosen block and `prevrandao`, so its nonce is known before proving) and a
zone with burns for the releases. The deploy tool deploys rule (B) only.
