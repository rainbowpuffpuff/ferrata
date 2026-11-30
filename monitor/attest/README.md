# `attest-monitor`: the attestation side's monitor

**Prototype, unaudited.** RFP-021 S.7 (how to detect that an instance has stalled) and VS.4 (what a consumer can do
about a captured sync committee); the design's `monitor` duties of `docs/design/attestation.md` §3.6, §8 and §11.3.
The watchers' `monitor` of the bridge's return leg is the other program in [`../`](../README.md).

It watches one instance of the attestation program on LEZ and compares what the instance holds with what several
beacon providers report. The program cannot see any of this; the monitor is how an operator or a consumer does.

| Alert | Level | When |
|---|---|---|
| `instance-diverged` | critical | The instance's finalized header is not the canonical block at its slot by the account of at least `--diverge-at` providers (default 1: any provider), whatever the others report: they hold another canonical block at the slot (final for them or not yet), or no block at a slot they have finalized. This is what a captured or colluding sync committee leaves (a forged handoff or finality the program accepts on the signature alone, `docs/trust.md` §2). **Wire it to the consumer's freeze authority** (`--alert-cmd`, `--alert-cmd-level critical`), and size caps to what passes before the freeze. A provider that reports the instance's root does not cancel the alarm: it may collude with the forger (the alert names it under `agreeing`). So by default one provider can raise it (a false freeze costs a pause; a missed one, what the caps let through); with `--diverge-at 2` and three or more providers, one provider can neither raise it nor hide it. The exact rule, with the next alarm: [below](#the-rule). |
| `instance-ahead` | critical | The instance claims a finality the chain cannot have, or that no provider has: `why: too-new`, its finalized header is younger, by the chain's clock, than the chain's finality delay (two epochs, 768 s on Ethereum), which no honest instance can hold, whatever the providers say; `why: ahead-of-providers`, no provider that answers has finalized the header's slot or holds the header there although it is older than the finality delay plus `--ahead-grace` (default 60 s): the instance is not on their chain, or every provider lags. **Wire it to the freeze authority too.** |
| `instance-conflict` | critical | The instance showed another finalized header at a slot where it had shown one. The program never replaces a finalized header at its slot, so its history changed under the monitor (a LEZ reorg, a sequencer restored onto another history, or a forger's doing): at most one of the two is the canonical block there, and what consumed the earlier one may have acted on it. Both stay on record, each judged and raised on its own: a healthy later header does not clear the earlier one's `instance-diverged`. Raised (one alert per later header, naming the earlier ones under `earlier_roots`) for as long as both are on record. **Wire it to the freeze authority too.** |
| `providers-disagree` | warn | Fewer than `--diverge-at` providers disagree while others agree (only with `--diverge-at` 2 or more): no verdict yet; page on it. |
| `instance-unconfirmed` | warn | Too few usable answers to confirm the header. |
| `instance-stalled` | warn | The instance's finalized header lags the providers' finalized header (their median: with three or more providers one provider can neither raise nor hide it; with two the lower counts, so either can hide a stall) by more than `--stall-after` (default 15,300 s: two missed sessions of a two-hour cadence, plus finality). Updates are outstanding; anyone may submit them, and the instance resumes (R.7). Nobody is obliged to. |
| `ws-half` | critical | By the chain's clock, the finalized header is past half its weak-subjectivity period (`Config::ws_end_slot`): submit the outstanding updates now. |
| `ws-expired` | critical | Past the period: the program refuses every update; the instance must be replaced by a fresh one (F.10) and consumers must migrate. |
| `provider-unavailable`, `provider-wrong-chain`, `provider-behind` | warn | A provider gave no usable answer (its finalized slot included), answers for another chain (its genesis is not the instance's), or has not finalized the instance's slot (behind or syncing). The first two are never counted. One behind the slot is counted only when it already holds another canonical block there (a disagreement): its 404 there may be a block it has not seen, and its agreement is not final, so neither counts. A provider past the slot that no longer serves it (pruned history, or a node checkpoint-synced after the slot that has not backfilled) answers 404 like an empty slot and counts as disagreeing; the alert names it. |
| `recheck-backlog` | warn | More earlier headers are due to be judged again than the 8 a poll judges (`due`, `newly_judgeable`, `per_poll`, `polls`): every one is judged within ⌈due / 8⌉ polls, the newly judgeable first. |
| `instance-inactive`, `instance-unreadable` | warn | The instance's committee is not adopted yet; its state could not be read (`error_class`: `source`, the sequencer, command or file gave nothing; `absent`, no instance at its account; `decode`, the state or its store does not decode, or is another instance). The status file then says so. |
| `recovered`, `started`, `stopped` | info | An alert cleared; the daemon's start and clean stop. |

```sh
cd monitor/attest && cargo build --release --locked          # Rust 1.93; HTTP through curl
# one assessment (JSON on stdout; exit 0 healthy, 10 a warning, 20 a critical alert, 1 an error)
attest-monitor check --state lez:http://127.0.0.1:3040 --program 0x<program account> --instance 0x<instance id> \
  --provider lodestar=https://<beacon> --provider nimbus=https://<beacon> --provider publicnode=https://<beacon>
# the daemon: every --interval seconds; alerts on change, repeated every --repeat while they hold; SIGTERM stops it
attest-monitor watch --state lez:http://127.0.0.1:3040 --program 0x... --instance 0x... --provider ... \
  --interval 300 --alert-log alerts.jsonl --alert-cmd 'my-freeze-tool' --alert-cmd-level critical \
  --status-file status.json --state-file seen.json
```

- `--state`: `lez:URL` (a LEZ v0.4 sequencer's `getAccount` of `instance(id)`, decoded with LEZ's own `Account` type),
  `file:PATH` or `cmd:COMMAND` (hex of the state's Borsh encoding, or JSON with `instance_state`, from anything that
  reads LEZ: the `ferrata` tool, `ferrata_attest_module` through Logos Core's `lez_core`).
- `--provider NAME=URL`: a beacon node's REST API: `/eth/v1/beacon/genesis`, `/eth/v1/beacon/headers/{slot}`,
  `/eth/v1/beacon/headers/finalized`. `--views FILE` instead: the providers' answers as JSON (offline).
- A poll is bounded: the providers are asked at once, and everything the poll reads (the instance, a `cmd:` source's
  run included, and every provider's answers, for the current header and the earlier ones judged again) fits in
  `--poll-budget` (120 s; keep it below `--interval`): each HTTP request has `--timeout` (15 s) at most, each answer at
  most 4 MiB, a `cmd:` source's output at most 16 MiB. The current header's answers get at most half of what is left,
  so that a provider that does not answer cannot take the whole budget from the earlier headers judged again. A
  provider not heard from by then counts as unavailable for that poll; an earlier header the budget cut short keeps its
  place in the order of re-judgement.
- Alerts go, one JSON line each, to standard error, `--alert-log` and `--alert-cmd` (`sh -c`, the JSON on standard
  input, at or above `--alert-cmd-level`), as the watchers' `monitor`'s do. Nothing else is sent anywhere. Each run of
  `--alert-cmd` has `--alert-cmd-timeout` (30 s) for itself and its descendants; then its process group is killed and
  the alert counts as not taken. Its output is discarded. It gets an explicit environment, as a `cmd:` source does:
  `PATH`, `HOME`, `USER`, `LOGNAME`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TZ` and `TMPDIR` from the monitor's, the variables
  `--pass-env NAME` names, and nothing else. In `watch` the state file and the status file are written before a poll's
  first alert command runs, so a finding is on disk before its hook. In `watch`,
  an alert the command did not take (it exited non-zero) is emitted again at the next poll, not only after `--repeat`;
  and an outage is not a recovery: a poll that cannot read the instance, has too few providers for a verdict, or has
  no provider's finalized slot holds what was raised (no `recovered`) until a poll can judge it.
- `--state-file` keeps every finalized header the instance has shown with the providers' verdict, across restarts,
  by slot and root: a slot with one header as `{"<slot>": {...}}`, as before, and a slot where the instance showed
  another header as the list of them, in the order shown. The later header does not replace the earlier one: each
  is judged and raised on its own, and the later one raises `instance-conflict`. An operator who has dealt with
  such a slot clears its alarms by removing the header's entry from the state file.
  `--status-file` is rewritten at every poll, before any alert command runs: after a poll that read the instance,
  its assessment with `status: ok`; after one that could not, `status: unreadable` with `error_class` and `error`,
  and no assessment of its own (the last one's lag and verdict would read as current). Either way `alerts` lists
  every alert raised or held (a diverged header stays listed while the instance cannot be read, also after a
  restart), `written_s` is the wall clock at the write, `last_success_s` that of the last poll that read the
  instance (carried across restarts) and `status_age_s` the difference. The test network's `ferrata-status` raises
  a critical alarm on a status that is missing, older than 900 s, or unreadable for longer
  ([`deploy/testnet`](../../deploy/testnet/README.md)). `watch` judges each header on record again, whether or not the instance
  has moved on, until its verdict settles, and it settles only when every configured provider was counted (agreeing
  or disagreeing): one behind the slot, down or on another chain leaves it unsettled. At most 8 earlier headers are
  judged a poll, the newly judgeable first, then the least recently judged, so every due header is judged within
  ⌈due / 8⌉ polls (`recheck-backlog` says when more are due); the state file keeps, per header, `last_judged_s` and
  `finalized_by`. `instance-diverged` and `instance-ahead` are one alert per header (its slot and root), raised for either why,
  and stay raised (repeated every `--repeat`) when the instance moves on or providers drop out, until a settled
  confirmation of that header: every configured provider has finalized its slot and holds the header there. A
  contested or unconfirmed verdict, or a confirmation without every provider, does not clear them. A false alarm from a
  lying provider clears by itself once the operator removes that provider (the header is still judged); no edit of the
  state file is needed. A state file written before this version has no `settled`: its confirmed and contested headers
  count as settled, its unconfirmed and diverged ones are judged again.
- The alert command gets one JSON line per alert, newline-terminated.

## The rule

On the instance's finalized header at slot `S` with root `R`, `D` the chain's finality delay (two epochs: 768 s on
Ethereum; Casper FFG finalizes a checkpoint two epochs after it at the earliest, so an honest light client's finalized
header is always at least that old: the mainnet finality update of the attestation fixtures finalizes slot 15,624,480
with signature slot 15,624,545, 65 slots later) and `G` the `--ahead-grace` (60 s):

1. `instance-ahead` (`too-new`) when the header is younger than `D` by the chain's clock. No provider can hide it. The
   clock is read once the instance's state is in (`watch`: after the state's read; `check`: after its reads), and the
   12 s margin covers only the monitor clock's error: a too-new raised by a slow clock clears once the header is no
   longer too new and every configured provider confirms it; a forged too-new header stays raised.
2. `instance-diverged` when at least `--diverge-at` providers are counted against it: a provider that has finalized `S`
   counts with another root there or no block; one that has not finalized `S` counts only with another canonical block
   there. A provider behind `S` with no block there (it may not have seen the slot) or with `R` there is not counted
   either way; nor is one unreachable or on another chain.
3. `instance-ahead` (`ahead-of-providers`) when at least one provider answers, none of them has finalized `S` or holds
   `R` there, and the header is older than `D + G`: the instance is not on their chain, or every provider lags by more
   than `G` (a false alarm then costs a pause). One provider behind among others that have finalized `S` never raises it.

With `n` providers counted, `f` lying providers raise `instance-diverged` on a healthy instance when `f` ≥
`--diverge-at`; `f` providers colluding with a forged instance hide it only when fewer than `--diverge-at` honest
providers are counted, that is `f` > `n` − `--diverge-at` (by default, only when every provider counted colludes).

What one `check` cannot see: a forged header that no honest provider can be counted against yet (each has not finalized
`S` and holds no block there: an empty slot of its chain, or one it has not reached; or it is down), older than `D`,
and either within the grace or vouched for by a colluding provider (claiming `S` final, or holding `R`). `watch` judges
it again once the honest providers finalize `S`; on a chain that finalizes normally they finalize any slot within
three epochs of it (19.2 min on Ethereum; one epoch more when every slot from `S` to the next epoch boundary is empty),
so the forged header raises `instance-diverged` at the latest at the first poll after that, whether or not the
instance has moved on, unless more than 8 headers become judgeable at once (then within ⌈n / 8⌉ polls, with
`recheck-backlog`): that time, plus a poll interval and the freeze's own, is what a consumer's caps must cover. A header
that colluding providers confirm while the honest one is down or behind is not settled: it is judged when the honest
provider returns. The limit that stays: every provider counted colludes with the forger (and, for an alarm to clear,
every configured provider confirms).

## Tested

`cargo test --locked` (`tests/monitor.rs`): 34 tests, all pass, and 9 unit tests (30 November 2026). They run the binary
against providers on loopback that serve what Sepolia's public providers served (publicnode's header at slot
11,549,664 from the attestation fixture, Lodestar's genesis from `verify_checkpoint`'s recorded run, publicnode's root at
11,608,192 from the lab's session of 18 November), on the instance states the R.7 test wrote with LEZ's state machine
(`tests/fixtures/stall.json`, [`lez/results/r7-stall.md`](../../lez/results/r7-stall.md)). At the tests' clock (the
stalled state's time plus 60 s) the header at 11,549,664 is 852 s old.

| Test | Measured |
|---|---|
| `healthy_when_three_providers_confirm_the_finalized_header` | 3 agree on `0xeed90328…6657` at 11,549,664; no alert, exit 0 |
| `the_r7_stall_raises_the_stall_and_half_weak_subjectivity_alarms_and_the_resume_clears_them` | the stalled instance at the resume's time: lag 702,336 s, `instance-stalled` and `ws-half` (half at slot 11,606,192, end 11,662,720), exit 20, divergence `confirmed`; the resumed instance: its root is publicnode's `0x23362d57…5466`, no alert |
| `past_the_weak_subjectivity_period_the_instance_must_be_replaced` | `ws-expired` |
| `a_forged_finalized_header_is_called_diverged_and_runs_the_consumers_freeze_hook` | the instance's finalized header altered (as a captured committee would leave it): `instance-diverged` with all 3 providers named; the alert command (the consumer's freeze hook) ran once, with the instance id |
| `one_colluding_provider_cannot_hide_a_divergence_from_the_freeze_hook` | the forged header, 2 honest providers + 1 colluding (reporting the forged root), the freeze tool at `--alert-cmd-level critical`: `instance-diverged`, exit 20, the freeze tool ran once, the honest providers named under `providers` and the colluder under `agreeing`; 1 honest + 2 colluding: still `diverged`; only colluding providers answering: `confirmed` (the stated limit) |
| `the_divergence_rule_one_liar_raises_it_by_default_and_not_with_diverge_at_2` | a healthy instance, 2 honest + 1 liar: `diverged` (exit 20) by default, the liar under `providers`; with `--diverge-at 2`: `providers-disagree` (exit 10); the forged header with `--diverge-at 2`: 1 colluding of 3 still `diverged`, 2 of 3 `contested`; `--diverge-at 0` and `--min-agreeing 0` refused (exit 2); a provider claiming a far finalized slot does not raise the stall |
| `a_provider_behind_the_instance_is_not_counted` | 1 honest provider + 2 finalized 32 slots before the instance's header (404 at its slot) + 1 without a finalized answer: `provider-behind` ×2, `provider-unavailable`, `unconfirmed`, no divergence (counted, the two would have raised a false critical); the two once finalized past the slot, still no block there: `diverged` |
| `b2_forged_instance_ahead_of_every_providers_finality_raises_a_critical_alert` | the review's test, inverted: the forged header, 3 honest providers finalized 64 slots (then 1 slot) before it, each with the real block at its slot: exit 20, `instance-diverged` (all 3 named) and `instance-ahead` (`ahead-of-providers`), the freeze tool ran for both, each time |
| `b2_daemon_keeps_a_forged_header_raised_once_the_instance_has_moved_ahead_again` | the review's daemon test, inverted: forged header 1 (ahead of the providers' finality, 1,596 s old) raised `instance-diverged`; the forger's next header (60 s old) `instance-ahead` (`too-new`); the providers then finalize the first slot: the first still raised, no `recovered`; the freeze tool ran for both |
| `a_header_younger_than_the_finality_delay_is_critical_whatever_the_providers_say` | the real header, 3 providers confirming: at 768 s old no alert (exit 0), at 756 s `instance-ahead` (`too-new`, exit 20); a forged header 360 s old with every provider colluding: `confirmed`, and `instance-ahead` all the same, the freeze tool ran |
| `a_header_ahead_of_every_providers_finality_is_critical_after_the_grace` | a forged header at a slot where 3 honest providers, finalized 32 slots before it, have no block: at 829 s `instance-ahead` (`ahead-of-providers`, exit 20); at 828 s (within the grace) warnings only (exit 10); `--ahead-grace 0` at 769 s: critical; the real header with all 3 behind but holding it there: warnings only, no `instance-ahead` |
| `the_daemon_judges_an_earlier_header_again_once_the_providers_finalize_its_slot` | a forged header vouched for by one colluder (finality claimed, forged root), 2 honest providers behind it with no block there: one `check` gives a warning (exit 10, the stated limit); `watch`: the forger moves on to a second forged header; the honest providers finalize the first slot: `instance-diverged` for the first (`current: false`), then for the second when they finalize its slot; the freeze tool ran once for each; both `diverged` in the state file |
| `a_state_file_from_before_settled_judges_its_unconfirmed_headers_again_not_its_confirmed_ones` | a state file written before this version: its unconfirmed (forged) header is judged again and raised; its header confirmed long ago, where the providers now have no block, is not judged again |
| `an_unreadable_instance_rewrites_the_status_file_as_unhealthy_and_keeps_its_fraud_records` | an independent review's M5: `watch` on `lez:` with the forged header raised; the sequencer then serves no account: the status file is rewritten with `status: unreadable`, `error_class: absent`, no `lag_s`, `last_success_s` and `status_age_s`, and still lists `instance-diverged` (before: the healthy assessment stayed, its lag with it); a state that does not decode: `decode`; a daemon restarted into the outage keeps `last_success_s` and raises the divergence from the state file; readable again: `status: ok` |
| `a_hanging_freeze_hook_is_killed_at_its_deadline_and_finds_the_finding_on_disk` | an independent review's M3, a hanging child: a freeze hook that never exits, `--alert-cmd-timeout 1`: killed at 1 s with its process group (its background process never wrote its marker), the alert not taken and emitted again at the next poll, SIGTERM stops the daemon; the hook found the forged header's `diverged` in the state file at its first run (before: the daemon waited for the hook for good, and the record was written after the hooks) |
| `a_noisy_state_command_is_killed_past_its_output_bound` | M3, a noisy child: `cmd:` writing 50 MB: killed past 16 MiB, the status `unreadable`, `error_class: source`, two polls in a few seconds (before: read whole, then `decode`) |
| `the_alert_command_and_the_state_command_get_no_inherited_variable` | M3: a sentinel variable in the monitor's environment: the freeze hook does not see it, a `cmd:` source that refuses to run when it sees it reads the state; `--pass-env` passes the one it names (before: both inherited the whole environment) |
| `hanging_providers_cost_a_poll_at_most_its_budget` | M3: three providers that never answer: `check --timeout 3` in about 3 s (before: about 9 s, one after another); `--timeout 30 --poll-budget 2`: about 2 s, each provider unavailable with the budget named; one `watch` poll with two honest providers, a hanging one and eight earlier headers due: within its 3 s budget, each earlier header's verdict (`diverged`) recorded from the honest providers' answers |
| `with_diverge_at_2_an_honest_provider_dropping_out_is_not_a_recovery` | `--diverge-at 2`, the forged header, 2 honest + 1 colluder: `instance-diverged`; one honest provider down (`contested`, `providers-disagree`): held, no `recovered`, not emitted again |
| `the_stall_resists_one_lying_provider_with_three_providers_not_with_two` | the R.7 stall with 2 honest providers + 1 claiming the instance's own slot as finalized: `instance-stalled`; with 1 honest + that one: no stall (the lower of two counts), the stated limit |
| `unreachable_and_wrong_chain_providers_are_not_counted` | a closed port and an HTTP 503: `provider-unavailable` ×2; mainnet's genesis: `provider-wrong-chain`; one honest left: `instance-unconfirmed` |
| `reads_the_instance_from_a_lez_sequencers_get_account` | `lez:`: one `getAccount`, the account built with LEZ's own types as the sequencer serves it; an instance the account does not hold: exit 1 |
| `the_daemon_holds_a_divergence_through_an_outage_and_retries_a_failed_freeze_hook` | `watch` on the forged header with a freeze tool that fails until it is "up": `instance-diverged` emitted again at each poll while the tool fails, taken once the tool is up; then the instance unreadable (`instance-unreadable`) and every provider down (`provider-unavailable` ×3): the divergence held, no `recovered`, not emitted again; providers back and the honest header in the forged one's place at its slot: the providers' alarms recover, the divergence stays raised (before the record was kept by slot and root: `recovered`) and `instance-conflict` is raised |
| `another_header_at_a_diverged_slot_keeps_its_divergence_and_raises_a_conflict_across_a_restart` | an independent review's M4: the forged header A at slot S raised `instance-diverged`; the instance then shows the real header B at S: no `recovered` (before: A's entry was replaced by B's and its alarm cleared), `instance-conflict` (critical, `earlier_roots` A) and the freeze tool ran for both; the state file holds both at S (A `diverged`, B `confirmed`); a daemon restarted on that state file raises A's divergence (`current: false`) and the conflict at its first poll |
| `b3_r2_colluders_confirming_while_the_honest_provider_is_behind_do_not_settle_the_header` | colluders confirm a forged header while the honest provider has not reached its slot: the header stays unsettled and is judged again |
| `b3_r3_colluders_confirming_while_the_honest_provider_is_down_do_not_settle_the_header` | the same with the honest provider down: unsettled, judged when it returns |
| `an_honest_providers_outage_while_colluders_confirm_is_not_a_recovery` | a raised divergence, then the honest provider down while the colluders confirm: no `recovered` |
| `b3_r4_a_slow_state_read_does_not_make_an_honest_header_too_new` | the clock read after the state's read: a slow read does not raise `too-new` for an honest header |
| `b3_r5_undecidable_older_headers_do_not_hold_the_recheck` | headers that cannot be decided yet do not keep newer judgeable ones from being judged (the order above) |
| `a_false_too_new_from_a_slow_clock_clears_once_every_provider_confirms_the_header` | a too-new raised by a slow clock clears once the header is old enough and every configured provider confirms it |
| `a_too_new_header_stays_raised_after_the_instance_moves_on` | a too-new header stays raised when the instance moves on |
| `an_ahead_of_providers_header_stays_raised_when_it_turns_contested_or_diverged` | an ahead-of-providers header stays raised when its verdict turns contested or diverged |
| `huge_operator_values_do_not_overflow` | intervals, graces and repeats at their largest values: no overflow, the daemon still stops |
| `the_daemon_alerts_on_change_recovers_and_stops_on_sigterm` | `watch`: `instance-stalled` and `ws-half` once each (not repeated within `--repeat`), `recovered` for both when the instance resumes, the status and state files, SIGTERM: `stopped`, exit 0 |

Not done: a run against a running LEZ sequencer and public beacon providers (the `lez:` reader is tested against
LEZ's own `Account` serialization on loopback); the execution side (a record's block hash against execution endpoints);
a Logos module of it (the instance can come from `ferrata_attest_module` through `cmd:`).
