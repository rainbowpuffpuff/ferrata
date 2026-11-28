# zone-bridge-v040-realcl: the bridge's round trip on a LEZ v0.4.0 zone whose light client follows a real consensus layer

**Run:** `checkpoint/attestor/zone-bridge.sh` with `ZB_ETH=devnet`, stages `zone input prove releases`, then, chained
in the same box command (`tmp/after-releases-zone-bridge-v040-realcl`), `wraps vault verify`; a Modal build box,
28 November 2026, from 15:36:35 UTC to stage verify, started 16:52:05 ([`logs/zone-bridge.log`](logs/zone-bridge.log);
its lines before 15:36:35 are the first zone attempt, below; its line "then stage verify" had the box's scratch path,
shortened by hand as the scrub would). [`logs/verify.log`](logs/verify.log) is stage verify's output (paths shortened). No request or transaction went to a public Ethereum network: the devnet has no peers and listens on loopback only,
and `e2e/crown/sepolia.sh`'s proxy had the devnet's endpoint as its only one ([`net/proxy.log`](net/proxy.log)).
Outside the chains: the box downloaded the clients' release archives from GitHub (`e2e/realcl/devnet.sh fetch`, each
held to its pinned sha256), the run ran on a Modal build box, and its three Groth16 steps ran on Modal with RISC Zero's
prover image (`e2e/crown/wrap.py`).

Inputs as the zone piece's run [`../zone-bridge-v040/`](../zone-bridge-v040/README.md): LEZ v0.4.0 `a255b42c`, its bundle (sha256
`34b8e31d…`, the zone piece's: the four-key devnet's binaries with this tree's v0.4.0 programs, `ferrata_lez.bin` `66466e83…`,
`ferrata_bridge.bin` `6c943d7f…`), the checkpoint guests `checkpoint_b_lez040` `0x04a6ba29…6e7f` (pinned by the vault)
and `release_31` `0xf279af41…a6fd`. `ZB_DRIVER` is this tree's crown-driver (`--chain devnet`), built on the box with
`lez-select.sh v0.4.0` at commit `9dbb26b8` (sha256 `9a003c38…`). The zone stage ran `zone-bridge.sh` as of that
commit; the later stages ran it as of `b445eea5` (synced into the running command at 16:09Z: the devnet must outlive
the zone stage, and the zone stage's own stop was skipped by `devnet.sh`'s keep marker, set then).

## The Ethereum side has its own consensus layer

Every earlier zone-bridge run (rc1, rc3, v0.4.0) played the beacon chain with a committee the driver held, over an
anvil without a consensus layer. Here it is a local network (`e2e/realcl/devnet.sh`; [`eth/`](eth/)): reth v2.11.0,
Lodestar v1.51.0 (beacon node and validator client), official release binaries pinned by URL and sha256
([`eth/PINS`](eth/PINS)); a genesis of 64 interop validators by prysmctl v7.3.2 ([`eth/genesis.ssz.zst`](eth/));
the mainnet preset (512-member sync committee, each validator in it about eight times) with 3-second slots, every
fork through Fulu at genesis, Gloas at epoch 5, the devnet's own fork versions ([`eth/config.yaml`](eth/config.yaml));
the execution genesis with go-ethereum's system contracts, chain id 11155111 and Amsterdam at Gloas's first slot
([`eth/el-genesis.out.json`](eth/el-genesis.out.json)); the clients' logs in [`eth/logs/`](eth/logs/).

