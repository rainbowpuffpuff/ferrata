# Internal security review of the Ethereum half, 27 November 2026

**This is not an external audit.** It is the project's own review, made with coding agents, of code the same project
wrote. RFP-022 Security #1 (a third-party audit of both contracts, its report published) and RFP-022 S.8 stay
**not yet**; the scope an auditor would quote is [`audit-scope.md`](audit-scope.md). Nothing here is evidence that
the code is safe: it is a list of what was looked at, what was found, and what was changed.

## 1. Scope, method and result

**Scope.** The tree at `50b396a8` (public main, 27 November 2026): `vault/src/FerrataVault.sol` and
`vault/src/FerrataRegistry.sol` (the linked library), their use of RISC Zero's `RiscZeroGroth16Verifier` 3.1.0 and
`RiscZeroVerifierEmergencyStop` (risc0-ethereum v3.1.0, `vault/lib.lock`) and of OpenZeppelin 5.4.0; caps, freezes,
retirement and sunset, refunds, fees, and token handling (fee-on-transfer, rebasing, ERC-777 hooks, non-standard
returns, pause and blocklist); the deployment and admin scripts under `vault/script/`; the EVM calls of the relayer
(`cli/src/relayer.rs`, `relayerd.rs`, `eth.rs`) and the monitor (`monitor/src/`). The LEZ programs are out of scope
except where an Ethereum-side outcome depends on them (section 5).

