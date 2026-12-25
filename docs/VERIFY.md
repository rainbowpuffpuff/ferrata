# Verify Ferrata from a terminal

A reviewer's path from `git clone` to every check this repository can make of its own evidence, without trusting
the prose: first the offline checks (minutes; Python, and Node or Foundry for a few), then the online ones
(read-only requests to public endpoints), then the named tests with their toolchains, then a round trip of your own
between Sepolia and our own LEZ test network. Every check prints what it re-checked and against what, and exits
non-zero on a failure.

Nothing here is audited. Since 18 December 2026 Ferrata runs on LEZ's public testnet, which Logos runs (LEZ v0.4.1),
with its vault on Sepolia: [testnet041.md](testnet041.md) re-checks that run, and so does `testnet041-online`
(section 2). The test network of sections 4 and 5 is ours, on LEZ v0.4.0-rc3. Its RPC did not answer on 22 December
or on 24 December 2026; the online checks that read it then skip.

## 1. Clone, then every offline check

You need git and Python 3.11 or later; Node 20 or later for seven of the checks, OpenSSH's `ssh-keygen` and
`sha256sum` for the Basecamp release check, Foundry (anvil, cast, forge) for four,
and for one of those, the deploy tool's, the vault built first (`cd vault && forge install --no-git
foundry-rs/forge-std@v1.10.0 OpenZeppelin/openzeppelin-contracts@v5.4.0 risc0/risc0-ethereum@v3.1.0 && forge build`):
without them those checks are skipped, and say so. Nothing else is built or installed.

```sh
git clone https://github.com/rainbowpuffpuff/ferrata && cd ferrata
python3 -I scripts/verify.py --list            # every check: its family, mode, requirement rows and EVIDENCE rows
python3 -I scripts/verify.py --all             # the 175 quick offline checks: 19 min on an 8-core laptop (30 Nov, for 156 of them)
python3 -I scripts/test_verify.py              # the tamper tests: a few minutes (320 s on that laptop)
python3 -I scripts/test_verify_lc.py           # the light-client records' tamper tests: seconds
python3 -I scripts/test_verify_zone.py         # the four-key rc3 run's tamper tests: seconds
python3 -I scripts/test_verify_lez040.py       # the LEZ v0.4.0 port's checks' tamper tests: seconds
python3 -I scripts/test_verify_lez040_rc5.py   # the rc5 record and C20 decision's tamper tests: seconds
python3 -I scripts/test_verify_lez040_ids.py   # the v0.4.0 image-id records' tamper tests: seconds
python3 -I scripts/test_verify_lez040_runs.py  # the v0.4.0 zone runs' tamper tests: seconds
python3 -I scripts/test_verify_lez040_clients.py  # the clients' v0.4.0 records' tamper tests: seconds
python3 -I scripts/test_verify_zone_v040_realcl.py  # the real-consensus-layer round trip's tamper tests: seconds
python3 -I scripts/test_verify_f13.py          # the F.13 fee records' tamper tests (ADR 0046's and ADR 0048's): seconds
python3 -I scripts/test_verify_f7.py           # the F.7 runs' records' tamper tests: seconds
python3 -I scripts/test_verify_bridge.py       # the bridge records' tamper tests: seconds
python3 -I scripts/test_verify_bridge_rows.py  # the remaining bridge-row records' tamper tests: seconds
python3 -I scripts/test_verify_zone_v040.py   # the LEZ v0.4.0 four-sequencer round trip's tamper tests: seconds
python3 -I scripts/test_verify_lez040_device.py  # the v0.4.0 device proofs' tamper tests: seconds
python3 -I scripts/test_verify_privacy_real040.py  # the v0.4.0 real-proof privacy record's tamper tests
python3 -I scripts/test_verify_f13_lez.py      # ADR 0048's LEZ-side fee records' tamper tests: seconds
python3 -I scripts/test_verify_sec.py          # the security rows' checks (RISC Zero selectors, phase split)
python3 -I scripts/test_verify_lezcore.py      # the lez_core build, U.9, R.7 and U.1 records' tamper tests: seconds
python3 -I scripts/test_verify_lez041.py       # the LEZ v0.4.1 port's checks (selector, image ids, catalogue): seconds
python3 -I scripts/test_verify_daemons.py      # the importer's and the monitor's measured runs (P.6), tampered: seconds
python3 -I scripts/test_verify_gasdrop.py      # the gas drop's runs with real proofs (U.5, Priv.7), tampered: seconds
python3 -I scripts/test_verify_basecamp041.py  # the mini-app's runs in Logos Basecamp (U.1, U.2, U.5, Priv.7), tampered: seconds
python3 -I scripts/test_verify_rulea.py        # rule (A)'s checkpoints made by two Logos modules (U.1), tampered: seconds
python3 -I scripts/privacy/check-results.py --self-test  # the privacy gate's planted leaks and weakened detectors
python3 -I scripts/privacy/test_v040.py        # the privacy suite on v0.4.0's wallet shape
python3 -I scripts/privacy/test_lez040_layout.py  # v0.4.0's account layout as the privacy suite reads it
```

The same list as CI's `verify` job runs it (`scripts/test_verify.py` holds the two lists equal).

Each check prints one block, for example:

```text
PASS  run-record  [run-record, offline]  0.1 s
      rows RFP-021 S.1, RFP-022 S.1 · EVIDENCE 242, 248, 271
      re-checked: lez/updater/results/public-network-run/summary.json and RECORD.md: updates applied, committee ...
      against:    the transaction list lez/updater/results/public-network-run/transactions.tsv (one line per ...
      as of LEZ block 25776 (2026-11-26T10:17:22.807Z), as chain.json records it: 2117 transactions to the attestation
      program; the list and chain.json agree (times, hashes, 3 pauses, instances, counters); not read from the chain
      here (run-record-online does)
```

and the run ends with `N checks in T s: N PASS, 0 FAIL, 0 SKIP`. The exit status is 1 if a check failed, 0
otherwise; `--strict` makes a skip a failure too (CI's `verify` job runs `--all --offline --strict`). A check holds a
row's wording to its record: `lc-stage4-attest-costs`, for one, holds RFP-021 P.1's "at most 32.4% of LEZ's 5M target"
to the largest recorded case, 1,619,960 cycles, which is 32.3992% (it failed on the row's earlier "at most 32%" until
the row was corrected); `bridge-import-claim-costs` holds RFP-022 P.2's stated B1 harness range, 231,635–237,169, to
the B1 record's four applied `ImportRoot` cases (it failed on the earlier "237,140", below the vault-B import's
237,169).

What the offline checks re-check, by family (`--list` gives each check):

| Family | Re-checks | Against |
|---|---|---|
| `record` | the numbers the documents state, re-derived from the committed records of the runs (refusal codes and case counts of the light client's security records, the lab's roots, the day-one rehearsal, the M0 checks, the performance figures and state-growth projections regenerated byte for byte, CI's round trip rebuilt against LEZ v0.4.0-rc3, the return leg over four LEZ v0.4.0-rc3 sequencers: its inscriptions, checkpoint, refusals, payments, fork rehearsal and the attestors' resources, the `zone-rc3-multi-*` checks) | the records' own per-case data, and the figures EVIDENCE.md and the status rows state |
| `hash` | the site's manifest, the deployed programs' image ids, the recorded light-client data, the accumulator vectors | git blobs, `docs/image-ids.md`, the fixtures' `SHA256SUMS`, an independent regeneration |
| `seal` | every recorded Groth16 seal (RISC Zero 3.0.0 and 3.1.0), verified in pure Python | its image id and journal; the verifier key of RISC Zero's release |
| `signature` | the Basecamp release's sums, signed with ssh-keygen and minisign | the committed release key and its published fingerprint |
| `run-record` | the light client's unattended run on our test network (section 4) | its transaction list and `chain.json`, against each other |
| `docs` | the row-to-test map, the decision log, the guides, the links, the IDLs, the audit scope's generated inventory | the tracked files and CI's jobs |
| `unit` | the repository's own tools under their tests (Python and Node) | their test cases |

The tamper tests run each family's checks on a copy of the repository with one piece of evidence altered (a byte of a
seal, a transaction hash, a recorded number, a manifest hash, a signature) and require a failure, so a check that
passes whatever its input is caught.

The port to LEZ v0.4.0 ([port-v0.4.0.md](port-v0.4.0.md)) has checks of its own, `lez040-*`, selected by their ids or by
EVIDENCE rows 301-323 (`python3 -I scripts/verify.py evidence:302`, for example; each check a row's re-check names declares that row). They do not claim a deployment: the
test network still runs LEZ v0.4.0-rc3, and the port is in progress. `lez040-spel` adds SPEL's v0.4.0 run to RFP-021 U.4
and RFP-022 U.4 (row 301). The related `lezcore-*` checks below cover `lez_core` at its unchanged **v0.4.0-rc1** pin;
they are the records of the U.1, U.9 and R.7 runs, each at the module tree its requirement row names, not evidence that `lez_core` was ported to v0.4.0.

| Check | Re-checks | Against |
|---|---|---|
| `lez040-selector` | `lez/scripts/lez-select.sh`: the four tags' commits, LEZ's RISC Zero pins at each, the `lez-040` feature, the committed selection (rc1), the lockfile patches | LEZ's tags as GitHub listed them on 28 November 2026 ([`port-v0.4.0/lez-tags.json`](port-v0.4.0/lez-tags.json)), the manifests, the lockfiles |
| `lez040-image-ids` | each image-id record of guests built on v0.4.0 ([`port-v0.4.0/image-ids/`](port-v0.4.0/image-ids/)) | git's blobs at the commit it was built from, for every input of that build: the ids are this tree's (where a clone lacks that commit, a commit of the port's unpublished history, the record's `sources.tsv`, which is held to git's tree wherever the commit is present) |
| `lez040-spel` | the records of SPEL's run on LEZ v0.4.0 (`idl/generated/*-lez-a255b42c*`): the generated IDLs message by message and type by type, the logs' figures | the hand-written IDLs, the same run on rc3 at the same tree, the committed vectors |
| `lez040-run-standalone`, `lez040-run-four-keys`, `lez040-run-vote-1`, `lez040-run-vote-2` | the zone runs on LEZ v0.4.0 (`e2e/runs/zone-v040-*/`): blocks, receipts, fees, inscriptions, the committee's vote, a stake released under L1 finality | the runs' raw blocks (decoded, hashes recomputed), node answers and logs, counted independently of the runs' own tools; the image-id record for the deployed program |
| `lez040-run-cli-e2e` | the `ferrata` CLI's end-to-end round trip on LEZ v0.4.0 in dev mode (`cli/results/v040-e2e-1/`) | its README against cargo's test logs (a log record: the run is not repeated offline) |
| `lez040-run-harness` | CI's v0.4.0 harness and updater shards run on a laptop, before and after the core's fixes ([`port-v0.4.0/harness-a7a45cb6/`](port-v0.4.0/harness-a7a45cb6/README.md), [`port-v0.4.0/harness-cec9d834/`](port-v0.4.0/harness-cec9d834/README.md)): per-shard counts, every failed or ignored test named, the updater shards' results | its README against the record's cargo lines (a log record: the run is not repeated offline) |
| `lez040-rc5` | C20's decision not to follow LEZ v0.4.0-rc5 ([`port-v0.4.0/lez-rc5.json`](port-v0.4.0/lez-rc5.json)): the releases, branches, range and pull requests; every quotation of the row verbatim in its pull request; every changed file in a class the row decides; on Ferrata's side, no call of the core FFI's sequencer functions, the zone scripts' devnet configuration and the test network's fee reserve | the record as GitHub served it on 28 November 2026; the tree |
| `lez040-run-ci` | GitHub's own runs of the v0.4.0 CI jobs: on the published port commit ([`port-v0.4.0/ci-6a539b7f/`](port-v0.4.0/ci-6a539b7f/README.md), run 46129891225) and on the integrated port `82594a81`, where every job passed ([`port-v0.4.0/ci-82594a81/`](port-v0.4.0/ci-82594a81/README.md), run 46193290442, ci.yml's seven; [`port-v0.4.0/ci-seq-82594a81/`](port-v0.4.0/ci-seq-82594a81/README.md), run 46193311538, sequencer.yml's three with the records they uploaded); and on the side branch `lez-040-next` at `51a246c2`, where every job passed too ([`port-v0.4.0/ci-51a246c2/`](port-v0.4.0/ci-51a246c2/README.md), run 46222296900, ci.yml's seven; [`port-v0.4.0/ci-seq-51a246c2/`](port-v0.4.0/ci-seq-51a246c2/README.md), run 46222303871, sequencer.yml's three) and at `8489a055` (F-1 merged), where every v0.4.0 job passed ([`port-v0.4.0/ci-8489a055/`](port-v0.4.0/ci-8489a055/README.md), run 46243331664, ci.yml's seven; [`port-v0.4.0/ci-seq-8489a055/`](port-v0.4.0/ci-seq-8489a055/README.md), run 46243337345, sequencer.yml's three) and `e7583f49` ([`port-v0.4.0/ci-seq-e7583f49/`](port-v0.4.0/ci-seq-e7583f49/README.md), run 46252903543, sequencer.yml's three) and `9ee0aabd` ([`port-v0.4.0/ci-9ee0aabd/`](port-v0.4.0/ci-9ee0aabd/README.md), run 46339821575, ci.yml's seven; [`port-v0.4.0/ci-seq-9ee0aabd/`](port-v0.4.0/ci-seq-9ee0aabd/README.md), run 46339826017, sequencer.yml's three) and `e267e2c7` ([`port-v0.4.0/ci-e267e2c7/`](port-v0.4.0/ci-e267e2c7/README.md), run 46353321300, ci.yml's seven; [`port-v0.4.0/ci-seq-e267e2c7/`](port-v0.4.0/ci-seq-e267e2c7/README.md), run 46353329421, sequencer.yml's three) and `64a93fdc` ([`port-v0.4.0/ci-64a93fdc/`](port-v0.4.0/ci-64a93fdc/README.md), run 46480308604, ci.yml's seven; [`port-v0.4.0/ci-seq-64a93fdc/`](port-v0.4.0/ci-seq-64a93fdc/README.md), run 46480314903, sequencer.yml's three) and `f078d040` ([`port-v0.4.0/ci-f078d040/`](port-v0.4.0/ci-f078d040/README.md), run 46888000080, ci.yml's seven; [`port-v0.4.0/ci-seq-f078d040/`](port-v0.4.0/ci-seq-f078d040/README.md), run 46887990993, sequencer.yml's three; and on the public testnet's branch `testnet-041` at `3ddf5c24` ([`port-v0.4.0/ci-3ddf5c24/`](port-v0.4.0/ci-3ddf5c24/README.md), run 50713418809, ci.yml's seven; [`port-v0.4.0/ci-seq-3ddf5c24/`](port-v0.4.0/ci-seq-3ddf5c24/README.md), run 50713465336, sequencer.yml's three; and at `aba973eb`, [`port-v0.4.0/ci-seq-aba973eb/`](port-v0.4.0/ci-seq-aba973eb/README.md), run 50730906544, sequencer.yml's three; and at `bad8d7ca`, [`port-v0.4.0/ci-bad8d7ca/`](port-v0.4.0/ci-bad8d7ca/README.md), run 50804866825, ci.yml's seven; [`port-v0.4.0/ci-seq-bad8d7ca/`](port-v0.4.0/ci-seq-bad8d7ca/README.md), run 50804874044, sequencer.yml's three; and at `3cca62f7`, [`port-v0.4.0/ci-3cca62f7/`](port-v0.4.0/ci-3cca62f7/README.md), run 51086085833, ci.yml's seven; [`port-v0.4.0/ci-seq-3cca62f7/`](port-v0.4.0/ci-seq-3cca62f7/README.md), run 51086111919, sequencer.yml's three; and at `f4ec1aac`, [`port-v0.4.0/ci-f4ec1aac/`](port-v0.4.0/ci-f4ec1aac/README.md), run 51138866361, ci.yml's seven; [`port-v0.4.0/ci-seq-f4ec1aac/`](port-v0.4.0/ci-seq-f4ec1aac/README.md), run 51138914693, sequencer.yml's three; and at `c0be052a`, [`port-v0.4.0/ci-c0be052a/`](port-v0.4.0/ci-c0be052a/README.md), run 51224752237, ci.yml's seven; [`port-v0.4.0/ci-seq-c0be052a/`](port-v0.4.0/ci-seq-c0be052a/README.md), run 51224751534, sequencer.yml's three; and at `3fc1253d`, [`port-v0.4.0/ci-3fc1253d/`](port-v0.4.0/ci-3fc1253d/README.md), run 51419259377, ci.yml's seven; [`port-v0.4.0/ci-seq-3fc1253d/`](port-v0.4.0/ci-seq-3fc1253d/README.md), run 51419254989, sequencer.yml's three; and at `18d2ea27`, [`port-v0.4.0/ci-18d2ea27/`](port-v0.4.0/ci-18d2ea27/README.md), run 51472897456, ci.yml's seven; [`port-v0.4.0/ci-seq-18d2ea27/`](port-v0.4.0/ci-seq-18d2ea27/README.md), run 51472930977, sequencer.yml's three; and at `3e67041e`, [`port-v0.4.0/ci-3e67041e/`](port-v0.4.0/ci-3e67041e/README.md), run 51519566657, ci.yml's seven; [`port-v0.4.0/ci-seq-3e67041e/`](port-v0.4.0/ci-seq-3e67041e/README.md), run 51519570858, sequencer.yml's three; and at `72939ed6`, [`port-v0.4.0/ci-72939ed6/`](port-v0.4.0/ci-72939ed6/README.md), run 51623652750, ci.yml's seven; [`port-v0.4.0/ci-seq-72939ed6/`](port-v0.4.0/ci-seq-72939ed6/README.md), run 51629206825, sequencer.yml's three; and at `cb631796`, [`port-v0.4.0/ci-cb631796/`](port-v0.4.0/ci-cb631796/README.md), run 51653748766, ci.yml's seven; [`port-v0.4.0/ci-seq-cb631796/`](port-v0.4.0/ci-seq-cb631796/README.md), run 51653766483, sequencer.yml's three; and at `d8a725f4`, [`port-v0.4.0/ci-d8a725f4/`](port-v0.4.0/ci-d8a725f4/README.md), run 51674319951, ci.yml's seven; [`port-v0.4.0/ci-seq-d8a725f4/`](port-v0.4.0/ci-seq-d8a725f4/README.md), run 51674340075, sequencer.yml's three): each job's conclusion; for ci.yml each shard's selection of v0.4.0 and the totals of its test results, the privacy suite's summary, the ids the guests job printed; for sequencer.yml every step as the workflow writes it at the run's commit, CI's Check step's lines, and CI's check run again on the job's own records with its clock at that step | `run.json`, the logs and the records as GitHub served them, pinned by `SHA256SUMS` (`scripts/fetch-ci-run.py`, `gh run download`); `sequencer.yml` at the run's commit; `lez/results/v0.4.0/ids-v0.4.0.tsv`; `docs/image-ids.md` |
| `lez040-run-ci-zone` | `sequencer.yml`'s job `sequencer-zone-v040` run on the build box as GitHub runs it (`e2e/runs/ci-zone-v040/`): CI's own check step re-run on the record, the six steps in order each exit 0, every run step of the job among the commands the record ran, and which of the job's inputs changed since | the record's facts, steps and README; the workflow; git's blobs at the run's commit |
| `lez040-run-ci-zone-gate` | the same on the job's gating run, every step as `sequencer.yml` writes it at an earlier tree and at `61d40bde`, whose files the job reads equal the integrated tree's (`e2e/runs/ci-zone-v040-gate/`, `e2e/runs/ci-zone-v040-gate-2/`) | as above |
| `lez040-run-sequencer-attest` | `sequencer.yml`'s job `sequencer-attest-v040` run on the build box as GitHub runs it (`e2e/runs/ci-sequencer-attest-v040/`): CI's own check stage re-run on the record with its clock at the run's end (every phase's outcomes by exact count and name, the private attestation applied, the images, instance A at Sepolia's root), the steps up to the run each exit 0, the run's guest ids the documented v0.4.0 ones | the record's `records/`, `fresh/`, `guest-ids.tsv` and `ci/steps.txt`; `docs/image-ids.md` |
| `lez040-run-sequencer-attest-gate` | the same on the job's gating run, every step as `sequencer.yml` writes it at an earlier tree and at `61d40bde`, whose files the job reads equal the integrated tree's (`e2e/runs/ci-sequencer-attest-v040-gate/`, `e2e/runs/ci-sequencer-attest-v040-gate-2/`, its check step exit 0) | as above |
| `lez040-run-zone-bridge-realcl` | the bridge's round trip on a LEZ v0.4.0 zone of four with a real consensus layer (a local devnet: reth and Lodestar, interop validators): the attestations, the burn root, the Groth16 checkpoint and release seals and the vault's records, as `lez040-run-zone-bridge` holds the stand-in run's (`e2e/runs/zone-bridge-v040-realcl/`) | the record's zone, checkpoint, release, manifest and vault files |
| `lez040-run-web`, `lez040-run-roundtrip`, `lez040-run-matrix` | the clients' runs on LEZ v0.4.0's own sequencer (`deploy/testnet/web/results/v040-live-1/` and `-2/`: the wallet page's send applied and the explorer on the live chain; `e2e/runs/v040-roundtrip-1/`: the `ferrata` tool's bridge path deposit to burn and the clients on that zone; `cli/results/v040-version-matrix-*/`: every client's version check) | the records' blocks, wires, steps and matrices, recomputed (`scripts/verifylib/checks_lez040_clients.py`) |
| `lez040-run-roundtrip-release` | [`e2e/runs/v040-roundtrip-2/`](../e2e/runs/v040-roundtrip-2/README.md): all 14 steps from deposit through release and replay refusal on v0.4.0, the balance changes, the checkpoint's per-block hashes, journal and accepted vault state, and the release payout | the recorded blocks, wires, checkpoint, vault calls and events, guest ids and the checker's independently recomputed statements. This is CI's dev-mode round trip with its named stand-ins and the pre-F-1 rule (B) guest, not a public deployment |
| `lez040-run-device` | [`lez/results/v0.4.0/p4-minimum/`](../lez/results/v0.4.0/p4-minimum/README.md): the three private transitions really proven on v0.4.0 at the declared minimum device (8 CPUs, 16 GiB, r0vm 3.1.0), their cycles, sizes, times, memory and receipt verification, plus the pins used by `device_workload` | the receipts, session and summary records and `scripts/verifylib/checks_lez040_device.py`; a recorded run, not a fresh proof made by this check |
| `lez040-run-zone-bridge` | [`e2e/runs/zone-bridge-v040/`](../e2e/runs/zone-bridge-v040/README.md): the four-key v0.4.0 round trip's attestations, real pre-F-1 rule (B) checkpoint, two real releases, replay refusals and vault calls | its zone and proof records, journals and seals. The current post-F-1 proof over that checkpoint is held separately by `lez040-checkpoint-pins` |
| `lez040-privacy-real` | [`port-v0.4.0/privacy-real-v0.4.0/`](port-v0.4.0/privacy-real-v0.4.0/README.md): 40 real private v0.4.0 transactions, 20 real releases, every release journal against its public transaction and event, checks 0-4 (29 of 29), and the dev-mode companion against hash-pinned **pre-F-1** published tables | the raw LEZ/vault records, `proofs.json`, RISC Zero 3.1 verification and pinned blobs at `37769a33`. The pre-exits post-F-1 tables were checked by the recorded privacy job at `8489a055`; ADR 0066 records that the later post-exits tables await a run at their inputs. Neither comparison turns this into a fresh post-F-1 real-proof run |
| `lezcore-build-1129` | [`modules/results/lez-core-v04-2026-11-29/`](../modules/results/lez-core-v04-2026-11-29/README.md): attempt 1's HTTP 403 on the recursion-circuit archive, 60 and 64 unit tests; attempt 2's builds after fetching the same SHA-256 archive from RISC Zero; the later close patch's build and 66 tests; package hashes | both attempts' full Nix logs, step statuses, test outputs, archive hash/URL and package hashes. `lez_core` remains at its v0.4.0-rc1 pin; this check does not rebuild it |
| `lezcore-u9-scenario-z` | [`e2e/runs/endpoints-lezcore-5/`](../e2e/runs/endpoints-lezcore-5/README.md): Qt Quick Test 4 of 4 and scenario Z 13 of 13, three save/close/open wallet switches, a block read through each and equal registry reads, with the build record's package | the Qt output, every module call/reply, `lez_core`'s own report and the package hashes; a recorded run |
| `lezcore-r7-kill` | [`e2e/runs/seqnet-lezkill-1/`](../e2e/runs/seqnet-lezkill-1/README.md): both module hosts killed between the private claim's proof and send, nothing forwarded while held, the claim made again and one release paid; 18 of 18 checks | the proxy and kill logs, independently read LEZ/Ethereum chains and transaction lists; dev-mode proofs and a recorded run |
| `lezcore-u1-logoseth` | [`e2e/runs/seqnet-logoseth-6/`](../e2e/runs/seqnet-logoseth-6/README.md): the mini-app's round trip and admin through Logos's own send stack and `lez_core`, including every read, both LEZ sends, each approval, the intentional cap refusal and the sunset refusal | Qt output, the LEZ/Ethereum transaction lists, module reports, approval records and package hashes; dev mode and a recorded run |
| `lez040-checkpoint-pins` | before F-1, the superseded 17-word rule (B) fixture and proof and the pair the deploy tool refuses; since F-1, the current 18-word rule (A)/(B) ids in `vault/script/deploy_core.py` and the v0.4.0 template, both real-proof fixtures and their suites. For rule (B), [`e2e/runs/zone-bridge-v040-f1/`](../e2e/runs/zone-bridge-v040-f1/README.md)'s input, expected journal, receipts and seal; for rule (A), [`e2e/runs/zone-v040-rule-a-f1/`](../e2e/runs/zone-v040-rule-a-f1/README.md)'s candidate proof, input, meta, receipts and seal | the current and superseded image-id records, the recorded pre-F-1 inputs, the prover word appended by ADR 0063, checkpoint-core's fixture tests and the vault's real-proof fixtures. It checks pins and proof records, not rule (A)'s unmade second proof or a deployment |
| `lez040-ci-gates` | each v0.4.0 CI job (`ci.yml`'s `lez-040`, `lez-040-privacy`, `lez-040-guests`; `sequencer.yml`'s `sequencer-zone-v040`, `sequencer-attest-v040`, `sequencer-roundtrip-v040`) runs without `continue-on-error` only if a recorded run of it (every shard; each step shown with its log) passed at a commit that is an ancestor of this tree, with the job's own lines (and the workflow's settings, and a job its code parses) as here, and where no file the job reads differs: every file of the trees it builds and runs, and outside them any file its steps or code name (scripts count once something it runs names them); records in new `e2e/runs/` directories and docs no code names may differ | GitHub's run records (`docs/port-v0.4.0/ci-*/run.json`, through `lez040-run-ci`), the box runs' records (`docs/port-v0.4.0/ci-box-*/`, `e2e/runs/ci-zone-v040*/`, `e2e/runs/ci-sequencer-attest-v040*/`); git's trees at the runs' commits |
| `lez040-run-clients` | the clients on LEZ v0.4.0's standalone sequencer (`cli/results/v040-standalone-1/`): two transfers the web wallet's v0.4.0 codec signed, the second on a rotated key, and a third through the page's network layer | the blocks as served (hashes recomputed), the receipts, lez-read's output (`scripts/test_lez040_decode.py`'s `LiveRun`) |
| `lez040-catalogue` | the catalogue's statuses (rows C1-C20 and S1-S3 present) | the commits, commands and records each status names; a tested row needs a test that a CI job runs on v0.4.0 on every push without `continue-on-error` (read from the workflows with `scripts/ci/ci_model.py`; a `verify.py` re-check alone does not count); a recorded run must be a run's record that another `lez040-*` check reads; a not-ported row links LEZ's pull requests and a record another check reads (`lez040-rc5`) |

The port to LEZ v0.4.1 ([port-v0.4.1.md](port-v0.4.1.md)) has eight checks, `lez041-*`. `lez041-selector`,
`lez041-image-ids` and `lez041-catalogue` hold the port's tag selection, image ids and catalogue to their records.
`lez041-run-zone-bridge`, `lez041-run-harness`, `lez041-run-standalone` and `lez041-run-vote` re-check the runs of
EVIDENCE rows 328 to 330. `lez041-spel` re-checks row 333: released SPEL v0.8.1, unmodified, on LEZ v0.4.1. It holds
the three generated IDLs to the hand-written ones, message by message and type by type, and the 144 and 13 messages it
decoded to `idl/generated/testnet041-messages.tsv`. The eight took 3.6 s together on 22 December 2026.

`testnet041-second-vault` re-checks EVIDENCE rows 366 and 367: the second vault's round trip, its three seals with RISC Zero 3.2.0's key only and its journals against the vault's own record. `risc0-3.2-record` re-checks EVIDENCE row 340: the public return leg's four proofs, made again with RISC Zero 3.2.0. It
holds them to the public run's image ids and journals, verifies each seal in pure Python with its own release's key and
refuses it with the other's, and recomputes the verdicts of the replay on forks of Sepolia. It took 11.3 s on 22 December 2026.
`risc0-3.2-lez-zone` re-checks row 350, LEZ v0.4.1 itself on 3.2.0: the patch moves RISC Zero's crates and nothing else, the
released wallet's 3.1.0 proof was refused, and the 3.2.0 one was accepted with the gas and fee of the run on LEZ as released.
`risc0-3.2-bridge` re-checks row 351, the bridge's whole round trip on four such sequencers: the attestations, the burn root,
the three seals with 3.2.0's key, the journal, the vault's records, and what a node on either version did with the recorded
chains. It took 3.6 s on 22 December 2026.
`testnet041-key-changes` re-checks row 352, the public testnet's own key changes: their hashes, order and signatures from the
public vault's genesis keys on, and the seal of the checkpoint that carries three of them.

**F-1, rule (A), security fixes and the exits vault.** `lez040-checkpoint-pins` and `seals-v3.1` check the committed
post-F-1 proof records independently of their prose. Their executable consumers are named tests too:

```sh
(cd checkpoint && cargo test --locked -p checkpoint-core --features lez-0-4-0)

(cd vault && forge test --match-path test/real/ZoneBridgeV040F1.t.sol)  # post-F-1 rule (B), real verifier 3.1.0
(cd vault && forge test --match-path test/real/ZoneV040RuleAF1.t.sol)   # 17 cases: a rule (A) candidate, not finalisation
(cd vault && forge test --match-path test/StopExits.t.sol)
(cd vault && forge test --match-path test/real/ZoneBridgeV040Exits.t.sol)  # real checkpoint, both recorded burn witnesses
```

The first two real-proof suites exercise `FerrataVaultV040` and its journal-word-17 prover binding. F-1 remains open on
rc3, replacement with a distinct proof can still reassign the fee, and no new whole-zone post-F-1 round trip is claimed.
The rule (A) record has no second beacon-echoing proof, finalisation or release. ADR 0064's exits variant is tested with
both the mock and real verifiers, but is deployed nowhere and is not the deploy tool's selected contract; after the stop
it covers only irrevocable roots and sunset facts the vault already holds, not every stranded position.

The other current security changes have their own tests and documented residuals in
[`security/internal-review-2026-11-27.md`](security/internal-review-2026-11-27.md) §§1-4. Its reproduction commands
include `relayerd::tests`, the monitor's nonce/chain/environment/timeout suites, `test-admin-security.sh`,
`test-deploy-network.sh` and `test_bridge_keys.sh`. They cover the C-2 through C-8 fixes and their negative cases;
C-2 and C-7 remain in part, and C-3's residual fee-field handling on the Logos send route was left open there (fixed
since as C-19, with the relayer's C-18 to C-22 below).
The clients' build record the host gate takes, `cli/results/v040-box-builds-5/` (at `64a93fdc`, with C-8 and the
relayer's C-18 to C-22), ran 114 library tests (the relayer's real-node ones against a local anvil), two key and four
version tests on v0.4.0, and the attestation monitor's 9 + 35 (`v040-client-build-record` re-checks its metadata);
`v040-box-builds-4` (at `9ee0aabd`, before C-18 to C-22) and `v040-box-builds-3` (at `e93fe010`, before C-8) are kept
as history, and the gate takes neither's builds.

`lez040-ci-gates` applied ADR 0065 at `9652f97c` by selecting ci.yml's `8489a055` run and sequencer.yml's `e7583f49`
run; the newest runs of record are GitHub's at `e267e2c7` (`port-v0.4.0/ci-e267e2c7/`, `ci-seq-e267e2c7/`). A later
change to a file those jobs read leaves the tree unqualified until a run of it is recorded; run `python3 -I
scripts/verify.py lez040-ci-gates` to re-evaluate the working tree rather than inferring a current pass from the
recorded runs' success. It is the slowest quick check (it reads the jobs' trees at each run's commit): 558 s of
section 1's 19 minutes on the laptop of 30 November.

`lez040-selector-online` re-reads the tags and v0.4.0's pins from GitHub (section 2); `lez040-image-ids-rebuild`
rebuilds each recorded guest at its commit in a clean worktree beside the repository and compares the ids and the
binaries (`--tests`; `bash scripts/verify-lez040-ids.sh`, minutes, needs LEZ v0.4.0 beside the repository and RISC
Zero's LEZ home); `lez040-spel-rerun` runs SPEL's generator and decoder again on LEZ v0.4.0 and diffs what they
write against the committed records (`--tests`; needs SPEL's tree and LEZ v0.4.0 beside the repository, as
[`idl/README.md`](../idl/README.md) says).

One requirement row, one EVIDENCE row, one family, or the coverage of every row:

```sh
python3 -I scripts/verify.py RFP-021:F.4       # also 021/F.4 or F.4@021; an RFP must be named where both have the row
python3 -I scripts/verify.py evidence:151
python3 -I scripts/verify.py family:seal
python3 -I scripts/verify.py --coverage        # every row of docs/requirements-status.md with its checks
```

A requirement row or EVIDENCE row that no check declares is refused (exit 1), not passed on zero checks; each
check an EVIDENCE row's own re-check command names declares that row (`scripts/test_verify.py`).

## 2. The online checks (read-only)

```sh
python3 -I scripts/verify.py --all --online    # the 26 online checks: about 20 minutes
```

They send only reads (`eth_call`, `eth_getCode`, receipts and logs on Ethereum; `getBlockRange`, `getAccountView` on
LEZ; GETs of the site's files, of beacon-API headers and of GitHub's public API for workflow runs); the clients refuse
anything else. CI's `verify-online.yml` runs them daily. Endpoints: the free public
ones of `scripts/pubnet-endpoints.json`, or yours first with `--sepolia-rpc URL`, `--mainnet-rpc URL`, `--beacon URL`;
our test network's address is in `scripts/reproduce/deployed-programs.json` (`--lez URL` to use another).

| Check | Reads | Shows |
|---|---|---|
| `sepolia-crown-live-1`, `-3`, `-4` | Sepolia | the three live round trips of 11, 12 and 18 November, every transaction against its committed record |
| `sepolia-live-roundtrip` | Sepolia and our test network | the first full round trip on our test network (EVIDENCE row 250), every fact rebuilt from both chains |
| `sepolia-vaults-closed` | Sepolia | the four RISC Zero 3.0 vaults stay closed (every cap zero) |
| `mainnet-risc0-3.0-stopped` | Ethereum mainnet | RISC Zero's Groth16 verifier 3.0.0 is stopped there (its emergency stop paused) |
| `lez-network-programs` | our test network | each deployed program is the one the repository builds (image id, immutable header) |
| `lez-network-head` | our test network and Sepolia beacon APIs | the head block's hash recomputed; each instance's finalized header equal to Sepolia's |
| `run-record-online`, `run-record-counters` | our test network | section 4 |
| `run-record-beacon` | Sepolia beacon APIs | every header the light client applied is Sepolia's canonical block |
| `updater-live-sepolia-beacon` | a Sepolia beacon API | the updater's 8 h live run of 12-13 November, every applied root canonical |
| `site-manifest-online` | the live site | the site serves the files the repository holds |
| `day1-discover-online` | our test network | the day-one kit's read-only probe of the endpoint: health, head, fees, programs, channel, the clock, v0.4 or not |
| `sourcify-status-online` | sourcify.dev | what Sourcify holds for every contract of the crown-live-3 round trip (12 exact matches of EVIDENCE row 122) |
| `sepolia-31-vault`, `sepolia-verifiers` | Sepolia | the RISC Zero 3.1 vault against its deployment record; each vault's verifier 3.1.0, or 3.0.0 only behind closed caps |
| `basecamp-packages-online`, `catalog-index-online` | our test network, GitHub | every Basecamp package served equals its signed sum and carries its two signatures; the module catalog's index names the released packages |
| `gasdrop-terms-online`, `faucet-terms-online` | our test network | the gas drop's published terms and guest; the faucet's published balance equal to the chain's |
| `github-ci-runs` | GitHub's public API | each GitHub Actions run the documents cite concluded as they say (two are recorded failures) |
| `lez040-selector-online` | GitHub (`git ls-remote`, LEZ's `Cargo.toml` at v0.4.0) | the selector's four LEZ tags are GitHub's, and v0.4.0's RISC Zero pins the selector's; a newer tag is reported, not failed |
| `testnet041-online` | LEZ's public testnet, Sepolia, beacon APIs, the Logos Blockchain explorer | the run on LEZ's public testnet ([testnet041.md](testnet041.md), EVIDENCE rows 334 to 339 and 341): `scripts/verify-testnet041.py` over its seven records; it fails if one of that script's checks fails |
| `testnet041-second-vault-online` | the same | the second vault's round trip, on RISC Zero's verifier 3.2.0 (EVIDENCE rows 366 and 367): the same script over the light client's record and that vault's two |
| `risc0-3.2-live` | Ethereum mainnet, Sepolia | the four proofs of EVIDENCE row 340 on RISC Zero's own verifier 3.2.0, found through its router and held to its code hash: each accepted, each refused with one byte changed |

A check that reads our test network skips, and says why, when the network's RPC does not answer.

`run-record-online` reads the network's blocks from block 1 to the record's as-of block (about 40 MB the first
time, a few minutes at the gateway's per-client rate); the blocks it read are kept in `.scratch/verify-cache/` and
read from there on the next run (delete the folder to read them again).

## 3. The named tests (`--tests`)

Every hard requirement row has at least one named test in `scripts/ci/row-tests.toml`; `--tests` runs them, each as
the narrowest command that selects it:

```sh
python3 -I scripts/verify.py RFP-021:F.4 --tests --list    # the commands, without running them
python3 -I scripts/verify.py RFP-021:F.4 --tests
```

They need their toolchains: Rust (`cargo`), Foundry (`forge`), RISC Zero (`r0vm` 3.1.0 for the bridge and checkpoint
guests and LEZ v0.4.0's, 3.0.5 for LEZ's release candidates'; `scripts/ci/install-risc0.sh` installs both), LEZ's
sources beside the repository (`scripts/fetch-upstream.sh`), the consensus vectors (`scripts/fetch-vectors.sh`);
a missing tool is reported as a skip with the command to run once it is there. All of them take hours on one
machine. CI's jobs run most of them (`scripts/ci/check-row-tests.py` shows which job runs which test); 45 run only on a
build machine or by hand (their titles say "not in CI"); 19 are recipes `--tests` lists but never runs, because their
commands have placeholders to fill in or can send transactions (`ferrata-attest … --send`, the day-one kit's `go`):
they print the recipe instead (titles marked "[by hand]").

## 4. The light client's unattended run, from chain data

Since our test network's current chain began on 23 November 2026, a Sepolia instance of the attestation program has
been kept current there by `ferrata-updater`. `lez/updater/results/public-network-run/` reconstructs that run from the
network's public RPC alone: every transaction to the attestation program, decoded (`RECORD.md` gives the figures:
updates applied, committee adoptions and period crossings, every interval between updates, refusals, senders, the
pauses of block production). Its README says what the chain shows and what it does not.

```sh
python3 -I scripts/verify.py run-record             # offline: every figure recomputed from the transaction list
python3 -I scripts/verify.py run-record-online      # the chain: every block read again, every line compared, none missing
python3 -I scripts/verify.py run-record-counters    # each instance's own counter of applied jobs against the chain
python3 -I scripts/verify.py run-record-beacon      # every applied header against Sepolia's beacon chain
```

## 5. A round trip of your own: Sepolia ⇄ our test network, from the command line

What you need: an x86-64 Linux machine with 16 threads and 16 GB for the two private proofs (about 10 minutes each at
16 threads; an hour or more at 8, EVIDENCE row 264), a little Sepolia ETH (0.001 ETH a deposit plus gas), Rust and
LEZ v0.4.0-rc3's sources (`scripts/fetch-upstream.sh`), `r0vm` 3.0.5, and a Sepolia JSON-RPC that serves the vault's
logs from its first block: publicnode's free endpoint answers `pruned history unavailable` for logs older than about a
day; `https://rpc.sepolia.ethpandaops.io` serves them (it rate-limits: the tool stops on its 429s, so run again, or use
your own endpoint). The deployment you use is our test network's (EVIDENCE rows 232, 248): the vault
`0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787` on Sepolia (deployed in block 12,196,188), the bridge program at account
`36iqVMFpfgHrwoeuVvZhXX3caM1JPBJh56PBw5A4H1rk` (image `0x847a4336…7515`), the network's sequencer behind its gateway at
`<network>/rpc` (`scripts/reproduce/deployed-programs.json`).

