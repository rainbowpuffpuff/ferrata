# The LEZ v0.4.0 vault after internal review F-1, deployed by the deploy tool and run on a Sepolia fork with real post-F-1 proofs (30 November 2026)

`vault/script/fork-rehearsal-v040-f1.sh` on a laptop with Foundry 1.3.6 (the release `script/deploy_sepolia.py`'s
image installs, checked by its sha256), over the v0.4.0 zone's round trip
([`../../../e2e/runs/zone-bridge-v040/`](../../../e2e/runs/zone-bridge-v040/README.md): four LEZ v0.4.0 sequencers
on Logos Blockchain 0.4.0-rc.2, real attestors, three of four attestations, n = 4, t = 3) with its checkpoint proven
again by the post-F-1 `checkpoint_b_lez040` and a checkpoint-fee recipient
([`../../../e2e/runs/zone-bridge-v040-f1/`](../../../e2e/runs/zone-bridge-v040-f1/README.md); fixture
`vault/test/real/fixtures/zone-bridge-v040-f1.json`):

    cd vault && FERRATA_FORK_PORT=18546 script/fork-rehearsal-v040-f1.sh <log directory>

anvil forked from a public Sepolia endpoint (publicnode) at block 12,243,919 (2026-11-30 13:57:48 UTC), five blocks
behind its head as `deploy_core.py` chooses; the whole run took 31 s ([`run.json`](run.json): the tools, the block, the
duration, the deployed vault's code hash, and the sha256 of the recipe's files, the records it read, `foundry.toml`,
`lib.lock`, `scripts/vault_libs.py` and every source under `vault/src`, each equal to that file in the commit that adds
this record; the libraries were checked against `lib.lock` by `scripts/vault_libs.py` before the build, their trees not
hashed in `run.json`). No key was used and nothing was sent to Sepolia:
every transaction stayed on the fork, from impersonated accounts; the deploy tool's network journal
([`deploy/net/journal.jsonl`](deploy/net/journal.jsonl)) names the fork, `http://127.0.0.1:18546`, as the only
endpoint that took each of its eight transactions. Result: **FORK REHEARSAL 31 OK** ([`transcript.txt`](transcript.txt),
each sent step with its transaction hashes).

## What it shows

1. **The parameters as the owner fills them.** `script/params/sepolia-v040.template.json` (the post-F-1
   `checkpoint_b_lez040` `0x839ee9f3…c61b`, `checkpoint_lez040` `0x250c31ce…f34f`, `release_31` `0xf279af41…a6fd`)
   filled from the recorded zone: its bridge configuration (`lezConfig`, from `lez/session-a/session-a.json` and the
   vault its `identity.json` names), whose hash is the run's configId `0xbaa5af86…7b54`, its genesis state, nMin 4,
   tMin 3 ([`params.json`](params.json)). The fixture's 18-word journal names this chain, this vault and this
   configuration, and as word 17 the prover `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC`.
