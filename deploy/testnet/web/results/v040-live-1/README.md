# The web wallet and the explorer in a browser against LEZ v0.4.0's own sequencer (28 Nov 2026)

**Run:** `cli/v040/live-web.sh BUNDLE deploy/testnet/web/results/v040-live-1` on a laptop, 28 November 2026,
10:36:48–10:38:24 UTC ([`logs/live-web.log`](logs/live-web.log), [`summary.json`](summary.json)), from branch
`lez-040r-clients` (the commit that adds this record). Everything on 127.0.0.1; nothing was sent to any public network.

**The sequencer:** LEZ v0.4.0's own `sequencer_service` built with its `standalone` feature (its mock Bedrock actor; no
Logos Blockchain node), from LEZ's tree at v0.4.0 (`a255b42c`, unmodified), sha256 `8dce25a8ad4d1ba9…`: the same binary
as `e2e/runs/zone-v040-standalone-1` and `cli/results/v040-standalone-1`, taken from the zone piece's v0.4.0 bundle
(`checkpoint/attestor/zone-bundle.sh v0.4.0`, its SHA256SUMS checked) and started by `cli/v040/seq040.sh` on LEZ's
`local.json` (blocks every 15 s; gossip and metrics on loopback; [`logs/seq-config.json`](logs/seq-config.json)), with
r0vm 3.1.0 from the same bundle. It verified everything it applied (RISC Zero dev mode off); nothing here needed a proof.
A fresh home: blocks 1 (genesis) to 7.

| Step | What ran | Result |
|---|---|---|
| 1 | `deploy/testnet/web/wallet/test/live040.mjs`: the web wallet's v0.4.0 codec (`wallet/lez040.js`) sends 1,000 then 2,345 from LEZ's published local test account to account /0 of the all-`abandon` phrase (the second at nonce 1, on the key the first rotated to), and the page's network layer (`wallet/net.js`) 777 to account /1, named by its receive code's admission key | all three applied (receipts `success: true`; fees 4,968, 4,432 and the third's), blocks 3, 4, 5; each block's hash recomputed by the wallet's and the explorer's decoders ([`run/wallet.json`](run/wallet.json), [`run/facts.json`](run/facts.json), [`run/blocks/`](run/blocks/), [`logs/live040.out`](logs/live040.out)) |
| 2 | `scripts/lez-read.py --lez URL --json` (`--lez-version auto`): head, blocks 3, 4, 5 | decoded as v0.4.0 with their receipts ([`run/lez-read-*.json`](run/)) |
| 3 | `deploy/testnet/web/explorer/test/browser040.py --sequencer URL --run run/`: the explorer in headless Chromium, its RPC passed to the live sequencer (`replay040.py --upstream`, reads only) | **15 of 15** ([`explorer/record.json`](explorer/record.json), its RPC log [`explorer/replay040.log`](explorer/replay040.log)): home activity holds the three transfers and their amounts, LEZ's genesis allocations shown as LEZ bridge credits (none as a Ferrata bridge call); block 3's transactions in order, its hash recomputed in the browser, the transfer applied with the receipt's fee and refund, the trailing fee and clock transactions as system ones; the transfer's own page (signer, recipient, amount, receipt); the features page names LEZ v0.4.0 |
| 4 | `deploy/testnet/web/wallet/test/v040_page.py --sequencer URL`: the wallet page in headless Chromium (a phone viewport) against the live sequencer through a recording proxy | **17 of 17** ([`page/record.json`](page/record.json), the wire [`page/wires.jsonl`](page/wires.jsonl)): account /0 of BIP-39's `legal winner` phrase first paid 10 LGO by LEZ's published test account; the page imports the phrase, reads LEZ v0.4.0 in its settings, shows the 66-hex admission key and the receive code Node derives, sends 2.5 LGO to the never-used account /1 (admitted by its initial key) at nonce 0 with the initial key in its witness; Node decodes the recorded wire and verifies its signature, actors and amount; the page reports it applied; the sequencer itself gives its receipt (`success: true`, fee 4,968, storage gas 621), the block holding it (block 7, hash recomputed, the transfer applied) and the recipient's balance (2,500,000,000 = 2.5 LGO); lock and unlock keep the receive code; no script error and no request off the page's origin |

The paths of the machine that ran it are scrubbed (`scripts/scrub_records.py`; the sequencer's work directory is written
`<seq>/`). Chromium's shader cache and the explorer's screenshots are not kept. Edited after the run (review, round 1):
`page/record.json`'s `browser_tmp.path`, the `/proc/PID/fd/N` path Chromium's sockets went through, without its process
id (`/proc/<pid>/fd/<n>`), which the scrub did not then refuse; v040_page.py no longer records it and the scrub refuses
such paths.

**Re-checked offline:** `node --test deploy/testnet/web/explorer/test/decode040.test.mjs` reads this run's genesis block
(`run/blocks/block-1.json`) and holds the explorer's activity sentence for LEZ's own bridge program to it (its genesis
allocations of 10,000 and 20,000 LGO are LEZ bridge credits; before the fix in the commit that adds this record they read
"someone called the Ferrata bridge: deposit", which the test now refuses).

**Not in this run:** a claim, burn or release (no Ferrata program is deployed on this sequencer: they need the bridge
program and an Ethereum side, the CLI's round trip); the wallet's claim, bridge and messages tabs; a private transaction
(the page's private paths need a prover); a Logos Blockchain node.

**Earlier attempt (not a record):** the first run of the explorer step stopped at its home page, which then waited for
exactly three activity items; on a live chain the genesis block is readable too, so its allocations are activity as
well. That run also showed them as "called the Ferrata bridge" (the activity fix above); the test now requires at least
the run's three and the genesis credits as LEZ's.
