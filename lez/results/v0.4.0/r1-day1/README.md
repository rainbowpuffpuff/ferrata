# The updater's sequencer backend and `ferrata-day1` on LEZ v0.4.0 (build box, 28 November 2026)

`cargo test --locked --all-targets` in `lez/updater/sequencer` on a copy selected on v0.4.0 ([`select.txt`](select.txt)):
builds every target and passes its 4 unit tests ([`tests.log`](tests.log), [`steps.txt`](steps.txt)): the loopback
checks of the RPC URL and `day1`'s `a_program_known_by_its_account_has_no_keys_to_sign_with`. What this does not test:
`day1.rs`'s reading of the program loader's header at its v0.4.0 path (`program_loader_core`, LEZ #946; catalogue
C2): no test of this crate decodes a loader header; it runs in the live sequencer runs (R2's records).
