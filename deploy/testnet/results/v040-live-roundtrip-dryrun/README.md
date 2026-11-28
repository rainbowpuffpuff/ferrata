# The live round trip's dry run on Sepolia (28 Nov 2026; nothing sent to Sepolia)

The rehearsal of [`../../V040-LIVE-ROUNDTRIP.md`](../../V040-LIVE-ROUNDTRIP.md) (§4), on a laptop. No key was used and
no transaction reached Sepolia: the Sepolia side ran on a local anvil fork (anvil reads Sepolia's state from a public
endpoint and keeps every transaction to itself, from impersonated accounts); the capture only read Sepolia's public
endpoints, with the generic User-Agent `curl/8`.

## 1. The Sepolia side on a fork

    cd vault && FERRATA_FORK_PORT=18546 FERRATA_REHEARSAL_RUN=../e2e/runs/zone-bridge-v040 \
      FERRATA_REHEARSAL_FIXTURE=test/real/fixtures/zone-bridge-v040.json script/fork-rehearsal-31.sh <log directory>

anvil 1.5.1 forked from `https://ethereum-sepolia-rpc.publicnode.com` five blocks behind its head, at block 12,231,782
(18:43:00Z); the vault's libraries as `vault/lib.lock` pins them (`scripts/vault_libs.py check`). Result: **FORK
REHEARSAL 31 OK** ([`transcript.txt`](transcript.txt): every step with its gas). anvil 1.5.1 executes rules earlier
than Amsterdam's, which Sepolia runs now (the captured block below has Amsterdam's header fields), so its gas is lower
than Sepolia's: the runbook budgets with the gas the devnet's reth used under Amsterdam's rules. The vault deployed by
`script/deploy.sh` as the owner runs it, eight transactions ([`deploy.txt`](deploy.txt),
[`deployment.json`](deployment.json), [`params.json`](params.json)); the v0.4.0 zone run's two deposits (229,766 and
175,576 gas); its rule (B) checkpoint submitted with its real `checkpoint_b_lez040` seal (375,245) and final after
Δ = 1 h (218,373); both releases paid with their real `release_31` seals (427,110 and 387,862; 0.000999 ETH each); a
replay refused; a watcher's pause and a freeze against a forged seal. The same run as
[`vault/results/fork-rehearsal-v040/`](../../../../vault/results/fork-rehearsal-v040/README.md) (13:00Z), on Sepolia's
state five hours later.

## 2. The capture against Sepolia (reads only)

    lez/scripts/fetch-attest-fixture.py --network sepolia --same-address none \
      --storage '0xfE3199fa2634413CbAC317371076Cae3EB2d9E54:0=depositRoot(),1=nextLeafIndex()' \
      --deposits 0xfE3199fa2634413CbAC317371076Cae3EB2d9E54:12111048 --updates-from 1424 <dir>
    python3 -I deploy/testnet/results/v040-live-roundtrip-dryrun/check-capture.py      # about 50 s

[`capture.tar`](capture.tar) holds what it fetched (18:47Z; its `SOURCE.md` lists every request, `SHA256SUMS` every
file): Sepolia's newest finality update (Gloas layout, attested at slot 11,679,808, signed at 11,679,809 by 474 of 512),
which finalizes slot 11,679,744 and execution block 12,231,715; that block's header; `eth_getProof` there of an existing
Sepolia vault's slots 0 and 1 (Ferrata's vault v5 of `e2e/runs/crown-live-1`, whose `depositRoot()` and
`nextLeafIndex()` the proofs' values were checked against with `eth_call` when fetched) and its deposits; and period
1424's update, which names period 1425's committee. [`check-capture.txt`](check-capture.txt) shows these checks:
- the committee's branch and the period update's finality branch under its attested state root;
- the finality update's finality branch, the block bound by keccak and its branch;
- the finalized root and the block hash as a second provider serves them;
- at least two thirds of the committee signing, and its aggregate signature verified by FastAggregateVerify in the
  standard library (`scripts/verifylib/bls12381.py`).

Result: **CAPTURE OK**. Not shown: that this committee is Sepolia's from a trusted checkpoint on. The period update's
own signature is not checked here; the instance on LEZ chains it from its Init. Nor are the vault's proofs and
deposits re-verified here.

The capture is packed in one tar so that the `.ssz` files stay out of the light-client corpora this tree's tests walk.

## 3. Prices

[`fee-history.json`](fee-history.json): `eth_feeHistory` over Sepolia's blocks 12,231,798 to 12,231,817 (read at
18:50Z, [`fee-history.time`](fee-history.time)): base fee 16 wei, 50th and 90th percentile priority fees at most 1 gwei.
The runbook's cost table (§3) prices each transaction at 1 and 10 gwei.

Not kept: anvil's and forge's own logs (they name the machine's paths).
