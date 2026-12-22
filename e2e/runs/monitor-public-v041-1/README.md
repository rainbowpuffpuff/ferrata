# `monitor` on LEZ's public testnet and Sepolia: CPU, memory and bytes each way for 130 min (RFP-022 P.6)

The bridge's watcher, `monitor run --dry-run` (no key: it decides and alerts, sends nothing), watched the public run's
vault on Sepolia (`0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`, from its deploy block 12,365,517). Its node view of
LEZ's public testnet (LEZ v0.4.1, the bridge's channel `04…04`) came through the watcher's adapter,
[`deploy/testnet/host/bin/ferrata-bridge-nodeview`](../../../deploy/testnet/host/bin/ferrata-bridge-nodeview) (`--node
cmd:`: one adapter process a poll). Read only, on this machine, 22 December 2026. Every endpoint sat behind its own
counting relay ([`bench/perf/http_relay.py`](../../../bench/perf/http_relay.py)): LEZ's RPC
(`https://testnet.lez.logos.co`), Sepolia's (`https://rpc.sepolia.ethpandaops.io`) and the local Logos Blockchain node
that serves the channel's key set. The adapter paced itself at one LEZ request every 0.5 s (`FERRATA_NODEVIEW_PACE=0.5`:
at most 2 a second, the shared RPC's limit).

- `cold/`: run 1, the adapter's first start with no cache. It read every final block from T0 (LEZ block 21,865, the
  vault's genesis; `e2e/runs/testnet041-bridge-1/params/identity.json`) to the final tier. Its monitor phase was stopped
  after 2.7 min: that run's Sepolia endpoint (publicnode) refused `eth_getLogs` from the vault's deploy block ("pruned
  history unavailable"), so no poll reached the adapter (`cold/alerts.jsonl`). The warm-up's records stand.
- `run/`: run 2, the adapter started from run 1's cache (it read only what was new), then the monitor for 130 min,
  15:53:29Z to 18:03:34Z.

## Figures

Rebuilt from the raw records below by `python3 -I bench/perf/daemon_resources.py monitor e2e/runs/monitor-public-v041-1`
and checked by `python3 -I scripts/verify.py p6-daemons-resources`.

| what | figure |
|---|---|
| the monitor phase | 7,805.7 s (130 min); stopped by SIGTERM, exit 0 |
| CPU, the monitor with its adapter calls | 50.20 CPU s by GNU time (32.08 user, 18.12 system): 0.0064 of a core. GNU time counts the adapter calls, which the monitor runs as its children and waits for, and their timing wrappers. |
| CPU, the monitor alone | 12.31 CPU s (its 5-s samples, `run/samples.tsv`): 0.0016 of a core |
| memory | the monitor: peak RSS 18.6 MiB (VmHWM 19,000 KiB in its samples). GNU time's 26,408 KiB is an adapter call's. |
| the adapter | 497 adapter calls (229.2 an hour), 1 failed (see Alerts); 31.92 CPU s in all, 0.06 CPU s and 1.89 s wall median a call, 12.14 s at most; 25.8 MiB a call at most (peak RSS) |
| LEZ, steady state (7,690.6 s) | LEZ 0.29 requests a second: 2,235 requests, 536,889 B up and 5,112,829 B down, no transport error: 5.8 MiB up and 54.8 MiB down a day. Over the whole run: 1,825 `getBlock`, 498 `getLastBlockId`. |
| Sepolia, steady state | 2,473 requests (0.32 a second), 799,326 B up and 11,512,641 B down: Sepolia 8.6 MiB up and 123.3 MiB down a day |
| the local node, steady state | 489 requests (0.06 a second), 93,399 B up and 463,083 B down: 1.0 MiB up and 5.0 MiB down a day |
| the warm-up from run 1's cache (`run/`) | 24.9 s, 0.14 CPU s, peak RSS 25,188 KiB |
| the adapter's cold start (`cold/`) | 4,338 final blocks (21,865 to 26,202), 6 keys in the channel's key set: 2,184.7 s wall, 3.81 CPU s, peak RSS 25,264 KiB; LEZ 4,361 requests (2.0 a second, the pace), 1,046,641 B up and 26.2 MB down (26,200,240 B) |

The steady state is the relays' minutes from a full minute after the monitor started to its stop.

## Alerts

`run/alerts.jsonl`, 17 lines, recorded as the monitor gave them:

- `started` and `stopped` (info); `not-a-watcher` (warn): it holds no key, so it decides and alerts only.
- 12 `poll-failed` (warn): Sepolia's endpoint answered HTTP 429 ("rate-limit exceeded") to one of the poll's reads.
  The next poll went on.
- 1 `node-unreadable` (warn), at 17:25:23Z: the one failed adapter call (exit 1 after 12.14 s). Its read of the local
  node's channel did not finish within the adapter's 10-s timeout; the relay's write to it then failed with a broken
  pipe (`run/relay-node.log`). The monitor went on with the next poll.
- 1 `finalized-wrong` (critical), at the first poll (15:53:35Z): the vault's checkpoint 0 (tip 22,448, finalized
  2026-12-20 03:46:24Z) judged against the key set live now: the checkpoint's has N 4 and T 3, the live one N 6 and
  T 4 (`keySetNotLive`, node `ferrata-test-network`). The action it names is "revokeFrom(0) by the freeze authority
  before 1797824784" (2026-12-21 03:46:24Z), a time already past.
  **It is a false alarm.** The vault keeps the four keys the channel was founded with, by decision
  ([ADR 0068](../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)), and its
  `genesisState` binds them. The channel had five keys when this checkpoint was made and has had six since 22 December,
  15:47Z; every founding key is still among them. The monitor compared the checkpoint with the live set only, so it
  would have called every honest checkpoint of this vault wrong. `monitor --founding-committee` was added for this
  after the run ([`monitor/README.md`](../../../monitor/README.md)). Nothing was sent (dry run).

## How it was measured

- CPU and peak memory: GNU time (`/usr/bin/time -v`) for the monitor over its whole phase (`run/time-monitor.txt`) and
  for each warm-up (`*/time-warmup.txt`); one line per adapter call (`run/time-adapter.txt`: `call WALL USER SYS
  MAXRSS_KIB EXIT`, GNU time's `-f`); the monitor's own CPU and memory every 5 s (`run/samples.tsv`,
  [`bench/perf/proc_sample.py`](../../../bench/perf/proc_sample.py)).
- Bytes each way: HTTP messages as the relays counted them (`up` from the monitor and its adapter, `down` to them;
  request or status line, headers and body; uncompressed; TLS's own bytes not counted): totals by method (`*/rpc-*.json`)
  and running totals every 60 s (`*/rpc-*.series.jsonl`). A relay's `errors` are transport failures only: an HTTP 429
  is an answer.
- The phases (`*/phases.tsv`), the logs (`*/log.txt`), the binaries' hashes and the machine (`*/machine.txt`), the
  warm-up's view (`cold/warmup-view.json`), the alerts (`*/alerts.jsonl`) and the monitor's state (`run/monitor-state.json`).
  Paths under the owner's home are shortened (`<repo>`, `<work>`, `<cold>`, `<run>`).

## Not measured here

- The monitor with a key (it would send `freeze` transactions): this run decides and alerts only.
- The adapter's cold start under a faster pace than 2 requests a second (the public RPC's limit).
