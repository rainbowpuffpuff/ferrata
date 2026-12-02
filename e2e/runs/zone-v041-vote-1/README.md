# LEZ v0.4.1's committee-voted parameters on a zone of four: two votes change nothing, the third does, Bedrock follows, and the unstake pays under L1 finality — on a chain of its own zone

**Run:** from `checkpoint/`, `ZONE_LEZ=<LEZ v0.4.1's tree> attestor/zone-v040.sh vote <bundle>
e2e/runs/zone-v041-vote-1` on the build machine (the desktop), 1 December 2026, 14:36:22–14:49:54 UTC (812 s, exit 0)
([`run.log`](run.log), [`facts.json`](facts.json)). That window, the seconds and the exit status are the build machine's
step log of the run, which is not part of this record; [`run.log`](run.log)'s own lines span 14:36:23–14:49:50. The
tree was `lez-041` at `0c87938d`. The bundle and binaries are
those of `../zone-v041-standalone-1/` (sha256 `703ebe43…d466d`: LEZ v0.4.1 `34782113`, unmodified; the Logos Blockchain
node 0.4.0 that LEZ v0.4.1's lockfile resolves, with LEZ's V2 deployment settings, as
[`../zone-bridge-v041/README.md`](../zone-bridge-v041/README.md) describes the bundle; dev-mode leader proofs as LEZ's
container runs them). Nothing was sent to any public network.

**Why not upstream's devnet keys:** as on v0.4.0 (see `../zone-v040-vote-1/README.md`): upstream's four-key devnet
stakes its keys at genesis with ownership accounts whose secrets its generator discards, so no one can vote with them.
This run starts from the same devnet configuration without its founding stakes: sequencer 0 creates the channel and
stakes its own key at genesis, and three more keys are staked by this run's wallet with `sequencer_service stake`
(149 each, the minimum, paid by LEZ's published local test accounts), which makes each stake's ownership account in
that wallet.

**What it shows** ([`logs/stake.log`](logs/stake.log), [`logs/vote.log`](logs/vote.log), the channel before and after):

| | |
|---|---|
| The channel created by sequencer 0 alone (one key) | 14:36:38, height 2 |
| The chain's genesis salt, drawn by seq-0's `setup --create-channel` (LEZ #1168: a fresh one per chain, so this chain's zone is its own; a committee approval — a system upgrade, a slash — would sign it beside the channel id) | `fa7e3b9d998831586dc539ec580cc238c15d7950c965bdf09c98a35bf6e232ad` (`facts.json` `genesis_salt`; the same salt in seq-0's startup config, [`logs/seq-0.log`](logs/seq-0.log)) |
| The chain's zone id, the sequencer's `getZoneId` answer (LEZ #1168: every signature of this chain — the stakes, the votes, the unstake — is bound to it) | `f3621923a23ea05ace42e084e6bc3b0b351b0e0081883734fb9b5b6c9f69d68f` (`facts.json` `zone_id`) |
| Three keys staked from the run's wallet; the channel accredits four ([`channel-four-keys.json`](channel-four-keys.json): four keys, configuration threshold 3, posting timeframe 60 slots) | blocks 3, 6 and 32; four keys 10 s after the last stake, heights 34/34/34/34 |
| `vote-params --posting-timeframe 90` by key 1's owner (LEZ PR 1089) | block 36: "1 of the 3 accredited keys these params need have voted for them"; the Bedrock channel still 60 |
| the same by key 2's owner | block 39: "2 of the 3 …"; the Bedrock channel still 60 |
| the same by key 3's owner | block 42: "The channel params are now ChannelParams { minimum_sequencer_stake: 149, posting_timeframe: 90, posting_timeout: 25, max_block_size: 1048576, finality_depth: 35 }, by this vote or others that landed first" |
| The Bedrock channel takes the voted posting timeframe through the committee's channel configuration update | 90 at the first read after the third vote, 0 s after it ([`channel-after-vote.json`](channel-after-vote.json): four keys, threshold 3) |

**The unstake under L1 finality (LEZ PR 1026; `exit_delay` is gone):** one of the three keys (`4ebc1eef…`, sequencer
3's) unstaked, its whole stake to a fresh wallet account funded with 1,000 first
([`logs/unstake.log`](logs/unstake.log), [`facts.json`](facts.json); the funding transaction `cd67a1ed…` in block 45,
the release `67062e53…` in block 48):

| | node height (`/cryptarchia/info`) | seconds after the unstake was sent |
|---|---|---|
| the unstake request lands ("Releasing 149 to …") | 125 | (the command returns once it is included) |
| the channel drops the key (three accredited keys) | 125 | 31 |
| the stake is paid (the destination's balance 1,000 → 1,149) | 196 | 324 |

The release came 71 node blocks after the key's removal was seen — no sooner than the 2 × `finality_depth` − 1 = 69
blocks PR 1026's producer needs below the tip before it includes a full release (`producible_releases`,
release_finality.rs); with this genesis's `finality_depth` 35. Each height was read at a poll (every 10 s), so each is
at or after the event it marks: v0.4.0's `../zone-v040-vote-2/` measured the gap as exactly 69, this run's polls read
it as 71, two blocks later.

Checked by `python3 -I checkpoint/attestor/check_zone_v040.py --tag v0.4.1 e2e/runs/zone-v041-vote-1`
(`facts.json: ok`), and offline by `python3 -I scripts/verify.py lez041-run-vote` (the figures above re-derived from
the records, the README held to them).

**The zone id of this run, not re-derived here:** unlike the standalone run's record (whose `blocks/block-2.json` holds
the genesis block's hash the zone is derived from), this record kept no `getBlock` answer, and the sequencers' logs name
Bedrock message ids, not LEZ block hashes — so the zone id above is the run's own `getZoneId` answer, held to
`facts.json` and the README but not re-derived from the salt. The salt it derives from is itself re-checked: it is the
salt of the genesis seq-0's startup config names ([`logs/seq-0.log`](logs/seq-0.log)).

**What the v0.4.0 runs show that this one does not:** the refused unstake of `../zone-v040-vote-1/` (LEZ's own
transaction builder refusing to pay a destination that did not exist yet — the script funds the destination first,
so this run never meets that refusal; v0.4.0 needed two runs, vote-1 and vote-2, for the two halves this one run
holds whole). This run's [`run.log`](run.log) is whole to its last line ("vote done"); v0.4.0's vote-1 and vote-2
run logs were each cut short by a sync (their READMEs say so).

**Its paths:** the records were scrubbed with `scripts/scrub_records.py` (the run's scratch as `work/`;
[`scrub.txt`](scrub.txt): 18 files, 7 rewritten, none names the machine — the 18 are the record's 17 data files and
`scrub.txt` itself, which zone-v040.sh's redirect creates before the scrub walks the folder; this README was
added later, so the folder holds 19 files).
