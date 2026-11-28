# The clients' LEZ-version check on both generations' sequencers and on unknown answers (28 Nov 2026)

**Run:** `cli/v040/version-matrix-live.sh cli/results/v040-version-matrix-1 V040_BUNDLE RC3_BUNDLE --bin v0.4.0=DIR` on a
laptop, 28 November 2026, 11:09–11:11 UTC ([`logs/matrix-live.log`](logs/matrix-live.log)), from branch
`lez-040r-clients` (the commit that adds this record). **111 pass, 0 fail, 175 skip** ([`matrix.md`](matrix.md),
[`matrix.json`](matrix.json); a skip is never counted as a pass). Everything on 127.0.0.1.

**The networks** (`cli/v040/version-matrix.py`):
- **a real LEZ v0.4.0 sequencer**: LEZ v0.4.0's own `sequencer_service` with its `standalone` feature (`a255b42c`,
  sha256 `8dce25a8…`, the zone piece's v0.4.0 bundle; `cli/v040/seq040.sh`);
- **a real LEZ v0.4.0-rc3 zone**: rc3's `sequencer_service` (`bafd07be`, sha256 `be2ac354…`) on its Logos Blockchain node
  (sha256 `2f301729…`, dev-mode leader proofs), both from an rc3 bundle (`lez/crown/build.sh`'s), started by
  `lez/live/run.sh run` (`LEZ_TAG=v0.4.0-rc3`, 11 blocks published to the node; [`rc3-zone/`](rc3-zone/)) with the
  matrix as its hook; its answer to `getSequencerStatus`: `{"error":{"code":-32601,"message":"Method not found"}}`
  ([`logs/rc3-status.json`](logs/rc3-status.json));
- **nine stand-ins**: v0.4.0 online and bootstrapping (-31902), rc3 (-32601), the test network's gateway (HTTP 403,
  -32601), and five unknown answers (a null result, error -32000, an HTML 502, a body not JSON, an unknown state).

**The clients and what each did** (real networks get version and read probes only; signing commands ran against the
stand-ins, whose logs show every method received):

| Client | Real v0.4.0 | Real rc3 | Stand-ins (9) |
|---|---|---|---|
| `ferrata lez-version` (the v0.4.0 build, sha256 `874c57df…`) | match, exit 0 | the exact refusal, exit 1 | 9 of 9: match on v0.4.0's two, the exact refusal on rc3's two, "its LEZ version is unknown" / "no JSON-RPC reply" on the five unknown |
| `ferrata deposit --send`, `ferrata attest ... init --send`, `seqnet-fund`, `seqnet-txs`, `seqnet-chain` (the v0.4.0 build) | not run (no signing against a real network) | not run | 9 of 9 each: past the check on v0.4.0's two; on the others refused with the exact text or as unknown, and no method but `getSequencerStatus` received (nothing read further, signed or sent) |
| `ferrata-relayer` (the v0.4.0 build) | not run | not run | skipped: in the build recorded here its Ethereum start-up comes before its version check, which a closed Ethereum port never reaches (it still reads the version before its LEZ wallet opens or anything is signed; its match on a real v0.4.0 zone is in `e2e/runs/v040-roundtrip-1/run/clients/`) |
| the web wallet (`wallet/net.js`), accounts of each generation | v0.4.0 accounts: signing allowed; rc3 accounts: the move is final and nothing is signed | rc3 accounts: signing allowed; v0.4.0 accounts: final, nothing signed | 18 of 18: the same on known answers; every unknown answer closes the pre-signature gate; only `getSequencerStatus` received |
| the messages CLI (`ferrata-msg.mjs --lez-version`) | prints v0.4.0 | prints v0.4.0-rc3 | 9 of 9 |
| the explorer (`assets/rpc.js`) | v0.4.0's decoder | rc3's decoder | 9 of 9 (unknown: rc3's decoder, provisionally, as documented) |
| `lez-read --lez-version auto head` | decoded head as v0.4.0 | decoded head as v0.4.0-rc3 | 9 of 9 (reads only) |

**Skipped:** the release candidates' Rust builds (rc1, rc3): no binaries of them were supplied (their version tests,
`cli/tests/lez_version.rs`, run in GitHub's cli job on rc1, and ran on the build box in round 1 on rc1 and v0.4.0); the
relayer (above).
