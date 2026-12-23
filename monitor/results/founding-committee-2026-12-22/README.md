# The watcher and a vault that keeps its founding committee (22 December 2026)

`monitor` on our vault on LEZ's public testnet (Sepolia, `0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112`), whose finalised
checkpoint 0 names the channel's four founding keys while the channel now has six
([ADR 0068](../../../docs/decisions/0068-public-testnet-rule-a-founding-keys-and-derived-wait.md)). Same node view each
time (the adapter's, 22 December 15:53Z), Sepolia read only, no key, `--dry-run`.

| Run | Exit | What it says about checkpoint 0 |
|---|---|---|
| `live-only/`: by the channel's live key set, as before | 0 | **critical** `finalized-wrong`, `keySetNotLive` (N 4, T 3 against N 6, T 4), "revokeFrom(0) by the freeze authority": a false alarm |
| `founding/`: `--founding-committee` with the deployment's `identity.json` | 0 | passes its audit; one warning, `founding-committee-not-live`, names the two added keys |
| `other-keys/`: the same file with another first key | 1 | not started: its keys do not give the `genesisState` this vault was deployed with |

Again, with a node view from the adapter: `bash monitor/results/founding-committee-2026-12-22/run.sh MONITOR NODE_VIEW OUT`.
Rules and refusals without a chain: `cargo test` in `monitor/` (`a_kept_founding_committee_is_accepted_only_while_the_channel_has_all_of_it`,
`the_public_vaults_identity_file_gives_its_genesis_state`, `a_checkpoint_under_the_kept_founding_committee_passes_its_audit`).

Not shown: a pending candidate of this vault judged live (the next one is not submitted yet), and a monitor with a key.