**The gateway and LEZ's wallet.** The gateway serves at most 50 blocks per `getBlockRange` and meters each client (HTTP
429 with Retry-After). The tool's own reads of the zone page themselves, but LEZ's wallet, which the tool runs to read
your private holdings and to prove a private claim or burn, syncs in ranges of 100 blocks and stops at the first
refusal: against the gateway directly it stops with `syncing the LEZ wallet with the zone: Request rejected 400`.
Run those commands through a local pager that splits each call into pages of 50 and waits out 429: the private-claim
kit's (`deploy/testnet/cli-rc3/kit_helper.py serve`, which `deploy/testnet/cli-rc3/private-claim.sh` starts; reviewed,
on branch `private-kit`, not yet merged), as the rehearsal below did.

```sh
scripts/fetch-upstream.sh                                   # LEZ's sources beside the repository, at ../upstream/
mkdir -p ../ferrata-src && git archive HEAD | tar -x -C ../ferrata-src
deploy/testnet/cli-rc3/build.sh ../ferrata-src              # `ferrata` against LEZ v0.4.0-rc3: ../ferrata-src/cli/target/release/
export PATH=$PWD/../ferrata-src/cli/target/release:$PATH
export FERRATA_ETH_RPC=<a Sepolia RPC with the vault's logs> FERRATA_CHAIN_ID=11155111
export FERRATA_VAULT=0x19499061CeC0BaC2a3E1869Ba5AE6B403aA82787 FERRATA_FROM_BLOCK=12196188
export FERRATA_SEQUENCER=<network>/rpc                      # or the pager's local URL; <network>: scripts/reproduce/deployed-programs.json
export FERRATA_BRIDGE_ACCOUNT=1f2e94ffdf25a3feca4e0750be66700be3812434c8cf53e0eb301bc493336195   # 36iqVMFp…, in hex
export FERRATA_SEED=$HOME/ferrata.seed FERRATA_LEZ_WALLET=$HOME/ferrata-lez FERRATA_LEZ_PASSWORD_FILE=$HOME/ferrata-lez.pass
```

