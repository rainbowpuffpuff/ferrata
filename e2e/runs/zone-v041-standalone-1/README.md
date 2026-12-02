# LEZ v0.4.1's standalone sequencer: a public and a private transfer with receipts, LEZ's sealed wallet, and the chain's own genesis salt and zone id

**Run:** from `checkpoint/`, `ZONE_LEZ=<LEZ v0.4.1's tree> attestor/zone-v040.sh standalone <bundle>
e2e/runs/zone-v041-standalone-1 60` on the build machine (the desktop), 1 December 2026, 14:33:11–14:36:22 UTC (191 s, exit 0)
([`run.log`](run.log), [`facts.json`](facts.json)). That window, the seconds and the exit status are the build machine's
step log of the run, which is not part of this record; [`run.log`](run.log)'s own lines span 14:33:12–14:36:18. The
tree was `lez-041` at `0c87938d`. The bundle is
`checkpoint/attestor/zone-bundle.sh v0.4.1`'s (sha256 `703ebe43…d466d`, in `facts.json`), the one
`../zone-bridge-v041/`'s zone stage built on before its programs were added: LEZ v0.4.1 (`34782113`)'s own
`sequencer_service` with its `standalone` feature (its mock Bedrock actor; no Logos Blockchain node in this run), LEZ's
`wallet`, and r0vm 3.1.0 (v0.4.1 keeps v0.4.0's RISC Zero pins); each binary's sha256 is in `facts.json`. Nothing was
sent to any public network; RISC0_DEV_MODE was unset for the sequencer and the wallet (real proofs, verified). No
`ZONE_PROGRAM` was given, so no program was deployed (below).

**What it shows, each from the record:**

| | |
|---|---|
| The standalone sequencer on LEZ's `local.json` (finality_depth 35, no exit_delay: LEZ PR 1026; v0.4.1's `local.json` also carries the genesis `salt`, below) | block 2 16 s after start, block 13 after 186 s |
| The chain's genesis salt, drawn by `setup --create-channel` (LEZ #1168: a fresh one per chain, so this chain's zone is its own) | `31b1ba882b0781099ab8185603bc3fcc91c87f7533bbd9b27b2aa3ceb32d6ed0` (`facts.json` `genesis_salt`; the same salt in the sequencer's startup config, [`logs/sequencer.log`](logs/sequencer.log)) |
| The chain's zone id, the sequencer's `getZoneId` answer (LEZ #1168: every signature of this chain is bound to it) | `24596a934c0105c4f0114f35771f13d6930cf3a94844906db9efefacce86c0ab` (`facts.json` `zone_id`; re-derived below) |
| LEZ's wallet, its storage sealed under a password made for the run (LEE_WALLET_PASSWORD; LEZ PR 987, already in rc3) | `storage.json` holds `version`, `kdf`, `nonce`, `ciphertext` (`wallet_storage_sealed`); `check-health` passed |
| LEZ's published local test account imported by `account import public --secret` (v0.4.0's form, kept in v0.4.1) | `Public/7VDm7YRP…oain`, the v0.4.1 tree's own `PUB_ACC_A_TEXT_ADDR` |
| A public transfer of 1,000 to a new account; its receipt from the sequencer (`getTransactionReceipt`, LEZ PR 1107) | `success: true`; storage gas 621 bytes, base fee 4,968; the new account holds 1,000 |
| A transfer of 500 into a new private account of the wallet: the privacy circuit proven by the wallet (r0vm 3.1.0), verified by the sequencer | proven and sent in 138 s; receipt `success: true`, execution gas 409,764, storage gas 235,661 bytes (a private transaction metered by its size: LEZ PR 1044), base fee 5,163,400 |
| The blocks as the sequencer serves them (`getBlock`, base64 Borsh): [`blocks/`](blocks/) | block 2 and the transfer's block 3, read by the test network's block readers |

The public and the private transaction paid the same whole gas price, 8 per gas unit (4,968 = 8 × 621;
5,163,400 = 8 × (409,764 + 235,661)).

**The zone id, re-derived from the record:** LEZ v0.4.1 derives a chain's zone, once its genesis applies, as
SHA-256(`"/LEZ/v0.4/GenesisZone"` ‖ channel id ‖ genesis block hash) (`lez/chain_state/src/apply.rs`, `genesis_zone`;
the channel id is the state's zone until then, `lez/sequencer/genesis/src/lib.rs`, `build_initial_state`). The channel id
(`0101…01`) is in the sequencer's startup config ([`logs/sequencer.log`](logs/sequencer.log)), and the genesis block's
hash is the block 2 record's `prev_block_hash` ([`blocks/block-2.json`](blocks/block-2.json), decoded with
v0.4.0's layout, its own hash recomputed). SHA-256 of the three gives
`24596a934c0105c4f0114f35771f13d6930cf3a94844906db9efefacce86c0ab`, the zone id the run's `getZoneId` answered and
`facts.json` records — so the signatures of this chain are bound to the zone its own genesis salt set it apart by.

Checked by `python3 -I checkpoint/attestor/check_zone_v040.py --tag v0.4.1 e2e/runs/zone-v041-standalone-1`
(`facts.json: ok`), and offline by `python3 -I scripts/verify.py lez041-run-standalone` (the figures above re-derived
from the records, the README held to them).

**Not in this run:** a program deployed (`zone-v040-standalone-1/` deployed `ferrata_rebate` on v0.4.0; no `ZONE_PROGRAM`
was given here, so LEZ #1165's deploy-time loader caps — at most 8 PT_LOAD segments, 4 MiB summed p_memsz — are not
exercised by this record; the guests are measured against them in
[`lez/results/v0.4.1/image-ids.md`](../../../lez/results/v0.4.1/image-ids.md)); a `wallet program call`; a Logos
Blockchain node (the standalone build has none; see `../zone-v041-vote-1/` and `../zone-bridge-v041/`). The private
transfer's receipt is not in [`logs/private.log`](logs/private.log) (truncated during the wallet's transaction dump, as
on v0.4.0) but in [`run.log`](run.log) and `facts.json`.

**Its paths:** the records were scrubbed with `scripts/scrub_records.py` (the run's scratch as `work/`;
[`scrub.txt`](scrub.txt): 11 files, 2 rewritten, none names the machine — the 11 are the record's 10 data files and
`scrub.txt` itself, which zone-v040.sh's redirect creates before the scrub walks the folder; this README was
added later, so the folder holds 12 files).
