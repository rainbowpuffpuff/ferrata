# LEZ version-matrix notes

## What this covers

`version-matrix.py` creates nine independent loopback HTTP JSON-RPC stand-ins on
`127.0.0.1:0`. Every request's method and params are logged. Each non-LEZ binary
build is checked against all of them:

| Stand-in | `getSequencerStatus` answer | Expected reading |
|---|---|---|
| `v040` | HTTP 200, `result.state = online` | v0.4.0 |
| `v040-boot` | HTTP 200, JSON-RPC error -31902 | v0.4.0 |
| `rc3` | HTTP 200, JSON-RPC error -32601 | v0.4.0-rc3 / before v0.4.0 |
| `gateway-rc3` | HTTP 403, error -32601, message `method getSequencerStatus is not served by this gateway` | v0.4.0-rc3 / before v0.4.0 |
| `unknown-null` | HTTP 200, `result: null` | unknown |
| `unknown-error` | HTTP 200, error -32000 | unknown |
| `unknown-html` | HTTP 502, HTML body | unknown |
| `unknown-garbage` | HTTP 200, non-JSON body | unknown |
| `unknown-state` | HTTP 200, `result.state = syncing` | unknown |

Every other method on every LEZ stand-in gets a non-success JSON-RPC error
(-31902 for the bootstrapping stand-in, -32000 for the others), so a client that
gets past the check stops at its first real read. The server still records that
read, which makes an unexpected read/sign/send after a refusal visible.

The matrix includes:

- `ferrata --sequencer URL lez-version`, including the exact refusal strings
  from `cli/src/lezver.rs`, for all three supported build tags;
- one signing-path command per supplied Rust binary directory: `deposit`,
  `attest init --send --yes`, `seqnet-fund`, `seqnet-txs`, `seqnet-chain`, and
  `ferrata-relayer status`. Mismatches and unknown answers must exit 1 with the
  version refusal and make no LEZ request except `getSequencerStatus`. A match
  must get past the version check, even though the following stand-in read
  fails. These commands are **never** run against a real endpoint;
- the wallet's `connect()` and `recheck()`. Two account generations are tested.
  A matching recheck enables signing. A generation move becomes final/read-only
  and disables the pre-signature gate. Unknown answers also deny that gate.
  `connect()`'s initial route into `net.js` and its observed fields are retained;
  for a forced-account-generation cell, the initial response is a documented
  synthetic generation and the recheck is the actual stand-in response. The
  ordinary automatic `connect()` is also run by the helper. These are probes and
  rechecks only: no transaction-building or send call is made;
- `ferrata-msg.mjs --rpc URL --lez-version`, which must print the detected tag
  (or `unknown`), and the explorer `Rpc.lezVersion()`/`decoder()`. Unknown
  explorer answers select rc3 provisionally (`versionKnown = false`), as the
  existing client specifies;
- `lez-read.py --lez-version auto --json head`. A successful real head reports
  its `lez` field. Against a stand-in, its read error is expected (a stand-in
  serves no blocks); the method log must start with the version probe and hold
  only read-only head calls, and the decoder lez-read selects is read directly
  from its `Reader` (`observed.selected`: the network's tag, or `v0.4.0-rc3
  (provisional)` on an unknown answer). Before this (records -1 and -2) the
  selection on a stand-in was not observed: a lez-read that never probed passed
  (review round 1); `test_version_matrix.py` now runs that mutant and requires it
  to fail.

All mismatch/unknown JS cells reject any submitting method in the stand-in log;
the wallet additionally requires that no non-status method occur. Missing
executables and unsuitable interpreters are recorded as `skip`, never `pass`.
Real networks supplied with `--rc3-url` or `--v040-url` get only the read-only
`lez-version`, JavaScript version-selection, and `lez-read` cells. Signing cells
against real networks are skipped.

`matrix.json` contains expected and structured observed verdicts, status,
command, exit code, at most the first 400 characters of output, and received
methods. `matrix.md` is the corresponding table. The exit status is 0 only when
there are no failed cells and the independent result audit is clean. Fixed
public test-only throwaway seed/password/key material is kept under the output
directory; their contents are not printed or reported.

## Exact commands

From the repository root:

```sh
python3 -I cli/v040/test_version_matrix.py
python3 -I cli/v040/version-matrix.py --out .scratch/matrix
node --test deploy/testnet/web/wallet/test/net.test.mjs
python3 -I scripts/test_lez040_decode.py
```

The JavaScript helper can also be run directly against a sequencer; it prints
one JSON line and makes only version/read calls:

```sh
node cli/v040/version-matrix.mjs http://127.0.0.1:PORT/rpc
```

A Rust/real-endpoint run is, for example (replace paths and URLs):

```sh
python3 -I cli/v040/version-matrix.py \
  --out .scratch/matrix-all \
  --bin v0.4.0-rc1=PATH_TO_RC1_BIN_DIRECTORY \
  --bin v0.4.0-rc3=PATH_TO_RC3_BIN_DIRECTORY \
  --bin v0.4.0=PATH_TO_V040_BIN_DIRECTORY \
  --rc3-url http://RC3_SEQUENCER/rpc \
  --v040-url http://V040_SEQUENCER/rpc
```

A Rust directory holds `ferrata` and, when built, `ferrata-relayer`,
`seqnet-fund`, `seqnet-txs`, and `seqnet-chain`. A missing member is skipped
individually. Node 18+ runs the wallet/explorer helper; `ferrata-msg` itself
requires Node 20+ and is separately skipped with that reason on Node 18/19.

## What the runs found

The first run (no Rust binaries, stand-ins only) gave 45 pass, 0 fail, 189 skip. With the v0.4.0 binaries the matrix
itself had two defects, fixed before the record: a refusal was looked for in the first 400 characters of the output (a
seed-permission warning pushed seqnet-chain's past them), and `ferrata lez-version` was required to print its build's
tag on an unknown answer (it stops before that line). Also fixed then: the node helper's `--wallet-only` and `--no-msg`
were never honoured, the scratch seed, password and key were written readable by others, the self-test wrote under
a worker's scratch folder, and records named interpreters by machine path. No client was found to refuse wrongly.

The record: `cli/results/v040-version-matrix-1/` (`cli/v040/version-matrix-live.sh`): 111 pass, 0 fail, 175 skip,
against a real LEZ v0.4.0 sequencer, a real LEZ v0.4.0-rc3 zone and the nine stand-ins.

## What could not be driven without more infrastructure or a client change

`seqnet-chain` asks only `eth_chainId` before `lezver::require`. The matrix has a
**separate** tiny Ethereum stand-in for that one read, so supplied
`seqnet-chain` binaries reach the LEZ check without modifying the client.

`ferrata-relayer` used to perform its complete Ethereum vault/provider bootstrap
before calling `lezver::require`, so on the matrix's closed loopback Ethereum
port it never reached the LEZ probe, and the first record
(`cli/results/v040-version-matrix-1`) has its cells as skips. 59403b3e moved the
check before the Ethereum start-up; `cli/results/v040-version-matrix-2` has the
relayer's nine stand-in cells passing on the probe alone. The matrix no longer
skips a relayer that makes no LEZ request: such a cell fails ("lezver::require
was not reached", review round 1), and `test_version_matrix.py` runs an
old-order stand-in relayer and requires the matrix to fail. A build without the
`lez-wallet` feature cannot exercise this sequencer path.

The read-only clients retain their intentional unknown-answer behavior rather
than being forced to refuse reads: explorer and `lez-read` mark the version as
not known and provisionally try rc3 decoding. Their cells test that documented
behavior, while signing refusal is tested on the wallet and Rust clients.
