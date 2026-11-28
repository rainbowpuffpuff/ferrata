# The updater's sequencer backend and `ferrata-day1` on LEZ v0.4.0 (build box, 28 November 2026)

`cargo test --locked --all-targets` in `lez/updater/sequencer` on a copy selected on v0.4.0 ([`select.txt`](select.txt)):
builds every target and passes its 5 unit tests ([`tests.log`](tests.log), [`steps.txt`](steps.txt): the first line
is the first run, with 4; the second, after the loader test was added, ran on the first run's build): the loopback
checks of the RPC URL, `day1`'s `a_program_known_by_its_account_has_no_keys_to_sign_with`, and (v0.4.0 only)
`a_deployment_writes_the_chain_lez_v040s_loader_reads_back`.

That last test is catalogue C2's (LEZ #946: the program loader moved into LEE, `program_loader_core` at
`lee/program_loader`): `day1.rs`'s `sign_deploy` signs a three-segment deployment; each transaction's root call goes
to LEZ v0.4.0's own loader (`program_loader_core::handle_message`) with a grant over each actor the message declares
`Signer`, as v0.4.0's public settlement hands it; the segments it writes are LEZ's own split (`build_segments`), tail
first, and the head written before its next segment, or a segment without its key's grant, is refused; LEZ's resolver
(`get_program_via`) and `day1`'s own reader (`segment_of`, the walk `inspect` makes, with the drivers'
`program_header`) read the program's bytes back, and a header is not read as a segment nor a segment as a header.
Not covered: the header's image id (LEZ computes it from a real program's ELF; the test's ELF is a stand-in, so its
`CreateHeader` message is checked and the header written by the test) and a live sequencer (R2's runs deploy for real).

[`mutations.txt`](mutations.txt): two mutations, each failing the test: `sign_deploy` writing the head first (the
order assertion) and `segment_of` reading the loader's state untagged, as LEZ v0.4.0-rc1 wrote it (the walk finds no
segment). Command: `cargo test --locked --all-targets` in `lez/updater/sequencer` after `lez/scripts/lez-select.sh
v0.4.0` (no CI job builds this crate).
