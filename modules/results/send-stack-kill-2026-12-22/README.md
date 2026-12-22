# The relayer and the monitor on Logos's send stack, killed and cut off: every check passed (RFP-022 R.6, 22 Dec 2026)

`modules/scripts/send-stack-kill.sh`, whole, with the checks the reviews added after
[27 November's run](../send-stack-kill-2026-11-27/README.md), on this tree's modules: **53 of 53 checks**
(`checks.tsv`, `summary.txt`). One headless Logos Core ran `ferrata_relayer_module` and `ferrata_monitor_module` with
Logos's own `tx_sender_module`, `signer_manager_module`, `keystore_module`, `fee_module` and `eth_rpc_module` and its
headless approver `evm_signer_cli`, all built from their sources at the revisions `modules/scripts/send-stack.sh`
pins. The chain was a local anvil (1.3.6, chain id 31337, nothing public), reached only through
`e2e/netfault/holdproxy.py`. Ferrata's two modules were built by `modules/scripts/check.sh` at `be29181a`. The machine
was a Linux PC of ours, busy with other work at the time. `lgx-sha256.txt` names every package.

    STACK=<send-stack.sh build OUT> FERRATA_LGX=<check.sh OUT> bash modules/scripts/send-stack-kill.sh OUT

| Step | Fault | What happened (the relayer's or monitor's own lines) | Checked on the chain |
|---|---|---|---|
| K0 | none | a rule (B) checkpoint sent through `tx_sender_module` | one `submitCandidate` |
| K1 | `finalizeAttested`'s broadcast trapped before the node; the 7 module hosts SIGKILLed (Logos's five and Ferrata's two) | after the restart the approver unlocked the two locked wallets; the relayer found its request forgotten and sent it again at the same nonce (`inflight-request-forgotten`, `inflight-lost`, `inflight-resent`, `finalized`) | one `finalizeAttested` |
| K2 | a release's broadcast delivered and its answer held; the relayer module's host alone SIGKILLed | the restarted relayer found the release mined (`inflight-found`), booked the job, collected the fees | one `release`; the recipient paid once (0.0989 ETH: the denomination less the relay and checkpoint fees); its nullifier used; one `claimOwed` |
| K3 | a checkpoint broadcast and pending (in anvil's pool, its hash in the relayer's record, not mined); the whole Logos Core SIGKILLed, the daemon and all 13 hosts | a block mined; after the restart the round booked it | two `submitCandidate` in all |
| K4 | the endpoint down for a whole round | the relayer waited (`waiting-for-rpc`) and gave up after its 600 s, nothing sent; the next round finalised | two `finalizeAttested` in all |
| K5 | a checkpoint's broadcast answered 503 at once and delivered to the node later | the first round deferred it and kept its record; the next found it mined (`inflight-found`) and did not send it again | three `submitCandidate` in all |
| M1 | the monitor's `cancelCandidate` trapped before the node; the 7 module hosts SIGKILLed | the restarted `tx_sender_module` put its new cancel at nonce 1, behind the lost request's nonce 0; the monitor filled the gap at 0 with the same call the plain way (`gapFill`), and the module's cancel then reverted, changing nothing | the wrong candidate cancelled once, and gone |

At the end the relayer had sent 7 transactions for 7 effects (nonces 0 to 6 without a gap, every receipt successful),
with every job in `done/`, no record in flight, nothing queued, and the vault's final state the second checkpoint's.
Each fault is itself a check: it fired, and exactly the hosts meant were killed. `run/kills.log` holds every SIGKILL's
command line, cut at a fixed width by the script (a path cut there ends in `OUT…`).

**A first run the same day failed, and found a bug of ours** ([`run-1/`](run-1/)): 20 checks passed and 24 failed.
The relayer's very first `custody` was refused (`run-1/core-up-0.log`: `unlock` answered `unknown_account` for the
account that `accounts` had just listed), so it had no account to send from, and the steps after it had nothing to
recover. Logos's signer manager lists a new account before `keystore_module` has sealed its wallet; the keystore writes
the sealed records first and puts the key that opens them in place last (logos-evm-keystore-module `e83a899`,
`index.rs`, `open_seed`), so for a moment it holds the account and cannot name it. `custody` took that answer for a
refusal. Since `be29181a` it asks again for up to 20 s when the answer is that the account isn't there, and only then
(`cli/src/logos_send.rs`, `monitor/src/logos_send.rs`; the unit test
`custody_waits_while_the_keystore_seals_the_new_wallet`, with the refusal word for word). The run recorded here is the
next one, on the modules with that change and nothing else changed. It doesn't show the wait being needed again: its
ten `custody` calls took 150 to 877 ms.

After a restart of Logos Core's signer stack nothing stays unlocked, by Logos's design: a daemon on this route goes on
once a person unlocks its wallet in the Signer app. The script plays that person with `evm_signer_cli`.

The run's generated keys and password are not in this record (checked against each file before copying);
`run/anvil.log` prints anvil's own published test accounts, as anvil always does. Paths: `OUT` is the run's folder,
`STACK` and `FERRATA_LGX` the two builds.
