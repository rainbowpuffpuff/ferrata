# LEZ #1148 at admission: a named test of `MissingFeeFallback` (build box, 28 November 2026)

`lez/harness/tests/lez040.rs` `a_private_transaction_without_a_fee_fallback_is_refused_at_admission` (v0.4.0, dev mode):
Ferrata's private attestation (the consumer's `AttestPrivately`), proven and settled by the harness, is admitted by
`settle::screen_private_fee_fallback` (the private branch of LEZ v0.4.0's sequencer admission,
`lez/sequencer/core/src/fees.rs` `screen`, with `LeeTransaction::public_part_can_fail` copied from
`lez/common/src/transaction.rs`): its fee is paid inside its proof, its public part (the read of the record) can fail,
and it carries a fee fallback. The same message without the fallback is refused with LEZ's `MissingFeeFallback`
message; reduced to the lone delivery of its fee to the fee inbox it needs none; and that lone delivery with one more
public effect the proof does not settle, a clear publication or a public promotion, needs one again.

- [`lez040.log`](lez040.log): `cargo test --locked -p harness --test lez040` in `lez/`, on a copy selected on v0.4.0
  with this branch's `settle040.rs` and `lez040.rs`: 11 of 11 (the last run, [`steps.txt`](steps.txt)'s last line, with
  catalogue C17's `the_private_builders_choose_no_publication_and_refuse_to_prove_one`: the publication chooser every
  `execute_and_prove` of `harness::private` passes, LEZ's `no_seal`, gives no mode for no message and refuses to prove
  one, rather than publish it in the clear; and Ferrata's private attestation publishes nothing). That test holds LEZ's
  chooser and the attestation's output, not the call sites: a builder passing another chooser is not caught by it.
- [`mutations.txt`](mutations.txt): three mutations of the screen, each run against the new test: the fallback ignored,
  every public part failing, a fallback required always: each fails the test at the assertion it targets. A fourth, a
  second reviewer's survivor (the screen refusing every non-private fee view), fails the public-payer test since it
  also screens its declared-payer transaction (a declared public payer goes down the public path, LEZ's rule). The
  same reviewer's two other survivors (the clear-publication and the promotion terms of `public_part_can_fail` each
  replaced by `false`) fail the new test since it has those two cases (its last two lines).

The screen is a copy (the harness does not link LEZ's sequencer); what it shows is that Ferrata's private transactions
meet LEZ v0.4.0's admission rule. It does not run in the harness's settlement path (the sequencer runs it before the
mempool, the settlement after).