2. **The deployment by the deploy tool** ([`deploy.txt`](deploy.txt), [`deployment.json`](deployment.json)):
   `script/fork_deploy.py` runs `script/deploy_core.py` as `deploy_sepolia.py --dry` does, unchanged: `Run.check()`
   against the public endpoint itself (chain 11155111; the deployer's latest and pending nonces; the programs, which
   it refuses before F-1; `lezConfig`'s hash and that it names Sepolia, this vault and a v0.4.0 bridge build; the roles;
   the vault's predicted address; no code there), then `Run.attempt(dry=True)`: its anvil fork of the endpoint, the
   deployer impersonated, `script/deploy.sh` with `FERRATA_VAULT_CONTRACT=FerrataVaultV040` (eight transactions:
   verifier 3.1.0, emergency stop, library, vault, test token, the stop's owner renounced, two registrations; 14,186,254
   gas), then its read-back from the chain: `vault contract FerrataVaultV040`, the post-F-1 program, the configuration,
   rule (B), nMin/tMin, the roles, Δ = 3,600 s, the caps: **9 of 9 checks hold**. The vault is at
   `0x78C360569Aa61A70d8f45D2d940211C863B8d672`, the address the zone's configuration and proofs bind. Two things
   differ from `--dry`, both made by `fork_deploy.py` and printed in `deploy.txt`: the fork deploy_core.py starts is kept
   running after the attempt (deploy_core.py stops it), so that the round trip runs on the vault it deployed; and the
   deployer's balance is set on the fork before `deploy.sh` runs (its line in `deploy.txt` still reads "with its real
   balance", which is deploy_core.py's own text): the deployer is the zone run's keyless one, which holds no Sepolia
   ETH. `scripts/test_fork_deploy.py` holds both departures and that nothing else changes.
3. **The round trip on it with real seals** (`script/RehearsalV040F1.s.sol`):

| Step | Sender | Result | Gas |
|---|---|---|---:|
| the journal names this chain, this vault, its configuration, its genesis, and word 17 the prover; the vault pins the proof's program | anyone | checked | (a call) |
| the run's two deposits, 0.001 ETH each plus the relay fee | depositor | 2 leaves | 226,401; 172,211 |
| the inherited two-argument `submitCandidate(c, seal)`; the same seal naming the sender as prover | relayer | refused: `ProverRequired`; `VerificationFailed` | (calls) |
| **`submitCandidate(c, prover, seal)`** with the post-F-1 seal | relayer (not the prover) | candidate, naming the prover | 384,206 |
| internal review F-1's sequence: the watcher cancels the candidate | watcher | cancelled | 41,451 |
| the watcher sends the same seal again: naming itself; naming the proof's prover | watcher | refused: `VerificationFailed`; accepted, the candidate names the prover | 381,406 |
| after Δ = 3,600 s: `finalizeAttested` | relayer | final, burn root accepted | 225,485 |
| D1 (a): the freeze authority freezes releases; a release | freeze authority; relayer | refused: `ReleasesAreFrozen` | 47,347 |
| releases unfrozen | freeze authority | | 25,374 |
| both releases with their `release_31` seals (after the 120 s release delay) | relayer | paid 0.000999 ETH each (the fixture's amounts); each 0.000001 ETH checkpoint fee owed to the prover | 427,085; 387,837 |
| the first release again | relayer | refused: `NullifierAlreadyUsed` | (a call) |
| owed after both releases | | the prover 2,000,000,000,000 wei; the relayer that submitted and finalised 0; the watcher that cancelled and resubmitted 0 | |
| **`claimOwed(ETH)`** | prover | paid 2,000,000,000,000 wei: `OwedClaimed(prover, ETH, 2e12)`, the vault's balance down by it, the prover's up by it less the gas | 35,664 |
| **the advisory's forgery stood in for**: one more deposit, then the verifier's code replaced on the fork by one `STOP` opcode, which accepts every seal | depositor | | 160,135 |
| D1 (a): a watcher pauses checkpoints; a forged checkpoint (a state and burn root nobody attested), with the prover | watcher; relayer | refused: `CheckpointsAreFrozen` | 47,260; (a call) |
| D1 (a): the freeze authority freezes releases; a forged release (a burn nobody made) | freeze authority; relayer | refused: `ReleasesAreFrozen` | 47,347; (a call) |
| the freeze lifted: the same forged release | freeze authority; relayer | **paid** 0.000999 ETH: what the controls are for | 25,374; 203,053 |

**The fee recipient must be an account only the operator holds.** The fixture's prover is the third account of
Foundry's public test mnemonic. On Sepolia that account holds code: an EIP-7702 delegation (`0xef0100` followed by
`0xff0bdcd00357eacf612ddc449aa590b90215a013`). In a first run, by an earlier version of this recipe that left the code
in place ([`first-run-transcript.txt`](first-run-transcript.txt), which ends at the STOP it caused), the claim went
through (the prover's `owed` back to 0, so the vault's payment to the account succeeded) and yet the account's balance
fell by exactly the claim's gas (from 1000 ETH to 434,115 wei less; 48,235 gas against 35,664 without the code): the
2,000,000,000,000 wei went on, run by the delegated code. The recipe now says so in the transcript and removes that code on the fork
(`anvil_setCode`) before the claim, which then stays in the account, as it would with a fee recipient whose key only
the operator holds. For the test network's `FERRATA_CHECKPOINT_PROVER` (V040-REDEPLOY.md §1, §3.7): an address the
operator holds the key of, with no code (`cast code` prints `0x`), never a published development account.

## What it does not show

- **The owner's live path.** This is `Run.check()` and one `attempt(dry=True)`, not the preflight and the signed
  deployment `deploy_sepolia.py` runs without `--dry`: no Modal Secret, no key, no signing, no Volume record or resume,
  nothing sent to Sepolia.
- **The owner's roles.** The deployer is the zone run's keyless one (its nonce 0 on Sepolia gives the vault the
  address the recorded configuration names); the relayer, freeze authority and watcher are fork-only addresses
  (keccak of public labels); the prover is the fixture's. On the test network these are the owner's deployer
  (`deploy_sepolia.py`'s `DEPLOYER`), freeze authority, watchers and `FERRATA_CHECKPOINT_PROVER`, and a zone
  configuration made for the new vault.
- **Sepolia's gas.** anvil 1.3.6 executes Prague's rules; Sepolia executes Amsterdam's (EIP-8037 state gas). The gas
  above is the fork's: the test network's last deployment (`vault/deployments/sepolia-31-B.json`, eip8037) estimated
  about 81 M gas where this fork used 14.2 M, and V040-LIVE-ROUNDTRIP.md §3 gives the round trip's gas under Amsterdam.
- **The LEZ side.** It runs here only as the recorded run: its deposits imported, its claims and burns made on the
  zone; no zone, attestor, relayer service or bridge initialisation ran. The seals are the recorded ones
  (`e2e/runs/zone-bridge-v040-f1/` proved the checkpoint over the round trip's input followed by the prover).
- **A real forgery.** The verifier's code replaced by `STOP` stands in for one; it shows what the controls do, not an
  attack on RISC Zero's verifier.
- **A rerun, or a check of all of this.** `deploy/testnet/v040-gates.py`'s `post-f1-rehearsal` gate checks this
  record's files and does not rerun the fork: deploy_core.py's parameter checks on `params.json`, `deployment.json`
  (complete, Sepolia, the vault at `lezConfig.vault`), one line of `deploy.txt` (`vault contract  FerrataVaultV040`),
  and in `transcript.txt` the submission with its prover, `finalizeAttested`, a release paid, the prover's
  `claimOwed`, the refused replay, no STOP and the last line. It does not read the rest of the read-back (the
  `9 of 9 checks hold` line among it), the second release, F-1's cancel-and-resubmit, the owed split, the forgery
  controls, `run.json` or the journal: those rest on this record as written. The transaction hashes here and in the journal are of a fork that no longer exists: they make the
  record harder to edit unnoticed, not a proof that it ran. To check it, run the recipe again (about half a minute;
  the fork's block, the hashes and the times will differ, the results and the gas should not).

## Files

[`params.json`](params.json), [`deploy.txt`](deploy.txt), [`deployment.json`](deployment.json),
[`transcript.txt`](transcript.txt), [`run.json`](run.json) and [`deploy/net/`](deploy/net/) (the journal and events of
`scripts/pubnet.sh` under `deploy.sh`) as the run wrote them; [`first-run-transcript.txt`](first-run-transcript.txt)
from the first run (above). `deploy.txt` ends with `deploy_core.py`'s instructions for verifying a live deployment (its
Modal Volume record, Sourcify, Etherscan): on a fork there is nothing to fetch or verify there. The forge logs of each
step and `deploy.sh`'s own logs are not committed (they name the machine's paths).
