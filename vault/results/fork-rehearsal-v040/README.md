# A vault for a LEZ v0.4.0 zone, deployed by the owner's deploy.sh and run on a Sepolia fork with real v0.4.0 proofs (28 November 2026)

`vault/script/fork-rehearsal-31.sh` on a laptop, with the zone piece's LEZ v0.4.0 round trip
([`../../../e2e/runs/zone-bridge-v040/`](../../../e2e/runs/zone-bridge-v040/README.md): four LEZ v0.4.0 sequencers on
Logos Blockchain 0.4.0-rc.2, real attestors, its checkpoint proven with `checkpoint_b_lez040` and its two releases with
`release_31`, all wrapped to Groth16; fixture `vault/test/real/fixtures/zone-bridge-v040.json`):

    cd vault && FERRATA_FORK_PORT=18545 FERRATA_REHEARSAL_RUN=../e2e/runs/zone-bridge-v040 \
      FERRATA_REHEARSAL_FIXTURE=test/real/fixtures/zone-bridge-v040.json script/fork-rehearsal-31.sh results/fork-rehearsal-v040

anvil forked from a public Sepolia endpoint, five blocks behind its head, at block 12,230,189 (2026-11-28 13:00:12 UTC).
No key was used and nothing was sent to Sepolia: every transaction stayed on the fork, from impersonated accounts.
Result: **FORK REHEARSAL 31 OK** ([`transcript.txt`](transcript.txt)).

## What it shows

1. **The deployment step the owner runs** (`script/deploy.sh`, which `script/deploy_sepolia.py` runs after
   `deploy_core.py`'s checks; those checks did not run here: the run's parameters carry no `lezConfig`), with the v0.4.0
   programs: the run's parameters with `checkpointImageIdB` = `checkpoint_b_lez040`, `checkpointImageIdA` =
   `checkpoint_lez040` (the rule (A) program of the same layout, taken from `script/deploy_core.py`'s `LAYOUTS_31`) and
   `releaseImageId` = `release_31` ([`params.json`](params.json)); rule (B), gas rule `eip8037`, capped defaults, our
   own `RiscZeroGroth16Verifier` 3.1.0 behind RISC Zero's emergency stop with its owner renounced before the token
   registrations, a freeze authority and a watcher that are not the deployer (fork-only addresses), and
   `FERRATA_EXPECT_VAULT`: the vault landed on `0x78C360569Aa61A70d8f45D2d940211C863B8d672`, the address the v0.4.0
   zone's bridge configuration names (the run's deployer has nonce 0 on Sepolia). Eight transactions in 18 s
   ([`deploy.txt`](deploy.txt), [`deployment.json`](deployment.json); the network journal in [`deploy/net/`](deploy/net/)).
2. **The return leg on it with the v0.4.0 zone's real proofs** (`script/Rehearsal31.s.sol`): the journal names this
   chain, this vault, its configuration and its genesis; the run's two deposits; its rule (B) checkpoint submitted with
   its real `checkpoint_b_lez040` seal (375,245 gas) and final after Δ = 1 h (218,373); the releases frozen by the
   freeze authority and a release refused; unfrozen, both releases paid with their real `release_31` seals (427,110 and
   390,374 gas; 0.000999 ETH each to the recipient the burns name); a replay refused. (The run was proven under RISC
   Zero 3.1 only, so the step showing a 3.0.5 seal refused is skipped, and says so.)
3. **Decision D1 (a) against a forgery** (the verifier's code replaced on the fork by `STOP`, which accepts every seal):
   a watcher's pause refuses a forged checkpoint, a freeze refuses a forged release; lifted, the forgery is paid, which
   is what those controls are for.

What it does not show: the LEZ side runs here only as the recorded run (its deposits imported, claims and burns were
made on the zone, not again); the fork's Ethereum is Sepolia's state at the block above, not a later one; the test
network's v0.4.0 vault is the owner's to deploy (`deploy/testnet/V040-REDEPLOY.md`), with the zone's own configuration.
Only the files the release candidates' rehearsal keeps are committed (`../fork-rehearsal-31/`): the per-step forge
logs and the local proxy's log name the machine's paths.