| Step | Where | Result |
|---|---|---|
| The devnet from genesis (15:37:24) to its first finality: epoch 2 finalized at 15:43:51 | devnet | 64 validators, 2,048 ETH; every update below signed 512/512 |
| The light client's starting point from the beacon node's API: the finalized checkpoint's bootstrap (slot 64, Fulu, the Electra layout) and period 0's best update (attested at slot 128, a finality update carrying the next committee) | devnet → [`eth/lc/`](eth/lc/) | each answer kept with its sha256 ([`eth/lc/SOURCE.json`](eth/lc/SOURCE.json)); [`chain.json`](eth/lc/chain.json) = config.yaml = the node's `/eth/v1/config/spec` and `/eth/v1/beacon/genesis` |
| crown-a: the attestation program's **Init** from that bootstrap (the instance's configuration: the devnet's genesis validators root `0x83431ec7…`, fork versions and epochs, 3-second slots, a 256-epoch weak-subjectivity period from the finalized state's balance) and its two adoption parts; **period 0's update**: Open, Miller, two adoption parts, Finish | LEZ | applied, blocks 60–73 ([`zone/logs/driver-a.log`](zone/logs/driver-a.log)): `advanced false, adopted true` (the next committee); T0 = block 73 |
| The v5 vault over the zone's four keys on the devnet's execution layer (W and the release delay 120 s: a test deployment's) | devnet | vault `0x22B2d279…C281` ([`deploy.json`](deploy.json), [`identity.json`](identity.json)) |
| Deposit j0 (public), block 265; its capture once the devnet's validators finalized it: the beacon node's finality update finalizing execution block 287 (slot 288; attested 352, signed at 353) | devnet | [`lez/inputs/capture-1/`](lez/inputs/capture-1/): `finality_update.ssz` as served, `header.rlp` (keccak = the finalized header's block hash), the vault's proof at that block |
| Deposit j1 (private), block 354; its capture: finality update finalizing block 383 (slot 384; attested 448, signed at 449) | devnet | [`lez/inputs/capture-2/`](lez/inputs/capture-2/) |
| crown-b: **stage 1's finality update** (the instance's store crosses from the Electra layout into Gloas on it: Open, Miller, Finish), bridge Init, Register ETH, ImportRoot n=1, **Claim (public)** of deposit 0; **stage 2's finality update**, ImportFees, ImportRoot n=2; the private test account's pending credit (real proof, 118.3 s); **ClaimPrivately** of deposit 1 (real proof, 175.8 s, 238,416 bytes); **Burn (public)**; **Burn (private)** (real proof, 215.4 s) | LEZ | applied, blocks 134–214 ([`zone/logs/driver-b.log`](zone/logs/driver-b.log), [`lez/session-b/session-b.json`](lez/session-b/session-b.json)); T1 = 214 |
| The final round, each attestor against its own sequencer's LEZ node | LEZ → attestors | all four signed tip 214 in round 1; each attestation verifies ([`zone/attestor-*/final.json`](zone/)) |
| realblocks-crown over blocks 74..=214; the collector (3 of 4 attestations); F.7's refusals; `checkpoint_b_lez040` in r0vm's executor | native, r0vm 3.1.0 | 141 blocks, 298 transactions, 845,533 bytes, burns 2, root `0x5fe1922d…66c4`; all 4 accepted, 2 of 4 refused (`InsufficientAttestations`); below t, an outsider, a repeated attestor and a stale tip refused alike natively and in the guest; journal equal to the native one, 22,289,256 user cycles, 25 segments ([`checkpoint/`](checkpoint/)) |
| The checkpoint's proof (CPU, not dev mode), `identity_p254`, Groth16 with RISC Zero 3.1's prover image (`v2026-10-20.1`, off the box) | box, Modal | 1,691 s; succinct receipt 224,314 bytes; seal 260 bytes, selector `0xe71e6620`, verified ([`checkpoint/receipts/`](checkpoint/receipts/)) |
| The two release statements, their proofs and Groth16 wraps | box, Modal | 13.2 s and 13.7 s; seals of selector `0xe71e6620`, verified ([`releases/`](releases/)) |
| **submitCandidate** (block 1,383, gas 729,385); W passes in real time; **finalizeAttested** (block 1,426, gas 844,361) | devnet, still the same network: its validators had run since the zone stage (finalized epoch 41 then) | the vault's final state `0x69458d5b…4056` is the journal's new state; the burn root accepted ([`vault-checks.json`](vault-checks.json)) |
| The release delay passes in real time; **release 0** (public burn; block 1,469, gas 908,958) and **release 1** (private burn; block 1,470, gas 519,842) | devnet | each paid 999,000,000,000,000 wei to the recipient, nullifier used ([`vault-checks.json`](vault-checks.json); the transactions in [`manifest.json`](manifest.json)) |
| Each release's and the candidate's mined calldata called again from its sender (`cast call`, an `eth_call` against the vault's state after them: nothing signed, sent or mined) | devnet | each reverted: `NullifierAlreadyUsed`, `NullifierAlreadyUsed`, `ParentNotFinal` |
| Stage verify: the checkpoint's input, journal and burns re-derived from the recorded node answers and attestations; every receipt verified | box | equal; the checkpoint's and both releases' succinct and Groth16 receipts verify ([`logs/verify.log`](logs/verify.log)) |

The vault's gas is higher than in the zone piece's anvil run (submitCandidate 375,245 there): reth executes Amsterdam's rules,
anvil did not.

**What this shows:** on LEZ v0.4.0, with a zone of four sequencers, the bridge's whole round trip works with the
LEZ-side light client following the sync committee of a real consensus layer: the attestation program took that
layer's bootstrap, its period update and the two finality updates that finalized the deposits' blocks (on the
chain, across the Electra-to-Gloas layout change; the offline check decodes those LEZ transactions from session B's
driver export and finds the recorded files in them byte for byte), and every deposit, claim, burn, the checkpoint and the releases are
as in the zone piece's run, the releases paid on the same network the deposits were made on, with W and the release delay in real
time.

**What stays a stand-in:** the validators are 64 local interop keys (public, deterministic), not Sepolia's, all in one
validator client beside one beacon node, with no peers, so every update is signed by all 512 committee members
(the 672 Sepolia updates of EVIDENCE row 271 carry 463 to 494); the devnet's own configuration: 3-second slots and its own fork schedule
(Gloas at epoch 5), on which its finality delay, its 6.8-hour sync-committee period and its 256-epoch
weak-subjectivity period scale; the execution chain id is Sepolia's (11155111) because crown-driver pins it, on a
private network (the run's `identity.json` labels it "devnet: …", without the word STAND-IN that anvil runs carry); the vault's W and release delay are a test deployment's 120 s (they passed in real time, no time warps); the
deployer is a key derived from a public label (`ferrata/zone-bridge-realcl/deployer (a public test key)`), funded at
genesis; the LEZ zone's leader proofs are in dev mode (as every LEZ devnet here); no sync-committee period change
(the run stayed in period 0, 6.8 hours long).

**Check it:** `python3 -I scripts/verify.py lez040-run-zone-bridge-realcl` (offline: the devnet's configuration
against its node's answers; the hash tree roots and Merkle branches of the bootstrap, the period update and the
finality updates; the sync committee's BLS signatures: the bootstrap's 512 keys valid and summing to its aggregate key,
and the aggregate signature of the period update and of both captures' finality updates verified by FastAggregateVerify
under the devnet's genesis validators root and fork versions, in pure Python (`scripts/verifylib/bls12381.py`: the
ethereum/bls12-381-tests v0.1.2 vectors pass, `OfficialVectors` in the test file, which runs where
`vectors/bls12-381-tests-v0.1.2` is present and is skipped in CI's verify job; and it verifies Sepolia's own sync
committee, 474 of 512 signers, in `deploy/testnet/results/v040-live-roundtrip-dryrun/`); each capture's block bound by keccak to its finality update and the
vault's account and slot proofs to that header's state root; the LEZ instance's id recomputed over the devnet's
configuration; the LEZ transactions that applied these files, decoded from session B's driver export
(`lez/session-b/driver-export.tar.zst`: the zone's blocks 60 to 214 rehashed, each naming its parent's, up to the
proven tip, the checkpoint journal's words 13 and 14; `checkpoint/blocks.tsv`'s rows name the same hashes): the Init carries the configuration, the checkpoint and bootstrap.ssz's
compact form, the three Opens the compact forms of update_0.ssz and both captures' finality updates, the four adoption
parts the committees' keys, all byte for byte; then the zone piece's round-trip checks over this record: attestations, burns, the
three Groth16 seals under RISC Zero 3.1.0, the vault's records, the journal's words; about 13 s). The same files through Helios 0.12.0 and the
program's step path: `cd crates/ferrata-spectests && cargo test --release --locked --test helios_step_oracle
devnet_real_cl` (0 disagreements; CI's test job runs it with the workspace's tests).

**Earlier attempt (its log lines open logs/zone-bridge.log):** the first zone run (15:20Z) applied the devnet's
bootstrap on LEZ (Init and both adoption parts), then the program refused period 0's update as Lodestar served it
then: `refused 50 (code 50)`, `NotFinalized` (crates/ferrata-core/src/error.rs: not a finality update), the native
store too ([`attempt-1/driver-a.log`](attempt-1/driver-a.log), kept from that run; its devnet's files were not). That
update itself was not kept; the laptop probe's, fetched at the same point of its chain (head slot 128), is attested
at slot 1, before the first finality, with a zero finality branch (`e2e/realcl/probe-2026-11-28/update_0.ssz`). Since
then lcbase.py writes the period update only if it is a finality update (this run's was: attested at slot 128, it
finalizes the checkpoint), and crown-driver needs none inside the checkpoint's period. A devnet stopped and restarted
under Gloas does not resume (tried on the laptop probe: Lodestar v1.51.0 cannot build on its restart anchor,
`PROTO_ARRAY_ERROR_UNKNOWN_PARENT_BLOCK`; `e2e/realcl/devnet.sh`'s header), so this run kept it up from the zone stage
to the vault stage.