**Method.** The ethskills audit method (`audit`, `security`, `testing`, `standards`): the pinned checklists of
austintgriffith/evm-audit-skills at `ffe4b670e78e1945bcf275f79d4b7b0481bcff35` (general, precision-math, access-control,
dos, erc20, bridges, chain-specific, signatures), one specialist per group of domains reading the code independently
(three Claude subagents: vault logic; token handling and cross-chain binding; EVM clients and deployment scripts),
the reviewer's own line-by-line reading of both contracts, and every claimed finding confirmed against the code and,
where it could be, by a test that fails on `50b396a8`. Earlier reviews were not re-reported: the review of
11 November 2026 and its fixes ([`../reviews/security/`](../reviews/security/)), the vault review of 16 November
(F-1 … F-9) and the red team of 18 November. Line numbers are at the review's own tip, `5fdd573b`, unless a commit is
named (`vault/src/FerrataVault.sol` there is three lines longer than at `50b396a8` after line 690, from S-1's fix); the
merge with ADR 0048's vault of 27 November 2026 moved them again.

**Result.** No critical or high finding. Four findings fixed and two in part, each change with a test that fails on
`50b396a8` and passes after it: one medium (the monitor's nonce), five low (the vault, the deployment default, the
verifier check, and in part the monitor's command environment and `admin.sh`). Three fee-code findings went to the fee
rewrite (ADR 0048, branch `f13-lez`) unchanged. On 29 November 2026 F-1 was fixed for LEZ v0.4.0's checkpoint programs
and their vault only, with a test that fails on `d86b4eb0` (section 2); it stays open on rc3. Later on 29 November 2026
the open client findings were fixed, each with a test that fails without it, and the reviews of those fixes (one
reviewer per area, then two rounds over the whole change and two independent reviews of the relayer and the monitor)
were folded in the same way: C-4, C-5, C-6 and C-8 fixed, C-3 fixed on the plain path, C-2 and C-7 in part (the rows
and paragraphs below say what is left, among it the route through `tx_sender_module`, whose module chooses the fee
fields and replaces nothing here). C-4's parent-process `/proc` caveat remains an operator configuration
requirement, not something `unsetenv` can guarantee away. The rest are documented below with the reason they were not
fixed. On 30 November 2026 two independent reviews of the integrated tree (`9ee0aabd`), one of the monitor and the
testnet watcher, one of the relayer, found three high, nine medium and two low findings (C-9 to C-22, section 2a); all
were fixed, each with a test that fails without it, and two further review rounds of the monitor's fixes were folded in.
They close C-2's journal-digest comparison, C-3's Logos-route fee fields and C-7's booking at the first receipt.

| ID | Severity | Where | Finding | Status |
|---|---|---|---|---|
| C-1 | Medium | monitor | One failed send leaves a nonce gap: every later cancel, pause or revoke waits behind it for good | **fixed** (`cb6f0120`) |
| C-2 | Medium | monitor | A candidate read as gone or stale once, from one unpinned RPC read, is never checked again | **in part** (29 November 2026): pinned reads, Gone/Stale confirmed over three passes and rechecked, the last `--reorg-margin` blocks' logs read again at every poll; **fixed** (30 November 2026, C-12): the stored journal digest compared before a decision |
| C-3 | Medium | relayer | No gas ceiling or profitability check: a recipient that burns gas costs the relayer about ten times a release | **fixed on the plain path** (29 November 2026): `--max-gas` (on by default) and the signed fee fields within `--max-fee-per-gas`; an opt-in profitability check (`--profit-margin-bps`: the signed worst case priced against the fee, token fees valued with `--token-wei-per-unit`, a price that does not pay waits, resends and bumps priced again; `relayerd::tests`); on `--send-via logos` the request names the priced fee fields (30 November 2026, C-19); open: a policy for recipients with code |
| S-1 | Low | vault | A token hook can retire the vault or finalise a sunset checkpoint inside `deposit`, which then lands anyway | **fixed** (`ad2e91d5`) |
| S-2 | Low | deploy script | The default release floor is below the largest exit: an admin can set caps that refuse a 10,000-token release or a 0.1 ETH refund for good | **fixed** (`1da2fd28`) |
| S-3 | Low | verifier check | `check-verifier.sh` trusted `SELECTOR()`: a fake verifier, a fake stop, an owned or tripped stop all passed | **fixed** (`68b3e124`) |
| F-1 | Low | vault, fee code | A cancelled or revoked candidate's public seal can be resubmitted by anyone, who then takes its checkpoint fees | **fixed on the LEZ v0.4.0 path** (`e2bf4168`, `8b468ca6`, 29 Nov 2026: the v0.4.0 checkpoint programs name the fee recipient, `FerrataVaultV040` pays it; a watcher that also proves can still cancel and replace with its own proof, section 2); **open on rc3** (FerrataVault v5 and the release candidates' programs, unchanged) |
| V-1 | Low | vault | A token the admin registers with a large `unitWeight` can use the shared global release bucket up, floor or not | documented |
| C-4 | Low | monitor | The watcher key in `--key-env` is inherited by every `sh -c` child; node and alert commands have no timeout | **fixed in code**: `--command-timeout` and environment/file-only key delivery, `command_timeout.rs`, `child_env.rs`, `test_bridge_keys.sh`; the RPC URL kept from commands and alerts, command output bounded, failed alerts kept and retried, nodes read at once and pages sent after the decisions (second review, section 2); the parent's `/proc` needs the documented operator credential setup |
| C-5 | Low | `deploy.sh` | A Hoodi or Holesky RPC is routed through the Sepolia proxy | **fixed**: `pubnet_deployment_network` (loopback by host only), a reused proxy must serve the requested network; `test-deploy-network.sh`, `test_pubnet_reuse.sh` |
| C-6 | Low | `admin.sh` | No chain or code check (an action on an empty address reports success); `--password` on argv; global caps shown as ETH | **fixed** (chain pin added; argv passwords removed and raw value units restored; `test-admin-security.sh`) |
| C-7 | Low | relayer | No replacement of a stuck transaction; a job is booked at the first receipt | **in part**: a stuck plain-path transaction is replaced at its nonce, both fees 12.5% higher (rounded up) within `--max-fee-per-gas` (`relayerd::tests`); booking at `--confirmations` depth (30 November 2026, C-18); a final mined revert unchanged |
| C-8 | Low | monitor, relayer, `admin.sh` | The chain id is not pinned | **fixed** (29 November 2026): the pin is required and `eth_chainId` read again before every send; every signed transaction names the pinned id (relayer, `ferrata`, monitor, `admin.sh`); the relayer's state directory belongs to one chain, vault and account (`test-admin-security.sh`, `chain_id.rs`, `relayerd::tests`, `chain::tests`) |
| V-2 … V-6, F-2, F-3, I-* | Info | various | Section 4 | documented |
| C-9 | High | monitor | One stuck cancellation held up the next candidate's decision, and later sends queued behind it | **fixed** (30 November 2026): kept before sent, never waited for, replaced at its nonce; section 2a |
| C-10 | High | testnet watcher | A critical alert of the deployed watcher reached no operator | **fixed in the repository** (30 November 2026): pager, heartbeat alarm; the stack update is the owner's |
| C-11 | High | monitor | A reorganisation that took a revocation away ended the fraud audit | **fixed** (30 November 2026): revocations read again until deep |
| C-12 | Medium | monitor | The stored journal digest was not compared; a same-position replacement was taken for the old submission | **fixed** (30 November 2026) |
| C-13 | Medium | testnet watcher | The node view could serve an orphaned or guessed final tier | **fixed** (30 November 2026); its output-size limit open |
| C-14 | Medium | attestation monitor | Commands unbounded and given the whole environment; providers asked serially, unbounded | **fixed** (30 November 2026) |
| C-15 | Medium | attestation monitor | Another root at a recorded slot erased an unresolved divergence | **fixed** (30 November 2026) |
| C-16 | Medium | attestation monitor | An unreadable instance left a healthy, stale status and lag | **fixed** (30 November 2026) |
| C-17 | Low | testnet watcher | The keyed RPC URL world-readable and on the watcher's command line | **fixed** (30 November 2026) |
| C-18 | Medium | relayer | A reorganisation stranded a release booked at its first receipt | **fixed** (30 November 2026): booked at `--confirmations` depth |
| C-19 | Medium | relayer | `--max-fee-per-gas` and profitability did not bind Logos-signed transactions | **fixed** (30 November 2026): the request names the priced fee fields |
| C-20 | Medium | relayer | A late credit of an abandoned gas drop marked the next drop paid | **fixed** (30 November 2026) |
| C-21 | Medium | relayer | An endpoint that never answers defeated every timeout and halted all duties | **fixed** (30 November 2026) |
| C-22 | Low | relayer | Real-node test suites passed as no-ops without their dependency | **fixed** (30 November 2026) |

Severity: by demonstrated impact and exploitability, as the audit skill ranks it. A finding that needs the admin to
register a token of a given kind, or a deployer to misconfigure, is ranked by what follows if it does.

## 2. Fixed

### C-1 (Medium) — one failed send leaves the watcher a nonce gap for good

- **Where.** `monitor/src/chain.rs:155-161` at `50b396a8`: `ProviderBuilder::new().wallet(...)`. alloy-provider
  1.8.3's recommended fillers use `CachedNonceManager` (`fillers/nonce.rs`), which counts the nonce up at every fill,
  failed sends included, and never asks the node again; the nonce is filled concurrently with the gas estimate.
- **Path.** The monitor (long-running, one provider) tries a `cancelCandidate`; the send fails after its nonce was
  filled: a 429 or timeout at the estimate or the send, a candidate another watcher cancelled between the
  simulation and the estimate, no funds. Every later cancel, pause or revoke goes out one number too high and waits
  in the node's queue behind a number nothing fills; each times out after 180 s, an alert every five minutes. A
  transaction the same key sends elsewhere (the Logos module's route, an operator) makes the next one reuse a number.
- **Impact.** Under rule (B) a wrong candidate is final after Δ unless a watcher cancels it; the watcher that can no
  longer send is a watcher missing. Safety then rests on the other watchers and on `revokeFrom` inside the window.
- **Fix.** `signing_provider` builds the provider without the recommended fillers: gas estimation, the chain id, and
  `with_simple_nonce_management()` (the node's pending nonce at every send).
- **Test.** `monitor/tests/nonce.rs` (anvil): a send from an unfunded key fails, the key is funded, the next send must
  take nonce 0 and be mined; then the same key sends through another provider and the monitor's next send must follow
  it. On `50b396a8` the second send times out behind the gap (`TxWatcher(Timeout)`); now it passes, and the monitor's
  own suite (28 tests with C-4's) still does.

### C-3 (Medium) — an unbounded release estimate is now refused, and an underpaid release is not sent

- **Where.** `cli/src/relayerd.rs:567-572` at `50b396a8`: the estimate plus 30% and 20,000, with no ceiling and no comparison
  of its network cost with the relay fee. A recipient could burn the padded limit during its ETH transfer and still
  recover the payout through `owed` (V-6).
- **Fix (29 November 2026).** `Daemon::with_gas` refuses a release whose padded estimate (x 1.3 + 20,000) is above
  `--max-gas`, before anything is journaled or sent; its default is 1,000,000 gas, the largest release on Sepolia
  (661,632, `vault/GAS.md` row 34: the vault's first release with its fee credits) padded to 880,122, rounded up: the
  burner's tenfold is gone whatever else is configured. Only a release calls out to code the relayer did not choose,
  so checkpoint and fee calls are not bounded (the first version bounded every call at 600,000 from a Foundry figure,
  426,340, which a second review of these fixes found would refuse every Sepolia release, candidate (729,349) and
  finalisation (844,349); `the_default_ceiling_admits_sepolia_sized_calls_and_bounds_only_releases`). A lost release
  journaled before the ceiling whose estimate is above it is dropped (its nonce unspent) and its job refused, not
  resent. The profitability check is the operator's opt-in
  (`--profit-margin-bps`, off when absent): the deployed fee schedule's relay fees, 0.2% of a 0.001, 0.01 or 0.1 ETH
  denomination (2 x 10^12 to 2 x 10^14 wei), do not cover a release's 200,000 to 574,000 gas at ordinary prices, so on
  by default it would stop the network's relayer relaying nearly every release. With it on, a release pays only if `gas_limit * maxFeePerGas * (1 + --profit-margin-bps / 10,000)` is at most its relay fee (10%
  cost margin by default); `--accept-unpaid` is the explicit exception for a zero-fee job. An over-ceiling estimate is
  a final `job-refused` reason; a release that does not pay at the current price waits in the inbox and is tried each
  round until `--max-job-age` (a second reviewer's M-3: one gas spike refused a valid release for good;
  `relayerd_refuses_an_unprofitable_release_before_broadcast` checks the reason is temporary). `start` and `status`
  name the settings. The bounded limit is used by the plain sender and
  tx_sender_module's decimal-string `gasLimit`, and is kept in `inflight.json` for a resend, which keeps it even when
  `--max-gas` was lowered since (a second reviewer's L-1: the resend refused it and the record stopped every later duty;
  `a_lowered_max_gas_does_not_wedge_a_lost_transaction`).
- **Test.** `cli/src/relayerd.rs` `relayerd::tests`, over a stand-in JSON-RPC endpoint: an over-ceiling estimate and an
  unprofitable release are refused before `eth_sendTransaction` with their measured cost and fee in the reason; a
  profitable release is sent with the expected limit bounded by the ceiling, its profitability check observed and its gas
  limit recorded. `cd cli && cargo test -p ferrata-cli --lib relayerd`.
- **Token fees (a second reviewer's M-1).** The check compared a release's relay fee, paid in `r.token`'s base
  units, with wei: the six-decimal ERC-20 run's fees (0.25 to 25 tokens, 250,000 to 25,000,000 base units) were all
  refused at 1 gwei, and a token with many worthless base units passed. A token fee is now valued at the operator's
  `--token-wei-per-unit TOKEN=WEI[/UNITS]` (static operator policy, rounded up to a whole wei, so a paid fee is never
  worth zero and `--accept-unpaid`'s exception cannot take it in) before the comparison; a paid token
  release without a rate is refused with that reason, before a succinct release is wrapped
  (`token_relay_fees_are_valued_at_the_operators_rate_before_the_profit_check`).
- **The fee actually sent (a second reviewer's M-2).** The check sampled `eth_gasPrice` once while the signer's
  filler chose the EIP-1559 fields later, and a lost transaction was resent unpriced. Now every plain-path send is
  signed with the fee fields the relayer estimated (`eth_feeHistory`: twice the base fee plus the priority fee),
  lowered to `--max-fee-per-gas` (100 gwei by default) when above it, waiting (not refused) only while the base fee and
  the priority fee alone are above it, and a
  release must cover gas limit x that `maxFeePerGas`, its worst case. The release's fee in wei is journaled: a lost
  release is priced again before it is resent, on either route (dropped and planned again when it no longer pays;
  `a_lost_release_on_the_logos_route_is_priced_before_it_is_resent`). A same-nonce bump of a release already
  broadcast goes through up to `--max-fee-per-gas` even when its fee no longer covers it (logged `atALoss`): refusing it
  left the same refusal at every round with every later duty behind the stuck nonce (an independent review's M-2)
  (`sends_are_priced_at_their_signed_max_fee_and_a_lost_release_again`;
  `relayerd_sends_a_profitable_release_with_the_bounded_limit` checks the sent fields and the journal). Residual: on
  `--send-via logos`, `tx_sender_module` sets the fee fields; the relayer prices the same estimate but cannot bind them.
- **Residual, not changed.** No opt-in policy for recipients with code; that suggestion from the first review round
  remains operator-policy work, separate from stopping an unbounded or knowingly loss-making send.

### S-1 (Low) — a token hook lands a deposit in a retired vault

- **Where.** `vault/src/FerrataVault.sol:679-693`: `_checkDeposit` checks `retired || finalSunset`, then
  `safeTransferFrom` calls the token, then `_recordDeposit` appends the leaf.
- **Preconditions.** The admin registered a token that calls a hook of the sender inside `transferFrom` (ERC-777's
  `tokensToSend`) and either keyless retirement is open or a sunset candidate's wait is over (rule (B)) or its beacon
  recorded (rule (A)).
- **Path.** The depositor's hook calls the permissionless `retire()` or `finalizeAttested(c)` of a sunset checkpoint;
  neither is `nonReentrant`; the deposit then completes and a leaf is appended to the tree of a retired vault, or
  after the final sunset checkpoint that review L-3 made deposits stop at.
- **Impact.** The vault's statement that deposits revert forever after `retire()` (and after a final sunset) does not
  hold for such a token. No funds are lost: the leaf lies above the refund boundary and is refundable, and LEZ, after
  `Sunset`, imports nothing; a refund path computed against the earlier root must be recomputed.
- **Fix.** The check is made again after the pull (`FerrataVault.sol:691-693`), 63 bytes of the 153 left under
  EIP-170 (90 left). Measured again at the merge with ADR 0048's fee accrual (27 November 2026): 24,617 bytes, 41 over;
  the check before a deposit and the one after the pull now call one internal function, `_checkOpen()`, with the same
  condition and error: 24,567 bytes, 9 under, every vault test passing.
- **Test.** `vault/test/InternalReview.t.sol`: `test_S1_aTokenHookCannotLandADepositAfterRetirement`,
  `test_S1_aTokenHookCannotLandADepositAfterASunsetCheckpoint` (both "next call did not revert" on `50b396a8`), and a
  control in which the hook changes nothing. No other input `_checkDeposit` reads can be changed from an unprivileged
  hook: the freezes, the listing and the caps need a role, the index and the leaf sit behind `nonReentrant`, and a
  due fee change is put in force by `_checkDeposit` itself before the pull, so the permissionless `applyFees` a hook
  might call finds nothing due at the same timestamp (a review round's contrary reading was checked and is not so).

### S-2 (Low) — the default release floor lets an admin refuse the largest exits for good

- **Where.** `vault/script/DeployVault.s.sol:277-285` at `50b396a8`: the default immutable floor was one largest
  denomination of the token whose largest is worth least (0.1 ETH, 300,000,000 value units a day).
- **Path.** The floor exists so that no admin can throttle exits below it (the script's header). Caps the floor allowed
  were below the largest single exit: `setGlobalCap(Release, 300,000,000, …)` left a 10,000-token release
  (10,000,000,000 value units) refused for good, and `setTokenCap(ETH, Release, 0.1 ether, …)` (the default test's own
  call) a refund of a 0.1 ETH leaf, which returns its relay fee too (0.1002 ETH).
- **Impact.** A compromised or hostile admin key could stop the largest releases and refunds of a default deployment,
  within the rules the floor was meant to enforce. Not theft. The live Sepolia 3.1 vault was deployed with the old
  default; its floor is immutable.
- **Fix.** The default is the largest single exit over both tokens, a largest leaf's denomination plus its relay fee
  (10,025,000,000). `releaseFloorDailyValue` still overrides it.
- **Trade-off (review round 1).** The vault has one floor, in value units, for every release bucket, so the floor that
  admits the 10,000-token exit also binds ETH's release bucket to at least that value: by default about 3.34 ETH a day
  (before, 0.1 ETH). Under a forged proof, caps can then slow ETH releases no further than that; the release freezes
  stop them outright (ADR 0033's runbook, which rests on the freezes, not the caps). A floor per token, in a later
  vault, would remove the coupling; until then the deployer chooses with `releaseFloorDailyValue`.
- **Follow-up (final review round).** The script now refuses, before the vault and its immutable floor exist, token
  ceilings the floor would refuse at registration (`_capsAdmitTheFloor`; `test_S2_aCeilingBelowTheFloorIsRefusedBeforeTheVault`),
  and `vault/script/params/sepolia-31.json` pins the floor the live 3.1 vault was deployed with (300,000,000), so
  re-running that deployment's final check still matches its record.
- **Test.** `vault/test/DeployDefaults.t.sol` `test_S2_atTheLowestCapsTheFloorAllowsEveryExitStillPasses`: the admin
  sets every release bucket as low as the floor allows, each token's largest exit must fit, a 10,000-token release
  goes through, and so does the refund of a 0.1 ETH leaf after retirement and a sunset checkpoint (on `50b396a8`:
  0.1002 ETH > 0.1 ETH).

### S-3 (Low) — the verifier check trusted getters any contract can answer

- **Where.** `vault/script/check-verifier.sh` read `vault.verifier()`, the stop's `verifier()` and `SELECTOR()`, and
  passed on 0xe71e6620. The vault's constructor checks only that the verifier has code and answers `paused()` false.
  `DeployVault._check` compared the Groth16 verifier's code but only the stop's getters.
- **Path.** A deployer (a trust root already) wires a vault to a contract answering `SELECTOR()` 0xe71e6620 and
  `VERSION()` "3.1.0" that accepts every seal, behind RISC Zero's real stop; or to a contract that answers like the
  stop; or keeps the stop's owner, who can trip it and end releases and refunds for good. The script, which
  `docs/cli-coverage.md` offers third parties and the online check `sepolia-verifiers` runs, says "ok".
- **Impact.** An assurance gap, not an exploit of a deployed vault: the live 3.1 vault went through DeployVault's
  code-hash check. A vault "verified" this way could lose its whole escrow to forged proofs, up to the caps.
- **Fix.** For 3.1.0 the script requires the Groth16 verifier's code hash and the stop's code hash, its one
  immutable (the wrapped verifier's address) masked, to equal `vault/script/params/verifier-31.json`, the stop to
  have no owner and not be tripped. `vault/test/VerifierCode.t.sol` holds both pins to vault/lib.lock's build (the
  Groth16 hash equals the one the recorded DeployVault runs report). `DeployVault._checkStop` compares the stop's
  code with RISC Zero's built in simulation. The 3.0.0 branch (the four November vaults, capped at zero) is unchanged:
  it still checks only the selector and that both caps read 0 at the time of the run, not the code, the owner or the
  pause (review round 2), which suits vaults that are closed, not ones in use.
- **On Sepolia, read-only** (block 12,224,884): the 3.1 vault `0x1949…2787` passes the new check (verifier
  `0x43C8…dc96` and stop `0xC159…b314` as pinned, the stop renounced and not tripped), and the November vault
  `0x04eE…e44c` the unchanged 3.0.0 rule. The code hash is taken from `eth_getCode` (round 1: `cast codehash` asks
  for `eth_getProof`, which not every endpoint serves).
- **Test.** `vault/script/test-check-verifier-local.sh` (anvil; CI `vault`) deploys `script/CheckVerifierFixture.s.sol`:
  the honest wiring passes; a fake verifier, a fake stop, an owned stop and a tripped stop fail, each for its own
  reason. The checker of `50b396a8` passed all five. `DeployVaultChecks.t.sol` `test_S3_theStopIsCheckedByItsCode`.

### C-4 (Low) — commands are bounded; keys no longer go through a child's environment

- **Where.** `monitor/src/cli.rs` read `--key-env` without clearing it; `alert.rs` and `node.rs` used unbounded blocking
  waits. `deploy/testnet/host/bin/ferrata-bridge-keys` also gave `cast` a new keystore's password through
  `CAST_PASSWORD`. The earlier `b1be13ab` change already removed the hidden key from the command's environment.
- **Fix (29 November 2026, completing the code side).** `--command-timeout` (30 seconds by default, zero refused)
  applies to every node and alert command in the daemon. `alert::run_with_timeout` drains both output pipes
  concurrently, and on expiry kills the command's own process group, so a shell's `sleep` or other descendant cannot
  survive holding a pipe. A node timeout is the ordinary node-read error, leading to `node-unreadable`; an alert
  timeout is reported on standard error as `alert command failed`, never as success. `cli::signer` clears `--key-env`
  after copying the key, as well as registering it for removal from later children. Host key setup now feeds the
  password file through `script`'s pseudo-terminal once cast's prompt is shown (`script`'s output read through a pipe and
  discarded), not through `CAST_PASSWORD` or argv.
- **Parent process (operator requirement, still documented).** Linux may expose the original environment bytes in
  `/proc/<pid>/environ` even after `unsetenv`; code cannot guarantee their erasure. Use `--key-file` or an encrypted
  keystore and password file. `monitor/README.md` gives systemd's
  `LoadCredential=watcher-key:/etc/ferrata/watcher-key` with
  `--key-file ${CREDENTIALS_DIRECTORY}/watcher-key`; the supplied watcher and relayer units already use files.
- **Tests.** `monitor/tests/command_timeout.rs`: a 30-second default, CLI override and zero refusal; hanging node and
  alert commands each fail/return within their short test deadline and their descendants cannot write a late marker.
  `monitor/tests/child_env.rs` additionally requires the parent's variable cleared and keeps the no-child-key and
  control-variable checks. `deploy/testnet/tests/test_bridge_keys.sh` runs `ferrata-bridge-keys`' own
  `new_keystore` (the script sourced for it) with the `cast` on `PATH` behind an environment/argv recorder and a
  password file made as the script makes it: the password only reaches its prompt, launcher output is discarded, and
  the key/password files are `0600`. A second review of these fixes found the script's password file has no newline,
  on which `cast`'s prompt waited for good (key setup hung on a fresh host; the earlier test wrote its own file with
  one): `new_keystore` now feeds the file and a newline, and the test, whose file has none, fails at its 90-second
  deadline (SIGKILL) without that. Feeding it only once the prompt is shown fixes a race with cast's terminal setup seen
  under load; no test here makes that race fail on the old code.
- **Second review of these fixes (29 November 2026), each with a test that fails without it.**
  - *The RPC URL* (its L-2). `MONITOR_RPC_URL`, which commonly carries a provider's key or credentials, is kept out
    of every node and alert command like the key, and each alert line replaces the RPC URL, its user information and a
    key-bearing path with `<redacted>` before it reaches the log or the alert command (`child_env.rs`;
    `alert::tests::an_alert_line_never_repeats_the_rpc_urls_secrets`). `--rpc` on the command line stays visible in
    `/proc/<pid>/cmdline`: give a URL with credentials through `MONITOR_RPC_URL`.
  - *Output, not only time* (its M-3). The deadline bounded a command's time, not what it wrote: a node adapter echoing
    a huge answer, or a looping pager, could fill the monitor's memory within the 30 seconds. Standard output is now
    bounded at 16 MiB and standard error at 1 MiB; one byte more kills the command's process group at once with its
    own error (`alert::tests::output_over_the_bound_kills_the_command_and_its_group`,
    `the_default_standard_output_bound_is_sixteen_mebibytes`, `noisy_output_under_the_bounds_is_read_whole`). The
    timeout tests' late marker is now written by a background subshell a second later, so they fail if only the shell
    is killed (before, a 30-second `sleep` could not have written it within the test either way).
  - *A page that failed was counted as sent* (its M-2). `alert_once` recorded the fact before the alert command ran,
    and a command that hung (killed at its deadline) or failed was only reported on standard error: a dry-run watcher's
    one `would-cancel` page, or a `finalized-wrong` page before the revoke window, could be lost for good. Every daemon
    alert now stays in the state file's undelivered set until both the alert log and the alert command have taken it,
    and is tried again after 15 s, 30 s, ... at most 10 minutes; after three failed attempts an `alert-undelivered`
    line says so on standard error and in the log. A fact raised again is not sent again
    (`daemon::tests::a_failed_alert_delivery_is_kept_retried_and_delivered_once`,
    `a_failed_alert_log_write_is_retried`).
  - *Deadlines added up* (its M-4). Node commands ran one after the other, and each new alert's command ran inline,
    before the candidate after it was looked at: three hung adapters and their three hung pages took 180 s, past the
    default 120-second margin before a deadline. The node sources are now read at once (a poll waits for the slowest,
    not for their sum); alerts reach the log at once but the alert command only after the poll's decisions, within one
    `--command-timeout` in all, the most critical first, the rest first in line at the next poll. A poll's commands thus
    add at most two command deadlines, whatever the number of nodes and alerts
    (`daemon::tests::a_poll_waits_for_its_slowest_node_and_pages_after_its_decisions_within_one_deadline`: two hung
    nodes and a hung pager; it fails with the nodes read in turn, with the pages sent inline, and without the budget).
  - *A third reading of these fixes.* A critical alert (a cancellation, a pause, a revocation, `would-cancel`) owed
    to the alert command is written to the state file at once rather than at the poll's save, which a crash between
    them lost (`daemon::tests::a_critical_alert_is_saved_at_once`).
    The alert command is judged by its exit status, its output discarded: a pager that exits 0 has delivered even if
    a child of its own (a background `curl`) still runs, where waiting for that child's pipes counted it as failed and
    paged again at every retry (`alert::tests::an_alert_command_is_judged_by_its_exit_status`).
    `FERRATA_ETH_RPC`, the name the host's unit and `bridge.env` give the URL, is kept from every node and alert
    command too (`child_env.rs`); the unit still puts the URL on the monitor's command line (`--rpc`), which a
    deployment holding a keyed URL should replace by `MONITOR_RPC_URL`.
    Every RPC request the monitor makes is bounded (60 s): a request the endpoint accepts and never answers fails, as
    a failed poll (`poll-failed`), and the loop goes on to its alerts and retries (an RPC call that never answered held
    the loop for good: an independent review's M-1; `chain::tests::a_request_the_endpoint_never_answers_fails_at_its_timeout`,
    which waits out its 10-second guard without it). A deadline on the whole poll was tried and dropped: it cut polls
    that legitimately wait for two receipts or catch up a long log range, losing a mined cancellation's record.
    Candidates are decided in the order their windows end (its M-2, in part;
    `the_candidate_whose_window_ends_first_is_decided_first`; reading the chain's time again after a cancellation was
    tried and dropped: with the node views of the poll's start it could cancel an honest candidate whose tip turned
    final meanwhile). Still open: that wait
    (up to `--tx-timeout`, 180 s) runs inline, so a second candidate due within it is decided only after it; no fee
    replacement of a stuck cancellation.

### C-5 (Low) — only Sepolia uses the Sepolia proxy

- **Fix (29 November 2026).** `scripts/pubnet.sh`'s `pubnet_deployment_network`, called by
  `vault/script/deploy.sh`, selects `sepolia` only for chain id 11155111. A non-Sepolia loopback RPC selects `local`;
  `pubnet.py` then uses only that loopback endpoint. Hoodi (560048), Holesky (17000), and every other non-loopback
  chain are refused before proxy startup rather than being sent to Sepolia's endpoint list. The test deployments on
  local chain id 31337 and Sepolia-id forks remain supported.
- **Test.** `vault/script/test-deploy-network.sh`: direct routing cases plus the real `deploy.sh` with stand-in `cast`
  and proxy launcher. Sepolia records `--network sepolia`; Hoodi and Holesky name their chain id in a refusal and leave
  the proxy-call record empty. No network is used.
- **Later the same day.** Loopback is decided by the URL's host alone (an `http`, `https`, `ws` or `wss` authority
  without userinfo: `localhost`, `127.0.0.1` or `[::1]`, optional numeric port); the earlier pattern took
  `https://evil.example/?a=http://localhost:1` for a loopback RPC. A second reviewer's L-3: `pubnet_up` reused any
  answering proxy of the same journal, so a Sepolia proxy left running (or named by `PUBNET_URL`) served a later run
  that asked for a local fork. `pubnet_status` now names the proxy's network and a proxy is reused only for the same
  one; another network stops the run (`deploy.sh` exit 1) without a second proxy on the journal; one that names none
  is not reused. `scripts/test_pubnet_reuse.sh` (stand-in proxies on loopback: a mismatch through `PUBNET_URL` and
  through `<state>/port`, a match, an older status) and the host cases in `test-deploy-network.sh` fail on the
  earlier `pubnet.sh`.

### F-1 (Low), on the LEZ v0.4.0 path only — the checkpoint fee follows the proof, not its sender

- **Where.** `vault/src/FerrataVault.sol` `submitCandidate` stores `prover: msg.sender`; the checkpoint journal (17
  words) names no recipient, so a seal submitted again after `cancelCandidate`, `revokeFrom` or a stale candidate pays
  whoever sends it (section 3).
- **Fix (29 November 2026, [ADR 0063](../decisions/0063-v040-checkpoint-proofs-name-their-fee-recipient.md)).** LEZ
  v0.4.0's checkpoint programs `checkpoint_lez040` and `checkpoint_b_lez040` read a 20-byte prover after the rule's
  input and commit it as an 18th journal word (`checkpoint/crates/checkpoint-core/src/lez_0_4_0/prover.rs`, `e2bf4168`;
  new image ids `0x250c31ce…f34f` and `0x839ee9f3…c61b`, `docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`).
  `vault/src/FerrataVaultV040.sol` (`8b468ca6`) is FerrataVault with `submitCandidate(c, prover, seal)`: the seal is
  verified over the 18 words and the candidate stores that prover; finalisation re-hashes the 13-field checkpoint with
  the stored prover; the two-argument form reverts. Anyone may still submit (the sender pays the gas only), a copy of a
  submission pays the same prover, and a seal cannot be moved to another (its digest changes). F-2's router case does
  not arise there either: the proof, not the router, names the payee. FerrataVault (v5) changed by four `virtual`
  keywords only, its runtime bytecode equal apart from the metadata hash; the release candidates' checkpoint programs
  did not change, so rc3 keeps F-1 (the deployed vault cannot change anyway).
- **Tests.** `vault/test/ProverBinding.t.sol` (mock verifier, 14 tests): the watcher's cancel-and-resubmit, a
  revocation, a stale candidate, a front-runner naming itself, a zero prover, the two-argument form and 17-word journals
  refused, a live candidate keeping its prover, rule (A)'s second proof, FerrataVault's other refusals, records and
  events on V040's submission, the three residuals below, and the v5 vault still paying the watcher (rc3 open); 18
  mutants of V040 and the registry each fail one of them or the real suite.
  `vault/test/real/ZoneBridgeV040F1.t.sol` (RISC Zero's verifier 3.1.0): the v0.4.0 round trip's checkpoint proven
  again with the new `checkpoint_b_lez040` and a prover (`e2e/runs/zone-bridge-v040-f1/`), accepted under its prover,
  final, both releases crediting it; refused under another prover; the watcher's copy pays the prover; the v5 vault
  refuses it. On `d86b4eb0` the v0.4.0 path's vault is FerrataVault, where the same steps pay the watcher
  (`test_F1_stillOpenOnTheV5Vault`, and the red run in `e2e/runs/zone-bridge-v040-f1/README.md`).
- **What remains (Low, documented, not fixed).** Replaying a seal no longer moves the fee, but replacement with a
  distinct proof can reassign it. After the freeze authority revokes a checkpoint for an honest reason, an unrelated
  witness holder can submit its own self-named proof first on the restored parent, finalise it, and receive fees from
  later releases against the revoked burn root; it needs no privileged role and neither the original prover nor the
  freeze authority need collude. Revocation therefore reopens fee assignment rather than preserving the original prover
  (`test_F1_residual_anUnrelatedProverCanReplaceAfterAnHonestRevocation`). A watcher (or the freeze authority) can also
  cancel the honest prover's live candidate, and an independent prover can backrun it with its own proof naming itself,
  of the same checkpoint or of a neighbouring tip on the same parent; its candidate's wait ends first and the fees go
  to it. The canceller and replacement prover need not be the same party: the original watcher-who-proves case
  (`test_F1_residual_aWatcherThatProvesCanCancelAndReplace`) and separate watcher and prover
  (`test_F1_residual_aWatcherCancelsAndAnIndependentProverBackruns`) are both pinned. Each replacement costs its prover
  a proof of its own (the record's took 1,436 s on a desktop CPU) and the witness, which is public; only a deployment's
  watchers and freeze authority can cancel, and the vault cannot tell such a cancellation or revocation from an honest
  one. Two reviews of the fix found it; a rule keeping a cancelled candidate's prover for the same new state was tried
  and reverted the same day, since a neighbouring tip gets around it and the entries it kept misled the relayer.

## 2a. The reviews of the integrated tree, 30 November 2026

Two independent reviews read the integrated tree (`9ee0aabd`): one of the monitor and the testnet watcher, one of the
relayer. Each finding below was checked against the code before it was fixed, each fix carries a test that fails with
the fix reverted (named in its commit), and two further review rounds read the monitor's fixes (their findings are
folded in under the finding they concern). Nothing was rejected; what is left is said under each.

### C-9 (High), monitor — one stuck cancellation held up the next candidate's

- **Finding (its H1).** A send waited for its receipt inside the poll (`--tx-timeout`, 180 s), candidate after
  candidate: with two wrong candidates due at the same deadline and the first cancellation underpriced or otherwise
  stuck, the second was decided only after that wait, past its deadline, and could finalise. A later poll's send of the
  same call took the next nonce and queued behind the stuck one; nothing replaced it; pages waited for the poll.
- **Fix.** On the plain path a cancellation, the pause and a revocation are signed by the monitor, kept in the state
  file, then sent (`chain::InFlight`: call, nonce, gas, both fee fields, every hash at that nonce); the poll goes on to
  the next candidate at once. Every poll looks for the receipts; a transaction whose send failed is sent again as it is
  at the next poll, one the node dropped a slot later; one the node holds unmined for 24 s at its fees, or refused for
  its price, is replaced at its own nonce (one refused for anything else, such as no funds, keeps its fees and is sent
  again as it is at the next poll, also while the node holds an older transaction of its nonce), both fee fields 12.5%
  higher
  (rounded up) or the node's estimate if higher, within `--max-fee-per-gas` (1,000 gwei; at the ceiling a critical
  `transaction-at-fee-ceiling` every hour, and one the node does not hold still sent again as it is). A new transaction
  takes a nonce above every one kept, and a record another key signed is dropped; a reverted one, or one whose nonce another transaction of the key took, is dropped and its duty
  decided again; the checkpoint pause, once wanted, is asked for at every poll until it is mined or the vault is
  paused, and a mined pause's own transaction is read again until `--reorg-margin` blocks deep (a lift by the freeze
  authority stays lifted). A failed look, resend or replacement is a
  critical `transaction-drive-failed` (once per duty, step and 5 minutes).
- **Review rounds.** The first found the record kept only after the node answered (a lost answer or a crash left the
  nonce stuck unseen), nonces handed twice, the pause asked for once, drive failures printed only; the second found an
  unknown transaction never priced again, a pause taken for good at its receipt, and a future send time (a clock set
  back) holding a duty. A fresh review then found the price raised at every refusal, even one for no funds, up to the
  ceiling, where nothing was sent again (a missed cancellation once the watcher was funded), a freeze authority's lift
  taken for a reorganisation, a late booking put on a later resubmission, and records not bound to their key; a review
  of those fixes found a failed lookup still taken for "the node holds it" (priced again to the ceiling, then never sent
  again) and more wordings of a price refusal. All fixed as above (a failed look is sent again as it is, never priced).
  A last review of those fixes found (Medium) a replacement refused for no funds while the node held the first priced
  again from the refused one every 24 s up to the ceiling and never sent (the earlier fix covered only a transaction the
  node does not hold): fixed, it keeps its fees and is sent again at the next poll
  (`a_held_transaction_whose_replacement_is_refused_for_no_funds_is_sent_again_not_priced_up` fails without it); and
  (Low) the failed look unpaged, then, once paged, sharing one page key with the sends, so that a failing look hid a
  send refused for no funds: fixed, step `look` of `transaction-drive-failed`, once per duty, step and 5 minutes
  (`a_send_refused_for_no_funds_keeps_its_fees_and_is_sent_again_at_the_ceiling` fails without either); its other Lows
  are left (below). The anvil rehearsal (`monitor/tests/anvil-e2e.sh`, S9: a watcher without gas money cancels at the
  poll after it is funded) then found a failed send waited a slot for its resend; after that fix it passed 50 of 50
  once, then missed the poll after funding when both fell in the same second (49 of 50, S9 failing); fixed by counting
  polls, not seconds (a failed send goes again at the next poll; `a_failed_send_is_sent_again_at_the_next_look` fails
  without it). The rehearsal passes 50 of 50 at 1b89e6c3, with the last review's fixes (and at a9e136f2 before
  them).
- **Tests** (`monitor/src/daemon/tests.rs`): `a_stuck_cancellation_does_not_hold_up_the_next_and_is_replaced_at_its_nonce`
  (with the old waiting send its pass does not end within its 10-second guard),
  `a_send_whose_answer_is_lost_is_kept_and_its_nonce_driven` (the stand-in checks the state file holds each
  transaction before it is sent), `a_transaction_the_node_never_keeps_is_priced_again`,
  `a_pause_that_does_not_land_is_asked_for_again` (through `poll()`, and a pause a reorganisation took away),
  `a_transaction_that_cannot_be_driven_is_alerted`, `a_failed_send_is_sent_again_at_the_next_look`,
  `a_send_refused_for_no_funds_keeps_its_fees_and_is_sent_again_at_the_ceiling`,
  `a_held_transaction_whose_replacement_is_refused_for_no_funds_is_sent_again_not_priced_up`,
  `a_cancellation_booked_late_is_not_put_on_a_later_resubmission`, `a_kept_transaction_of_another_key_is_dropped`.
- **Left.** Through Logos Core (`--send-via logos`) the module chooses the fees and the poll still waits for its
  receipt, at most `--tx-timeout`; no replacement there. A price refusal is recognised by its wording (the common
  clients'); one worded otherwise is sent again as it is, not priced again. A cancellation booked late and a
  resubmission in the same block are told apart by block only. From the last review's Lows: a monitor stopped
  uncleanly (killed, out of memory) in the poll of a failed send and started again at once sends it at its second poll,
  not its first (at most 12 s later); the look asks for the oldest hash first and fails at the first failed lookup,
  even when the node holds the newest, and while the look fails a held transaction below the base fee is sent again as
  it is ("already known") and not priced again, paged as step `look` every 5 minutes; a poll of 12 s or more can send a
  failed send again within that poll (the same bytes, paged twice).

### C-10 (High), testnet watcher — a critical alert reached no operator

- **Finding (its H2).** The deployed bridge watcher ran without `--alert-cmd`; its log and JSONL stayed on the host (the
  CloudWatch agent ships only the attestation monitor's log), `ferrata-status` read only the attestation monitor's
  status, and nothing alarmed on a dead watcher: a `cancel-failed` (a watcher out of gas money) or a stopped watcher
  could let a candidate's one-hour window run out unseen.
- **Fix.** `deploy/testnet/host/bin/ferrata-bridge-pager` is the unit's `--alert-cmd` for critical alerts: it publishes
  each line to the stack's alert topic (`aws sns publish`, bounded at 20 s under `--command-timeout` 30; anything but a
  delivered publish is kept and retried by the monitor); the host role may publish to that topic only. `ferrata-status`
  turns each critical line of the watcher's log from the last 15 minutes (`alert-undelivered` among them) into a
  critical status alarm, and the age of the watcher's state file into `BridgeWatcherHeartbeatAgeSeconds`, alarmed past
  10 minutes with missing data breaching (`BridgeWatcherHeartbeatAlarm`); the watcher's directory is 711 for that
  `stat`, its files stay 600.
- **Tests.** `deploy/testnet/tests/test_bridge_alerts.py` (11): the real monitor binary, on the unit's own command line
  against a stand-in vault (which answers the journal binding of C-12) and the deployed node view, raises
  `cancel-failed`, and the deployed pager publishes it and nothing else; a refused, hung or unconfigured publish is no
  delivery; a stopped watcher's heartbeat breaches the alarm.
- **Left (owner).** The stack update, the topic's ARN on the host, a live test page and the alarm's transitions; warnings
  are not paged. These tests run only where the monitor binary is given (`FERRATA_MONITOR_BIN`); no CI job runs them yet.
  The stand-in refuses the cancellation at its send, as a node without the account's gas money does.

### C-11 (High), monitor — a reorganisation that took a revocation away ended the fraud audit

- **Finding (its H3).** A wrong checkpoint finalised while the monitor was away; the freeze authority's monitor revoked
  it, marked the index `revoked` and took it out of the audit. A shallow reorganisation that dropped the revocation
  restored the wrong checkpoint, and the finalisation read again was skipped because the index had an outcome: no alert,
  no second revocation. The same append-only outcome survived a reorganisation that replaced the `CheckpointFinalized`
  event at an index.
- **Fix.** Every revocation (this monitor's, one in the logs, one read from the vault, dated after the poll's head) is
  read again at every poll's pinned block until it is `--reorg-margin` blocks deep (`Store::revoked_at`); one no
  longer there sends the checkpoint back to its audit (`finalized-wrong` raised again, a freeze authority revokes again)
  with a critical `revocation-undone`; a failed re-read is a critical `revocation-recheck-failed`. An outcome belongs to
  the event it was reached for (`Store::finalized_by`): another `CheckpointFinalized` at the index is audited afresh,
  with a warning `finalization-replaced`.
- **Tests.** `a_revocation_a_reorganisation_takes_away_sends_the_checkpoint_back_to_its_audit`,
  `a_poll_reads_a_revocation_again_and_pages_a_failed_read`, `a_finalization_replaced_at_its_index_is_audited_again`.
- **Left.** A reorganisation deeper than `--reorg-margin` (64 blocks) is not followed. A state file written before this
  change holds no finalisation events: a revocation undone there is alerted with that said, and cannot be audited again
  by the monitor (the freeze authority checks it by hand).

### C-12 (Medium), monitor — the stored journal digest is compared; a replacement at the same log position is new

- **Finding (its M1; the residual of C-2).** `candidates(newState)` returns the journal digest the vault stored and the
  monitor dropped it: a candidate was judged on its event's fields whether or not they were the stored candidate's (the
  deployed node adapter gives no `states`, so nothing else bound them). Deduplication compared six hand-picked fields, so
  a replacement at the same block and log index that changed only `burnCount`, `importedLeafCount` or `sunset` was
  taken for the submission already applied.
- **Fix.** The monitor reads the vault's `lezConfigId`, `nMin` and `tMin` (at every poll until read) and decides a
  candidate only when its event's journal hashes to the stored digest: FerrataVault's 17 words or FerrataVaultV040's 18
  with the stored prover, as the relayer's `candidate_digest_matches`. Otherwise a critical `journal-mismatch`, no
  verdict, and the logs from the submission are read again (once per stored digest; a candidate that reads stale becomes
  Stale first). While the binding cannot be read, candidates are judged
  unchecked and a critical `journal-digest-unchecked` is raised every 5 minutes. Deduplication compares every journal
  field (only the timing the vault's own read refreshes is left out).
- **Tests.** `a_stored_digest_that_is_not_the_events_journal_is_never_passed`,
  `a_replacement_at_the_same_log_position_with_other_journal_fields_is_tracked_anew`.
- **Left.** A mismatch is not a cancellation: as with `blind`, the operator acts on the critical alert if the logs read
  again do not explain it.

### C-13 (Medium), testnet watcher — the node view could serve an orphaned or guessed final tier

- **Finding (its M2).** `ferrata-bridge-nodeview` cached final blocks' hashes and never read them again: a cached height
  ended its search with its old hash, and with no final block among the 300 below the head the cache's top was taken as
  final, even above the head. After a reorganised final tier, or a sequencer restored onto another history, a forged
  candidate naming the orphaned tip could pass.
- **Fix.** The cache is bound to T0 as `identity.json` names it (id and hash, checked on the chain at every call) and
  holds a hash chain from T0; the newest final block is found on the chain (by bisection in a finality outage), cached
  blocks above it are dropped, the newest cached block is read again and the cache cut where hashes changed. What cannot
  be established exits 1: the monitor counts the node unreadable and a pending candidate's verdict is `blind`.
- **Tests.** `deploy/testnet/tests/test_bridge_nodeview.py` (6): forked final blocks under the cache, a head below
  cached heights, a 350-block finality outage, another history at T0, a rebuild past the call's budget.
- **Left.** The view lists every final block since T0 (about 80 bytes each) and the monitor kills a node command past
  16 MiB of output, which a chain reaches about 24 days of blocks after T0; from then on the watcher would be blind
  (not new; it needs a design decision, as dropping old blocks would raise false `finalized-wrong` alerts).

### C-14 (Medium), attestation monitor — commands unbounded and given the whole environment

- **Finding (the monitor review's M3).** `attest-monitor` waited for its alert command with no deadline (a freeze hook
  that never exited stopped every later poll, status write and alert), ran a `cmd:` state source with no deadline or
  output bound, gave both its whole environment, and asked its beacon providers one after another with each request's
  full timeout and unbounded answers.
- **Fix.** A copy of the watchers' monitor's bounded runner (`monitor/attest/src/child.rs`: own process group,
  whole-command deadline, both pipes drained and capped, the group killed) with an explicit environment (PATH and the
  like, plus `--pass-env NAME`); `--alert-cmd-timeout` (30 s); `--poll-budget` (120 s) over the instance's read and
  every provider request, the providers asked at once, answers capped at 4 MiB; the record and the status file written
  before a poll's first hook.
- **Tests.** `a_hanging_freeze_hook_is_killed_at_its_deadline_and_finds_the_finding_on_disk`,
  `a_noisy_state_command_is_killed_past_its_output_bound`,
  `the_alert_command_and_the_state_command_get_no_inherited_variable`, `hanging_providers_cost_a_poll_at_most_its_budget`.
- **Left.** A poll's alert commands still run one after another, each within its own deadline (a hook that hangs costs
  its deadline per undelivered alert at every poll); a descendant that outlives the hook's shell is not bounded; a
  `file:` source's read has no deadline (a FIFO or a hung network path would hold the poll); a hook that needs a variable
  must now be given it with `--pass-env`.

### C-15 (Medium), attestation monitor — another root at a recorded slot erased an unresolved divergence

- **Finding (its M4).** The record of the headers an instance had shown was kept by slot alone: when the instance showed
  another finalized header at a slot on record (a LEZ reorganisation, a restored sequencer, a forger's doing), the new
  entry replaced the old one, and a healthy later header cleared the earlier header's `instance-diverged` (a `recovered`
  alert) with no confirmation of that header, after consumers may have acted on it.
- **Fix.** The record is kept by slot and root; the earlier header keeps its verdict, is judged again and clears only by
  its own settled confirmation; the later one raises `instance-conflict` (critical) for as long as both are on record; a
  state file written before reads unchanged.
- **Test.** `another_header_at_a_diverged_slot_keeps_its_divergence_and_raises_a_conflict_across_a_restart`.
- **Left.** These alarms clear only when the operator removes the entry from the state file (with the daemon stopped).
  A fresh review found a state file that does not parse (a rollback to a binary before this record, a hand edit) was read
  as empty and its fraud records lost unsaid: it is now moved aside (bytes that are not UTF-8 included) and a critical
  `state-unreadable` names where, raised with every poll's alerts and so in the status file, and at every start while a
  file moved aside is there, until the operator removes it (`a_state_file_that_does_not_parse_is_kept_and_said`).

### C-16 (Medium), attestation monitor — an unreadable instance left a healthy, stale status and lag

- **Finding (its M5).** The status file was written only after a poll that read the instance, so an instance whose
  account disappeared or whose state stopped decoding left the last healthy assessment in place, and the host's
  `ferrata-status` kept sending its low lag (holding `AttestationLagAlarm` off) with no alarm for a stale or unreadable
  status.
- **Fix.** Every poll rewrites the status file before any alert command (`status: unreadable` with an error class, no
  lag, `last_success_s` carried across restarts, the record's fraud alarms still listed); `ferrata-status` raises a
  critical alarm, counted in `AlarmsCritical`, for a status that is missing, older than `FERRATA_MONITOR_MAX_AGE_S`
  (900 s) or unreadable for longer, and sends the lag only from a fresh healthy status.
- **Tests.** `an_unreadable_instance_rewrites_the_status_file_as_unhealthy_and_keeps_its_fraud_records`;
  `deploy/testnet/tests/test_status_attest.py` (8, now in CI).
- **Left.** The host needs the new `attest-monitor` and `ferrata-status`; a missing status file is now critical. The
  unhealthy status carries the read's error text, which the status page publishes: a `lez:` URL or `cmd:` command line
  holding a credential would be shown (the deployed one is a loopback URL). Any `instance-diverged` already in the live
  state file pages at once once the new `ferrata-status` counts it (look at it before deploying).

### C-17 (Low), testnet watcher — the keyed RPC URL was world-readable and on the watcher's command line

- **Finding (its L1).** `ferrata-bridge-start` wrote `/etc/ferrata/bridge.env`, which holds the Ethereum RPC URL (often
  with a provider's key in its path), mode 644, and the watcher's unit passed the URL as `--rpc`, visible in
  `/proc/<pid>/cmdline`.
- **Fix.** The file is written new, root's, mode 600 (every reader is systemd or runs as root), and carries the URL as
  `MONITOR_RPC_URL` too; the unit no longer passes `--rpc`. A fresh review found the new unit would not start over a
  `bridge.env` written before (no `MONITOR_RPC_URL`): `install-bridge.sh` now runs `ferrata-bridge-env-migrate` before it
  installs the units (the line added from `FERRATA_ETH_RPC`, the file made root's 600; `test_bridge_start.py`
  `EnvMigrate`).
- **Tests.** `deploy/testnet/tests/test_bridge_start.py` (+2): the file's mode after a run that found it 644, the unit's
  expanded command line, and the real monitor's `/proc` command line hold no part of a sentinel URL.

### C-18 (Medium), relayer — a reorganisation stranded a release booked at its first receipt

- **Finding (the relayer review's M1; C-7's open part).** A job was booked at its transaction's first receipt (plain and
  Logos sends, replacements, resends, recoveries), so a reorganisation that removed a release left `nullifierUsed`
  false with its job in `done/` and its record gone.
- **Fix.** `--confirmations` (3 blocks, its own counted; 1 on a local anvil, whose automine mines no block without a
  transaction): a receipt is taken only that deep, the receipt and its block's hash read again each poll; a mined
  record is booked, a nonce counted as spent and the vault's effect read only at that depth (`inflight-confirming` until
  then, nothing else sent); a receipt that disappears keeps the record, which is then resolved as before (pending, lost
  and sent again at its nonce, or its effect found).
- **Test.** `relayerd::tests::a_release_is_booked_only_once_deep_and_one_reorganised_away_is_sent_again` (real anvil,
  `anvil_reorg`).
- **Left.** A reorganisation deeper than `--confirmations` after the booking.
- **Reviews of the fix.** A job older than `--max-job-age` whose transaction was out and not yet deep was moved to
  `refused/` and its record cleared (never booked, or never sent again after a reorganisation): such a job now stays in
  the inbox while its record stands (`an_aged_job_whose_transaction_is_out_keeps_its_record_and_its_place`). One failed
  client-version probe chose 3 confirmations on anvil, where the first release then waited for good: the client's answer
  decides, retried, and chain id 31337 only when none comes; a non-anvil client gets 3 whatever its chain id
  (`the_confirmations_default_is_one_on_anvil_whatever_its_probe_does`). An aged job whose send was refused outright (no
  funds) now waits with its record, as a younger one does, rather than being refused at once.

### C-19 (Medium), relayer — the fee ceiling and profitability did not bind Logos-signed transactions

- **Finding (its M2; C-3's open part).** On `--send-via logos` the request to `tx_sender_module` carried no fee fields:
  the module priced and signed them itself, past `--max-fee-per-gas` and the profitability check.
- **Fix.** The request names `maxFeePerGas` and `maxPriorityFeePerGas`, the values the profitability check priced (the
  former within `--max-fee-per-gas`); `tx_sender_module` f1754c3 hands them to `fee_module` as the caller's own, signs
  at them, and with a pinned nonce refuses rather than raises them past a pending transaction's; a release sent again
  through the module at its nonce names its fields priced again.
- **Test.** `relayerd::tests::the_logos_route_asks_the_module_to_sign_the_priced_fee_fields`.
- **Review of the fix.** The module refuses a pinned resend that names no more than 10% above its own pending request at
  that nonce: priced again only, a release lost while fees were flat was refused at every round, every later duty behind
  it. The record keeps the fields last named (saved before the module is asked, put back when it did not take the
  request), and a pinned resend names at least
  12.5% above them; where the ceiling leaves less, it waits, said (`inflight-resend-at-ceiling`), and a bump above the
  price the profitability check used is said as a loss (`inflight-resend-at-a-loss`). A record from before the fields
  were kept is sent again at the price only.
- **Left.** The binding rests on `fee_module` taking the caller's fields as its `custom` source; the relayer does not read
  the signed fields back after the broadcast; no deployed unit uses `--send-via logos`.

### C-20 (Medium), relayer — a late credit of an abandoned gas drop marked the next drop paid

- **Finding (its M3).** A credit of a gas drop given up, landing after the next drop's credit was sent on the same
  recorded state of the drop account, moved the account's nonce as the next drop's own credit would: the next drop was
  booked applied, though its own credit never applied.
- **Fix.** A drop records every credit transaction it sends, and a move of the drop account is settled from the
  credits' own transactions (the sequencer's `getTransaction` and the block's reverted list): this drop's credit,
  booked applied; a late credit of a drop given up on the same state, booked to that drop, and the next drop sent again
  on the new state; no transaction explains it, nothing booked (`gas-drop-unattributed`, given up only past
  `--max-job-age`).
- **Test.** `relayer::tests::a_late_credit_of_a_drop_given_up_is_not_booked_to_the_next_drop`.
- **Left.** A credit whose send's answer was lost is attributed by elimination only; not run against a live sequencer.
  A drop whose job left the inbox before its credit applied is still settled from the account's nonce when a later job
  finds it (an accounting record only; no drop is paid twice).

### C-21 (Medium), relayer — an endpoint that never answers halted every duty

- **Finding (its M4).** The providers had no request timeout, and the receipt wait and the start-up read their clocks
  only after each request came back: an endpoint that accepted a request and never answered held the single-flight
  daemon for good, `--receipt-timeout` and `--startup-wait` notwithstanding.
- **Fix.** Every request of the plain and signing providers fails after `--rpc-timeout` (30 s; 30 s for the other
  tools' providers), as a transport failure retried as any other; the receipt wait is bounded as a whole by
  `--receipt-timeout` and the start-up, an attempt in progress included, by `--startup-wait`; the record stays in
  flight.
- **Tests.** `a_request_to_a_silent_endpoint_fails_by_the_rpc_timeout`,
  `a_receipt_request_never_answered_holds_no_round_and_keeps_the_record`,
  `a_silent_endpoint_does_not_hold_the_start_past_the_startup_wait`.
- **Review of the fix.** The recovery's look for a finalisation event was one `eth_getLogs` from the record's block to
  the head, which after a long outage exceeded an endpoint's range limit or `--rpc-timeout` at every round: it reads
  10,000 blocks at a time (`a_finalisation_is_looked_for_in_bounded_ranges`).
- **Left.** A sequencer that never answers is bounded by its client's own 60 s; a `--wrap-command` prover that never
  ends is not bounded.

### C-22 (Low), relayer — real-node suites passed as no-ops

- **Finding (its L1).** The replacement test returned green without anvil, and the crash and Sepolia-fork suites
  returned green unless their variables were set.
- **Fix.** A real-node unit test whose anvil does not start fails with what to do, unless `FERRATA_SKIP_ANVIL_TESTS=1`
  asks for the skip (said on standard error); the crash and fork suites are `#[ignore]`d with a reason, their wrappers
  run them with `--ignored`, and run without their variable they fail. CI installs Foundry before `--lib relayer`.
- **Test.** `relayerd::tests::a_missing_anvil_fails_the_real_node_tests_unless_they_are_skipped_explicitly`.
- **Left.** The crash and fork suites run only on the build box. The test checks the helper that decides between failing
  and skipping, not the anvil start itself.

## 3. Not fixed, for the fee rewrite (ADR 0048, `f13-lez`)

Read on `f13-lez` at `26cec72e`: none is changed there; the checkpoint fee is still credited to the prover the
candidate recorded (`FerrataRegistry.releaseFeesAndPayouts`).

- **F-1 (Low).** `submitCandidate` binds no sender and refuses only a live candidate (`FerrataVault.sol:764`). After
  `cancelCandidate` (a watcher or the freeze authority), `revokeFrom` (the freeze authority) or a candidate gone
  stale, the seal is public in the original transaction's calldata and anyone can resubmit the same candidate and
  become its `prover`, credited the checkpoint fee of every release against that root. For a watcher it is
  deterministic: cancel and resubmit in one bundle. Confirmed with a throwaway test, not committed because it asserts
  the defect (a watcher cancels the prover's rule (B) candidate, resubmits its seal, and after one release its `owed`
  is the checkpoint fee and the prover's 0). Impact: checkpoint fees (each at most 1% of a release) go to someone
  else, and watchers gain a motive to cancel. The known open item (copying a pending submission from the mempool,
  `vault/README.md`) needs a mempool; this needs none. Fix: the prover's address in the checkpoint journal (a new
  checkpoint program); a vault-only stopgap is a write-once `firstProver[digest]` set at the first verified submission.
  **Open at the merge of 27 November 2026** (ADR 0048's vault, `f13-lez`, does not change it): the stopgap needs a
  storage slot and code the vault has no room for (24,567 bytes after the merge, 9 under EIP-170; it would first move
  code into `FerrataRegistry`), and the real fix is a new checkpoint program. Severity stays Low: only checkpoint fees
  (each at most 1% of a release, set per token) move to the wrong party; no escrow, release or refund is affected.
  **29 November 2026: fixed on the LEZ v0.4.0 path** (section 2: new checkpoint programs and `FerrataVaultV040`); open
  on rc3, whose vault and programs are unchanged.
- **F-2 (Info).** A prover that submits through a public router (Multicall3's `aggregate`) makes the router the prover;
  anyone can then claim its fees through the router. Document: submit from one's own account. On the LEZ v0.4.0 path
  (`FerrataVaultV040`) the proof names the payee, so a router is only the gas payer.
- **F-3 (known).** Outbound fees are those in force at release (review L-2, not fixed by design).

## 4. Not fixed, documented

- **C-2 (Medium), monitor.** `monitor/src/daemon.rs:267-281`: one unpinned `candidates()` or `finalState()` read marks a
  candidate Gone or Stale for good, and only Pending candidates are read again; the log fields other than
  `submittedAt` and `deltaAtSubmit` are not checked against the vault's stored `journalDigest` (the relayer does,
  `relayer.rs:365-372`); one `eth_getLogs` answer moves the cursor. Behind a load-balanced RPC with a lagging backend,
  or a node that answers logs short, a wrong candidate is missed with no alert. Fix: pin each poll's reads to its
  block, re-check Gone and Stale until the deadline, compare the journal digest, rescan a sliding window. Not done
  tonight: a change of the daemon's state machine and its anvil rehearsal. **29 November 2026: fixed for these reads:**
  `candidates()` and `finalState()` share a pinned block, Gone/Stale needs three consecutive passes and is rechecked
  through the challenge window, and same-block contradictions alert; `monitor/src/daemon/tests.rs` tests all three.
  **Then (a second reviewer's M-1 on that fix): a sliding log window.** Discovery still took one `eth_getLogs` answer
  as complete and moved the cursor past it, and rewound only on a restart: a submission one answer left out (a lagging
  or load-balanced RPC), or one in a block a reorganisation replaced, was never tracked, alerted or cancelled. Every
  poll now reads the last `--reorg-margin` blocks (64) before its cursor again; what it reads again is applied once (a
  submission keeps its log position: the same one is not applied twice, a state's earlier submission read again does
  not replace its later one, and a cancellation or finalisation from before the tracked submission does not end it).
  Tests: `daemon::tests::a_submission_one_log_answer_left_out_is_found_at_the_next_poll` (`poll()` over a stand-in
  vault whose first `eth_getLogs` answer leaves the submission out) and
  `an_event_read_again_does_not_reset_or_end_a_later_submission`; each fails with its part reverted. An entry from a
  state file written before positions were kept, once cancelled or gone, is tracked again by a submission of the same
  seal rather than taking it for its own (`a_resubmission_after_an_upgrade_is_tracked_again`; a second review of these
  fixes). A candidate this monitor cancels is read again too, from its cancellation's block on, through the challenge
  window: a reorganisation that takes the cancellation away brings it back to Pending at once, with a critical
  `cancellation-undone`, and it is decided again (cancelled again if its verdict is still a cancel; one that reads stale
  becomes Stale after three passes, without that alert). Cancellations recorded before this change carry no block and
  are not read again (before, `CancelledByUs` was never read again and the candidate could finalise; an independent
  review's H-1;
  `a_cancellation_taken_away_by_a_reorg_is_seen_and_the_candidate_decided_again`). The journal-digest comparison was
  added on 30 November 2026 (C-12, section 2a). Still open here: agreement of several RPCs (one RPC that lies
  consistently is a trust assumption, not something more reads authenticate) and the anvil rehearsal.
- **V-1 (Low), vault.** The release floor holds against the admin's caps, not its registrations: a token the admin
  registers with a large `unitWeight` and releases itself consumes the shared global bucket, the floor included
  (`FerrataRegistry.sol:68`, `:448`; `FerrataVault.sol:1486-1497`). Needs a malicious admin and its own token on LEZ.
  Fix needs a design decision (per-token reservations of the floor, or a weight bound against it); written into
  `vault/README.md`'s note on the floor.
- **C-6 (Low), `vault/script/admin.sh`; fixed.** No code check before an action: the
  dry run is a `cast call`, which an address without code answers with nothing, printed "OK (no return value)", and
  `--send` reported success. Fixed earlier: `run_action` refuses an address without code before the dry run; the anvil
  scenario's case exits 0 on `50b396a8` and 1 on the first fix. Fixed now: `--chain-id` (or `FERRATA_CHAIN_ID`) is
  required and checked both before the dry run and immediately before `cast send`; `--password` was removed (no runbook
  used it), leaving `--password-file`, including `/dev/stdin`; global-cap arguments and status are raw integer value
  units, with no ETH conversion. `vault/script/test-admin-security.sh` checks all four behaviours with a mocked `cast`,
  including an endpoint changed between rehearsal and send.
- **C-7 (Low), relayer; plain-path replacement fixed.** A stuck transaction stalled every duty (no replacement by
  fee); a job is booked at its first receipt, so a reorg can leave a nonce gap; a mined revert is final even when
  transient. Fixed now: after `--replace-after` (180 s by default), a still-known plain transaction is broadcast again
  with its identical from, to, nonce and calldata and both EIP-1559 fees raised by 12.5%. `--max-fee-per-gas` bounds
  replacement (100 gwei by default), and since C-3's second review every plain send too. Logos Core owns fees on its route, which is unchanged.
  `relayerd::tests::pending_transaction_is_replaced_only_after_its_timeout_and_below_the_cap` drives a held anvil
  transaction through the young, over-ceiling and replaced states and checks both fees, nonce and calldata. The
  first-receipt/reorg concern was fixed on 30 November 2026 (C-18: booked at `--confirmations` depth); a mined revert
  is still final. A second reviewer's L-1: the bump was `old * 9 / 8`
  floored (9 became 10, 10 became 11), which a node requiring 12.5% refuses every round; it is now
  `old + ceil(old / 8)`, checked (`replacement_fees_never_round_below_twelve_and_a_half_percent`).
- **C-8 (Low); fixed.** The monitor and `admin.sh` took no chain id, the CLI and relayer optionally; state directories
  were not tied to a chain. Fixed now: every Ethereum-using CLI invocation and each daemon requires the expected id in
  configuration, verifies it at start, and immediately repeats `eth_chainId` before a signing/send route. The monitor's
  integration is `monitor/tests/chain_id.rs`; the relayer replacement and admin suites exercise their guards too. State
  directories were not tied to a chain by that change (L-2 below). A second reviewer's M-1: the signing providers took the chain id they
  sign with from the RPC (alloy's chain-id filler, which keeps its first answer), not from the pin. Fixed for the
  relayer (plain, replacement and lost-transaction sends) and `ferrata` (`eth::send`, the journaled deposit): each
  request carries the pinned id; `relayerd::tests::relayerd_signs_with_the_pinned_chain_id_not_a_later_answer` and
  `eth_send_signs_with_the_pinned_chain_id` decode the signed bytes of sends whose later `eth_chainId` answers name
  another chain, and fail without the fix. A second reviewer's L-2: a state directory written under one pin could be
  reused under another, its in-flight record and nonce fence then resent there. The relayer now binds its `--state`
  to the chain id, vault and account in `identity.json` and refuses any other at start, before any Ethereum read
  (`a_state_directory_of_another_chain_vault_or_relayer_is_refused_at_start`; a gas-drop-only relayer, which sends
  nothing on Ethereum, is not bound). The binding is written only by a daemon that has passed its start-up reads of the
  chain and the vault and holds the directory's lock, so a first start with a mistyped pin binds nothing (a second
  review of these fixes). A directory from before the binding that holds a transaction in flight is refused until the
  operator starts it once with `--adopt-state` (the record's chain is not known; a second worker's review). A third: seqnet-chain's stand-in prover sent two transactions outside
  `eth::send`; they now go through it. The monitor's sends name the pinned id too
  (`chain::tests::every_signed_transaction_carries_the_pinned_chain_id`), and `admin.sh` gives `cast send` `--chain`.
- **V-2 (Info).** The registered `decimals` is never compared with the token's `decimals()`; the test base registers
  6-decimal USDC and USDT as 18 and every suite accepts it. Amounts are unaffected (the CLI reads `decimals()`), but
  the write-once registry entry LEZ attests carries a wrong value. Not fixed: it changes every registration fixture
  and the registry vectors the LEZ side shares, which the fee rewrite also changes.
- **V-3 (Info).** A release whose recipient or relayer is the vault (or the token) is accepted and its payout strands:
  ETH in `owed[vault]`, an ERC-20 as surplus. The journal binds the recipient, so only the burn-note builders can
  refuse it.
- **V-4 (Info).** While an issuer pauses a token or blocklists a payee, a relayed release completes with the payout
  credited to `owed`, which only the payee can claim, by a funded transaction of its own. A `claimOwedFor(payee)` that
  pays only the payee would let a relayer finish delivery; no room under EIP-170 tonight.
- **V-5 (Info).** A token that rebases down, or charges its transfer fee to the sender on top, leaves the books above the
  balance silently; the last payees get `owed` credits that cannot be paid. Rebasing tokens are unsupported
  (`vault/README.md`). A monitor alert on `balanceOf < escrowed + totalOwed` would show it.
- **V-6 (Info).** Payouts forward all gas (`_trySendEth`, OpenZeppelin's `trySafeTransfer`); with C-3 this is the
  relayer's cost, not the vault's.
- **Clients, info.** The relayer re-scans all logs from `--from-block` every round; the monitor fails open when blind;
  `deploy-testnet.sh` writes the RPC URL, which may hold an API key, into a tracked log path; the CLI and monitor send
  with alloy's unpadded estimate; an ERC-20 deposit has no maximum if a fee change comes into force while it is
  pending (review I-3, known).

## 5. Security #9, LEZ's receipt check, and what the Ethereum side shows

Not a finding of this review but its third task: [`lez-receipt-unsound.md`](lez-receipt-unsound.md) writes, position
by position, what happens if LEZ's check of private-transaction receipts is unsound, and why no failsafe meets
Security #9 there; `vault/test/LezReceiptUnsound.t.sol` (9 tests) shows the Ethereum side. Reading the LEZ bridge
program for it found one more reach of that premise, now in [`../trust.md`](../trust.md) §5: `config(cid)` authorizes
the role messages (`Sunset`, `Freeze`, `SetCap`, …) by the sender actor, which a replayed call can name.

## 6. Checked and found sound

- **Journals and verifier.** The 17-word checkpoint journal and the 11-word release journal bind the domain, the chain
  id read at call time, the vault and the configuration; every word of both, flipped alone, is refused by RISC Zero's
  verifier 3.1.0 on the real seals of two LEZ v0.4.0-rc3 runs (`vault/test/real/Rc3JournalWords.t.sol`, four tests on
  each). Image ids immutable and distinct; rules kept apart by image and entry point; Groth16 malleability irrelevant (nothing is keyed
  on a seal); the selectors 0x73c457ba and 0xe71e6620 re-derived from the verifying keys (`verify r8-risc0-selectors`).
- **Replay and roots.** Nullifiers global, set before any external call, never cleared; burn roots accepted only by a
  finalisation, re-pointed after a revocation; a candidate live only in its epoch (review L-1 holds: the epoch strictly
  increases).
- **Accounting.** `escrowed` and `totalOwed` against custody; checks, effects, then payouts; failed payouts credited;
  no zero-amount transfer; refunds pay the leaf's depositor; the earlier fixes M-1, M-2, L-1, L-3 and I-7 re-checked.
- **Tokens.** Fee-on-transfer refused at deposit (exact delta); no-return tokens through SafeERC20; returns-false
  credited; ERC-777 sender hooks: S-1; no ERC-1820 registration, so ERC-777 `send` to the vault reverts; ERC-677 and
  ERC-1363 callbacks hit `fallback`.
- **Access control.** Every state change is the admin's, the freeze authority's, a watcher's or deliberately anyone's;
  no admin path moves escrow; roles distinct at all three entry points; timelocks as specified.
- **Precision.** Multiplication before division; value units never round to zero; floor and ceilings round the strict
  way; no overflow at the registry's bounds.
- **Deployment.** Chain allowlist; anvil accounts refused off anvil; the Groth16 verifier's code checked; the stop
  renounced before registration; the library's code checked.
- **Clients.** The CLI's deposit journal and same-nonce resend; the relayer's job checks, pinned reads and in-flight
  journal; the monitor's simulation before sending and its deadline including (t − 1) turns.

## 7. The three searches (testing skill)

- **Fuzz** over owner-settable value math: caps, fees and delays (`Caps.t.sol`, `Fees.t.sol`, `ReleaseDelay.t.sol`,
  `Admin.t.sol`, `Roles.t.sol`, `Merkle.t.sol`, `bound()` throughout).
- **Invariant** tying accounting to custody: `VaultInvariants` (256 × 100, both rules), `BrokenVerifierInvariants`, and
  since this review `EntitlementInvariants` (later activity only delays an outstanding release, owed balance or refund:
  4 invariants, 128 × 64; the handler's calls do not revert, and the checks count failures in ghost counters, so a
  revert-free run is not coverage by itself; mutations of `_checkRelease` make it fail: two run by its author,
  refusing a delisted token and accepting only the newest root, and one by this review, refusing releases once the
  tree holds more than ten leaves, under which the release invariant failed while the file's unit tests passed).
- **Fork** against the real deployment: the Sepolia-fork suites of row 231 (RISC Zero's real verifier and stop) and the
  real-seal suites. Not run tonight: a fork against real USDC and USDT (pause, blocklist), and Slither or Aderyn (not
  installed on this machine; their last runs are EVIDENCE rows 35 and 54).

## 8. Reproducing

```bash
just security-review       # every vault suite below, the verifier check on anvil, the R.8 checks and their tamper tests
cd vault && forge test --match-path 'test/{InternalReview,LezReceiptUnsound,DeployDefaults,DeployVaultChecks,VerifierCode}.t.sol'
cd vault && forge test --match-path 'test/{real/Rc3JournalWords,invariant/EntitlementInvariants}.t.sol'
bash vault/script/test-check-verifier-local.sh                    # anvil
bash vault/script/test-admin.sh                                   # anvil; C-6
cd monitor && cargo test --locked --test nonce --test chain_id --test child_env --test command_timeout  # nonce/chain_id: anvil
bash vault/script/test-deploy-network.sh                              # C-5, no network
bash scripts/test_pubnet_reuse.sh                                     # C-5, loopback stand-ins only
bash deploy/testnet/tests/test_bridge_keys.sh                        # C-4 host setup, throwaway key only
python3 -I deploy/testnet/tests/test_units.py
cd cli && cargo test --locked --lib relayerd::tests  # anvil; C-7
bash vault/script/test-admin-security.sh                        # mocked cast; C-6 and C-8
python3 -I scripts/verify.py r8-risc0-selectors r8-phase-split && python3 -I scripts/test_verify_sec.py
```
