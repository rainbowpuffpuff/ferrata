# The root importer as a daemon: CPU, memory and bytes each way for 135 min (RFP-022 P.6)

`ferrata-relayer --import-roots --import-every 900` with its LEZ side (`--sequencer`, `--lez-account`: the importer pays
its LEZ fees from its own public account), run as the daemon it is (`run --poll-secs 12`). It ran on LEZ v0.4.1's
standalone sequencer (a block every 3 s) and a local Ethereum (anvil, Sepolia's chain id, a block every 12 s), both on
this machine; nothing was sent to a public chain. A deposit and the stand-in committee's record of its block came about
every 1,000 s; the daemon imports the vault's new root in its next import period. Run by
`cli/v040/roundtrip.sh importer-daemon-v041-1` with the hook
[`bench/perf/importer-daemon-hook.sh`](../../../bench/perf/importer-daemon-hook.sh), 2026-12-22 from 15:22:05Z to
17:40:44Z; the daemon from 15:25:38Z to 17:40:41Z.

## Figures

Rebuilt from the raw records below by `python3 -I bench/perf/daemon_resources.py importer e2e/runs/importer-daemon-v041-1`
and checked by `python3 -I scripts/verify.py p6-daemons-resources`.

| what | figure |
|---|---|
| the daemon's life | 8,103.0 s (135 min); stopped by SIGTERM after 615 rounds, exit 0 |
| CPU | 12.87 CPU s by GNU time (9.58 user, 3.29 system): 0.0016 of a core |
| memory | peak 83.1 MiB (85,060 KiB, GNU time; already the high-water mark at the first 5-s sample); RSS 36.9 MiB median and at most 40.8 MiB (41,776 KiB) in the 5-s samples |
| imports | 8 roots imported (leaf counts 1 to 8): deposit 1's at the start, then one in each import period after a deposit's record. Deposit 9's record came 90 s before the stop and was not imported. |
| LEZ, the daemon's RPC | 2,019 requests (0.25 a second), 426,212 B up and 1,977,914,776 B down in 7,990.7 s: 4.4 MiB up and 20,395.6 MiB down a day at this zone's size; 1,202 `getBlockRange` calls carried nearly all of it; 629 `getLastBlockId` (each read of the history starts with one); 8 `sendTransaction` |
| a round's LEZ download | 1.72 MB plus 1,006 B a block (least squares over 122 minutes with no import within 15 s); 1.84 MB a round at head 100 (the first such minute), 4.48 MB at head 2,743 (the last) |
| Ethereum (anvil), the daemon's RPC | Ethereum 1.75 requests a second: 13,984 requests, 3,262,492 B up and 6,230,122 B down in 7,990.4 s: 33.6 MiB up and 64.2 MiB down a day |
| the zone | head 70 at the daemon's start, 2,771 at its stop |

## A finding: every round reads the zone from block 1

Step 4 of each round (burns past the newest accepted count, operator guide §6.1) reads the zone's whole history
(`cli/src/relayerd.rs` `round` → `lez::history_of` → `Sequencer::included`, `cli/src/lez.rs`: `let mut start = 1`), in
`getBlockRange` calls of at most 1,024 blocks. An import period reads it once more. So the daemon's LEZ download per
round grows with the zone. The 1,202 `getBlockRange` calls agree: 615 full reads over a head growing from 70 to 2,771
take 1,178 calls, and the 8 imports' reads 15 more.

Here most of a round is the zone's first 23 blocks: the two programs' deployments through LEZ's loader and the stand-in
instance, 1,744,036 B as one `getBlockRange` answer (`zone/block-sizes.txt`, read from the sequencer directly at
16:21:46Z, outside the daemon's relays). Each later block, nearly all empty, adds about 1 KB. A longer-lived zone pays in
proportion. *Derived*: at 28,800 blocks (a day of 3-s blocks) a round would read about 30.7 MB.

## How it was measured

- CPU and peak memory: GNU time (`/usr/bin/time -v`, `run/importer/time-daemon.txt`) over the daemon's whole life; its
  resident memory every 5 s (`bench/perf/proc_sample.py`, `run/importer/samples.tsv`: unix time, CPU seconds, RSS,
  high-water mark, bytes read and written).
- Bytes each way: the daemon's LEZ RPC and Ethereum RPC each through a counting relay (`bench/perf/http_relay.py`):
  HTTP messages as the relay counted them (`up` from the daemon, `down` to it; request or status line, headers and
  body; uncompressed); totals by method (`rpc-*.json`) and running totals every 60 s (`rpc-*.series.jsonl`).
- A round's bytes: in each relay minute with no import nearby, rounds = requests / (1 + ceil(head / 1,024)) and a
  round's bytes = the minute's download / rounds, the head taken from the sequencer's log at the minute's middle.
- The zone's height over time: the sequencer's `Block created block_id=N` lines (`zone/logs/sequencer.log`).
- The phases (`run/importer/phases.tsv`), the daemon's own lines (`run/importer/daemon.jsonl`: each import unconfirmed,
  then imported), the operator's records (`captures.jsonl`, `operator.jsonl`), the machine (`machine.txt`).
- Paths under the owner's home are shortened (`<repo>`, `<work>`, `<scratch>`).

## Not measured here

- The importer on the public testnet (it sends transactions) or on a zone with busy blocks.
- The relayer's other duties (releases, fees): no burn was made, so they ran idle.
