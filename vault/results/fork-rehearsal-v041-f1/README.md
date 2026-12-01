# The LEZ v0.4.1 vault after internal review F-1, deployed by the deploy tool and run on a Sepolia fork with real post-F-1 proofs (1 December 2026)

`vault/script/fork-rehearsal-v041.sh` on the build machine with Foundry 1.3.6 (`forge` and `anvil` 1.3.6, run.json;
a worktree of its own at the recipe's commit), over the v0.4.1 zone's round trip
([`../../../e2e/runs/zone-bridge-v041/`](../../../e2e/runs/zone-bridge-v041/README.md): four LEZ v0.4.1 sequencers
on Logos Blockchain 0.4.0, real attestors, all four attestations, n = 4, t = 3, every signature bound to the chain's
zone) with its checkpoint proven by the post-F-1 `checkpoint_b_lez040` once, in that run itself — by the run's own
deployer, the journal's word 17 and the checkpoint-fee recipient
(fixture `vault/test/real/fixtures/zone-bridge-v041.json`):

    cd vault && FERRATA_FORK_PORT=18547 script/fork-rehearsal-v041.sh <log directory>

anvil forked from a public Sepolia endpoint (publicnode, the recipe's default: `FERRATA_FORK_URL` was unset) at block
12,251,019 (2026-12-01 15:18:48 UTC), five blocks behind its head as `deploy_core.py` chooses; the whole run took
26 s ([`run.json`](run.json): the tools, the block, the duration, the deployed vault's code hash, and the sha256 of
the recipe's files, the records it read, `foundry.toml`, `lib.lock`, `scripts/vault_libs.py` and every source under
`vault/src` — each equal to that file in this tree; all 23 checked here with `sha256sum`, no difference. `vault/lib`
was copied from an earlier checkout and checked by the script against `lib.lock` (`scripts/vault_libs.py`, before the
build), its tree not hashed in `run.json`). No key was used and nothing was sent to Sepolia:
every transaction stayed on the fork, from impersonated accounts; the deploy tool's network journal
([`deploy/net/journal.jsonl`](deploy/net/journal.jsonl)) names the fork, `http://127.0.0.1:18547`, as the only
endpoint that took each of its eight transactions. Result: **FORK REHEARSAL 31 OK** ([`transcript.txt`](transcript.txt),
each sent step with its transaction hashes). There was one run: no earlier failed run, no first-run transcript
(the v0.4.0 record's [one](../fork-rehearsal-v040-f1/README.md) came from its prover holding code on Sepolia; this
run's prover held none, below).

## What it shows

1. **The parameters as the owner fills them.** `script/params/sepolia-v040.template.json` (v0.4.0's template, kept)
   filled from the recorded v0.4.1 zone: its bridge configuration (`lezConfig`, from `lez/session-a/session-a.json`
   and the vault its `identity.json` names), which names v0.4.1's bridge build `0xb6cafbf7…6c3c` — the only one in
   `deploy_core.py`'s `LEZ041_BRIDGES` — and whose hash is the run's configId `0x40d5b398…7030`, its genesis state
   `0xd5a4fe69…d465`, nMin 4, tMin 3 ([`params.json`](params.json)). The programs are v0.4.0's post-F-1 ones, kept on
   v0.4.1 (ADR 0067): `checkpoint_b_lez040` `0x839ee9f3…c61b`, `checkpoint_lez040` `0x250c31ce…f34f`, `release_31`
   `0xf279af41…a6fd`. The fixture's 18-word journal names this chain, this vault and this configuration, and as word
   17 the prover `0x30aaBBF57DCbB3c8E7E32a32726498819eDfb682` — the run's own deployer, which proved the checkpoint
   itself. Unlike the v0.4.0 record, whose fixture carried its own prover (Foundry's third test-mnemonic account) and
   whose checkpoint was proven again by a separate post-F-1 run, this fixture has no prover field: the recipe takes
   the prover from the journal's word 17, after checking it equals the run's identity's deployer — the address that
   proved the checkpoint in the run itself is the address the fees are owed to.
2. **The deployment by the deploy tool** ([`deploy.txt`](deploy.txt), [`deployment.json`](deployment.json)):
   `script/fork_deploy.py` runs `script/deploy_core.py` as `deploy_sepolia.py --dry` does, unchanged: `Run.check()`
   against the public endpoint itself (chain 11155111; the deployer's latest and pending nonces; the programs, which
   it refuses before F-1; `lezConfig`'s hash and that it names Sepolia, this vault and a v0.4.1 bridge build; the roles;
   the vault's predicted address; no code there), then `Run.attempt(dry=True)`: its anvil fork of the endpoint, the
   deployer impersonated, `script/deploy.sh` with `FERRATA_VAULT_CONTRACT=FerrataVaultV040` (eight transactions:
   verifier 3.1.0, emergency stop, library, vault, test token, the stop's owner renounced, two registrations;
   14,186,254 gas — the same total as the v0.4.0 rehearsal's, the contracts unchanged), then its read-back from the
   chain: `vault contract FerrataVaultV040`, the post-F-1 program, the configuration, rule (B), nMin/tMin, the roles,
   Δ = 3,600 s, the caps: **9 of 9 checks hold**. The vault is at
   `0xE9bD0e958697fE8aA6633DFEd2b8D0234F69D04C`, the address the zone's configuration and proofs bind. Two things
   differ from `--dry`, both made by `fork_deploy.py` and printed in `deploy.txt`: the fork deploy_core.py starts is kept
   running after the attempt (deploy_core.py stops it), so that the round trip runs on the vault it deployed; and the
   deployer's balance is set on the fork before `deploy.sh` runs (its line in `deploy.txt` still reads "with its real
   balance", which is deploy_core.py's own text): the deployer is the zone run's keyless one, which holds no Sepolia
   ETH. `scripts/test_fork_deploy.py` holds both departures and that nothing else changes.
3. **The round trip on it with real seals** (`script/RehearsalV041F1.s.sol`):

| Step | Sender | Result | Gas |
|---|---|---|---:|
| the journal names this chain, this vault, its configuration, its genesis, and word 17 the prover; the vault pins the proof's program | anyone | checked | (a call) |
| the run's two deposits, 0.001 ETH each plus the relay fee | depositor | 2 leaves | 226,401; 172,199 |
| the inherited two-argument `submitCandidate(c, seal)`; the same seal naming the sender as prover | relayer | refused: `ProverRequired`; `VerificationFailed` | (calls) |
| **`submitCandidate(c, prover, seal)`** with the post-F-1 seal | relayer (not the prover) | candidate, naming the prover | 384,230 |
| internal review F-1's sequence: the watcher cancels the candidate | watcher | cancelled | 41,460 |
| the watcher sends the same seal again: naming itself; naming the proof's prover | watcher | refused: `VerificationFailed`; accepted, the candidate names the prover | 381,430 |
| after Δ = 3,600 s: `finalizeAttested` | relayer | final, burn root accepted | 225,497 |
| D1 (a): the freeze authority freezes releases; a release | freeze authority; relayer | refused: `ReleasesAreFrozen` | 47,347 |
| releases unfrozen | freeze authority | | 25,374 |
| both releases with their `release_31` seals (after the 120 s release delay) | relayer | paid 0.000999 ETH each (the fixture's amounts); each 0.000001 ETH checkpoint fee owed to the prover | 427,061; 390,337 |
| the first release again | relayer | refused: `NullifierAlreadyUsed` | (a call) |
| owed after both releases | | the prover 2,000,000,000,000 wei; the relayer that submitted and finalised 0; the watcher that cancelled and resubmitted 0 | |
| **`claimOwed(ETH)`** | prover | paid 2,000,000,000,000 wei: `OwedClaimed(prover, ETH, 2e12)`, the vault's balance down by it, the prover's up by it less the gas | 35,664 |
| **the advisory's forgery stood in for**: one more deposit, then the verifier's code replaced on the fork by one `STOP` opcode, which accepts every seal | depositor | | 160,135 |
| D1 (a): a watcher pauses checkpoints; a forged checkpoint (a state and burn root nobody attested), with the prover | watcher; relayer | refused: `CheckpointsAreFrozen` | 47,260; (a call) |
| D1 (a): the freeze authority freezes releases; a forged release (a burn nobody made) | freeze authority; relayer | refused: `ReleasesAreFrozen` | 47,347; (a call) |
| the freeze lifted: the same forged release | freeze authority; relayer | **paid** 0.000999 ETH: what the controls are for | 25,374; 200,229 |

**The fee recipient must be an account only the operator holds.** Here it is the zone run's own keyless deployer
(the recipe's keccak-of-a-label address, nonce 0 on Sepolia): an address whose key nobody holds, which on Sepolia held
no code at the fork's block, so the recipe's code-removal step had nothing to remove and printed nothing, and the
claim stayed in the account: the prover's balance rose by 1,999,999,679,024 wei plus 320,976 wei of gas — the
2,000,000,000,000 wei owed. The v0.4.0 record's prover was Foundry's third test-mnemonic account, which on Sepolia
holds an EIP-7702 delegation; a first run by an earlier version of that recipe left the code in place and the payout
ran on (its `first-run-transcript.txt`). There was no such first run here. For the test network's
`FERRATA_CHECKPOINT_PROVER` (V041-REDEPLOY.md §1, §3.7): an address the operator holds the key of, with no code
(`cast code` prints `0x`), never a published development account.

## What it does not show

- **The owner's live path.** This is `Run.check()` and one `attempt(dry=True)`, not the preflight and the signed
  deployment `deploy_sepolia.py` runs without `--dry`: no Modal Secret, no key, no signing, no Volume record or resume,
  nothing sent to Sepolia.
- **The owner's roles.** The deployer is the zone run's keyless one (its nonce 0 on Sepolia gives the vault the
  address the recorded configuration names) and, being the checkpoint's prover, the fee recipient; the relayer, freeze
  authority and watcher are fork-only addresses (keccak of public labels). On the test network these are the owner's
  deployer (`deploy_sepolia.py`'s `DEPLOYER`), freeze authority, watchers and `FERRATA_CHECKPOINT_PROVER`, and a zone
  configuration made for the new vault.
- **Sepolia's gas.** anvil 1.3.6 executes Prague's rules; Sepolia executes Amsterdam's (EIP-8037 state gas). The gas
  above is the fork's: the test network's last deployment (`vault/deployments/sepolia-31-B.json`, eip8037) estimated
  about 81 M gas where this fork used 14.2 M, and V041-LIVE-ROUNDTRIP.md §3 gives the round trip's gas under Amsterdam.
- **The LEZ side.** It runs here only as the recorded run: its deposits imported, its claims and burns made on the
  zone; no zone, attestor, relayer service or bridge initialisation ran. The seals are the recorded ones
  (`e2e/runs/zone-bridge-v041/` proved the checkpoint over the round trip's input in the run itself, followed by the
  prover's word 17; there is no separate post-F-1 re-proving run to read, as the v0.4.0 record's fixture came from).
- **A real forgery.** The verifier's code replaced by `STOP` stands in for one; it shows what the controls do, not an
  attack on RISC Zero's verifier.
- **A rerun, or a check of all of this.** `deploy/testnet/v040-gates.py --tag v0.4.1`'s `post-f1-rehearsal` gate
  checks this record's files and does not rerun the fork: deploy_core.py's parameter checks on `params.json`,
  `deployment.json` (complete, Sepolia, the vault at `lezConfig.vault`), one line of `deploy.txt` (`vault contract
  FerrataVaultV040`), and in `transcript.txt` the submission with its prover, `finalizeAttested`, a release paid, the
  prover's `claimOwed`, the refused replay, no STOP and the last line. It does not read the rest of the read-back (the
  `9 of 9 checks hold` line among it), the second release, F-1's cancel-and-resubmit, the owed split, the forgery
  controls, `run.json` or the journal: those rest on this record as written. The transaction hashes here and in the journal are of a fork that no longer exists: they make the
  record harder to edit unnoticed, not a proof that it ran. To check it, run the recipe again (about half a minute;
  the fork's block, the hashes and the times will differ, the results and the gas should not).

## Files

[`params.json`](params.json), [`deploy.txt`](deploy.txt), [`deployment.json`](deployment.json),
[`transcript.txt`](transcript.txt), [`run.json`](run.json) and [`deploy/net/`](deploy/net/) (the journal and events of
`scripts/pubnet.sh` under `deploy.sh`) as the run wrote them, copied unchanged from the run's log directory, and this
README, written from that run. There is no first-run transcript: there was one run. `deploy.txt` ends with
`deploy_core.py`'s instructions for verifying a live deployment (its Modal Volume record, Sourcify, Etherscan): on a
fork there is nothing to fetch or verify there. The forge logs of each step and `deploy.sh`'s own logs are not
committed (they name the machine's paths).