**Which bridge program the network runs** (27 November 2026). Our test network (LEZ v0.4.0-rc3) and its Sepolia vault run `ferrata_bridge_b1` (`0x847a4336…7515`), the bridge
program from before [ADR 0046](decisions/0046-mint-fee-at-deposit.md); this tree builds the program of
[ADR 0048](decisions/0048-protocol-fees-minted-on-lez.md) (`ferrata_bridge_lezfee`, `0x9d02d54d…a321`), whose claims
name no fee schedule (as since ADR 0046) and whose `CollectFees` mints the protocol fees on LEZ, and the network is not
redeployed with it ([`deploy/testnet/F13-REDEPLOY.md`](../deploy/testnet/F13-REDEPLOY.md) is the owner's procedure, not run): ADR 0046's `ferrata_bridge_f13` and this tree's `ferrata_bridge_lezfee` run on no network, only on sequencers we started for one run each (EVIDENCE rows 278 and 283). The two
programs read their claims differently: B1's `Claim` and `ClaimPrivately` carry a fee-schedule range (24 bytes) that
ADR 0046 dropped, and everything else the tool sends or reads (deposits, burns, releases, every account state) is the
same. `ferrata` built from this tree reads the image id the network's program loader names for `FERRATA_BRIDGE_ACCOUNT`
and builds each claim in that program's layout (`cli/wallet/src/deployed.rs`; EVIDENCE row 281): on this network, B1's,
with the fee-schedule range its token state gives (the claim then shows that range, and `ferrata claim` counts the
anonymity set within it, as B1's claims always did); any other image id is refused before a claim or a burn is built, and
`ferrata status` names the program (`zone: bridge program ferrata_bridge_b1 …`). A private claim or burn is proven with
the binary of the program the network runs: the tool compares `--bridge-program`'s image id with the network's before
proving and refuses another. That binary, `ferrata_bridge_b1.bin` (the image `0x847a4336…7515` under "Superseded" in
`docs/image-ids.md`), comes from `scripts/reproduce/deployed.sh build --out DIR`, which rebuilds every program the
network runs from its recorded source commit (B1 is the guest `ferrata_bridge` of the source `main`, built under
`DIR/work/`; `DIR/main.tsv` gives its image id and sha256); `scripts/reproduce-image-ids.sh build` builds this tree's
programs, `ferrata_bridge_lezfee` among them, which this network would refuse. `ferrata-relayer collect-fees` refuses
this network before building anything (B1 has no `CollectFees`). Check its image id with `r0vm --id` before
using it. What has run of this:
the tests of both layouts (B1's frozen encoding vectors, the loader header of LEZ rc1 and rc3, the claim plans and the
module's session against stand-ins), and CI's round trip on a LEZ v0.4.0-rc3 sequencer of our own with the deployed
B1 binary in place of the tree's own program (before the merge with ADR 0048: ADR 0046's vault; the B1 claim code unchanged since): `ferrata` sent its plaintext claim in B1's layout, B1 applied it,
and the burn and release followed, 14 of 14 steps (`e2e/runs/rc3-roundtrip-b1/`, EVIDENCE row 281). A send to our test
network with this tree's tool has not been made (this project sends nothing to it).

| Step | Command | What it printed in the rehearsal of 26 November 2026 (a throwaway seed and keystore, no funds, nothing sent) |
|---|---|---|
| keys | `ferrata keys` | the seed's LEZ public and private accounts `/0`-`/2` and the fingerprints of `kAuth` and `kView` |
| status | `ferrata status` | the vault: its deposits and root, `checkpoints 1`, its caps (10 ETH a day each way), the denominations `[0] 0.001 ETH`, `[1] 0.01 ETH`, `[2] 0.1 ETH` with their fees; the zone: `configuration ready`, the instance `active true, 670 jobs applied`, its newest record, the newest imported root, `burns published: 1` |
| deposit | `ferrata deposit --denomination 0 --keystore me.json --password-file me.pass` (a dry run), then again with `--send --yes` | `--denomination` is the index `ferrata status` lists (`0` is 0.001 ETH here). The dry run: `deposit to the vault 0x1949…2787 on chain 11155111`, the denomination 0.001 ETH plus the 0.000002 ETH relay fee (`total 0.001002 ETH`), the destination `your private LEZ account /0 (hidden: C commits to it)` and the commitment C, `claim delay 10 h after the deposit (from your seed)`, the exact call (`would send: to … value 1002000000000000 data 0xf7edb857…`), what becomes public and what stays private, and `not sent: a dry run` (from the unfunded keystore it also said the call would revert, `OutOfFunds`); a deposit needs no archive endpoint |
| wait for the root | `ferrata scan` | `vault 0x1949…2787: 2 deposits at block 12215803, root 0x09b3…71e7 (equal to depositRoot: checked)` and `deposits of this seed: 0`; with a deposit, `not yet imported` until the network's import timer (every 10 minutes; anyone may import) has imported the vault's root, then `claimable under root(n)` |
| claim, privately | `ferrata claim --bridge-program ferrata_bridge_b1.bin`, then with `--send --yes` (through the pager) | with nothing to claim: `nothing to claim: every deposit of this seed is claimed or refunded`; with a deposit, held for its claim delay (1-12 h from the seed; `--no-delay` shortens it and says what that costs), then proven locally, the fee paid from the network relayer's gas drop (no LEZ of your own needed) |
| burn | `ferrata burn --amount 0.001 --recipient 0xFresh --bridge-program ferrata_bridge_b1.bin`, then `--send --yes` (through the pager) | the wallet synced 25,747 blocks in 20 s through the pager, then, with nothing held, `refused: LEZ bridge program exit code 254 INSUFFICIENT_BALANCE (checked before sending: the holding is 0 base units)`; with a holding, proven locally: the burn note public, the holder not |
| checkpoint | `ferrata status` | the network's relayer proves a rule (B) checkpoint once the zone holds a burn and finalizes it after the vault's window (Δ = 3,600 s): the vault's `checkpoints` count rises |
| release | `ferrata release --burn 0` (a dry run), then `--input-out release.input` | with no burn: `no burn with counter 0 of this seed`; with one, the burn root that covers it and the recipient's amount, or before the checkpoint is final `BurnRootNotAccepted` or `ReleaseDelayNotElapsed` with the time it opens |

The transcripts are in `e2e/runs/verify-cli-rc3-dry/`.

The release is the one step that is not yet yours alone on this network. The vault releases against a Groth16 proof of
the release statement; `ferrata release --prove` makes the succinct proof on your machine, but its wrap to Groth16
needs RISC Zero's prover image (Docker, x86-64), and the network's own path today is its operator's: the input handed
to the host, proven on its GPU prover and sent by its relayer (`ferrata-bridge-release`, `deploy/testnet/README.md`),
which also shows the operator which burn is being released. Either way, the release can be checked from Sepolia like
the earlier round trips (`scripts/verify-sepolia.py`, `scripts/verify-live-roundtrip.py`).

What has been run of this path, and where: every command of the table above, built from this tree against LEZ
v0.4.0-rc3 and run read-only against this network and Sepolia on 26 November 2026, nothing sent (the transcripts
above); the first full round trip on this network, with a deposit through the served wallet, a plaintext claim and burn
signed in the page, and the host's relayer's checkpoint and release (EVIDENCE row 250; `sepolia-live-roundtrip`
re-reads it); the `ferrata` tool's private claim and burn on LEZ sequencers we started (EVIDENCE rows 102, 258) and in
CI's round trip on LEZ v0.4.0-rc1 (job `sequencer-roundtrip`, the public variant, with stand-ins it names); the same
round trip rebuilt against LEZ v0.4.0-rc3, this network's LEZ, on a local standalone sequencer and anvil forking
Sepolia, on 26 November 2026 (`e2e/rc3-roundtrip/run.sh`; records in `e2e/runs/rc3-roundtrip-1/`, its `REHEARSAL.md`
says exactly what ran; `python3 -I scripts/verify.py rc3-roundtrip-record` re-checks them): `deposit`, `scan`,
`claim` held by its delay then sent, the same claim refused, `burn`, the checkpoint, `release` paid and the same
release refused, every step ok. Its claim is the plaintext variant CI runs, not the private one of the table: the
private claim has not been rehearsed against rc3, and its proofs there were RISC Zero's dev mode. The commands of
this table, sending, end to end with your own keys against this network, have not been run by anyone outside the
project yet.
