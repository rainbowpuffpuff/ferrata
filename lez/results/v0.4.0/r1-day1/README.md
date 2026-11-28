# The updater's sequencer backend and `ferrata-day1` on LEZ v0.4.0 (build box, 28 November 2026)

`cargo test --locked --all-targets` in `lez/updater/sequencer` on a copy selected on v0.4.0
([`select.txt`](select.txt)): builds every target and passes its 5 unit tests ([`tests.log`](tests.log),
[`steps.txt`](steps.txt): the first line is the first run, with 4; the last, with the loader test as committed, ran on
an earlier run's build): the loopback checks of the RPC URL, `day1`'s
`a_program_known_by_its_account_has_no_keys_to_sign_with`, and (v0.4.0 only)
`a_deployment_writes_the_chain_lez_v040s_loader_reads_back`.

That last test is catalogue C2's (LEZ #946: the program loader moved into LEE, `program_loader_core` at
`lee/program_loader`): `day1.rs`'s `sign_deploy` signs a three-segment deployment; each transaction passes LEZ's
stateless checks (`SignedTransaction::check_stateless`: signers, nonces and signatures agree) and its root call goes to
LEZ v0.4.0's own loader (`program_loader_core::handle_message`) with the grants LEZ's `root_grants` gives a public root
(each actor declared `Signer` whose account the signatures authorize); the segments it writes are LEZ's own split
(`build_segments`), tail first, and the head written before its next segment, or a segment without its key's grant, is
refused; LEZ's resolver (`get_program_via`) and `day1`'s own reader (`segment_of`, the walk `inspect` makes, with the
drivers' `program_header`) read the program's bytes back, and a header is not read as a segment nor a segment as a
header. Not covered: the stateful checks (nonces and key states against accounts) and the settlement around the loader,
the header's image id (LEZ computes it from a real program's ELF; the test's ELF is a stand-in, so its `CreateHeader`
message is checked and the header written by the test), and a live sequencer (R2's runs deploy for real).

[`mutations.txt`](mutations.txt): three mutations, each failing the test: `sign_deploy` writing the head first (the
order assertion), a segment's key left out of the signatures (LEZ's stateless check: `Nonces`), and `segment_of` reading
the loader's state untagged, as LEZ v0.4.0-rc1 wrote it (the walk finds no segment). Command: `cargo test --locked
--all-targets` in `lez/updater/sequencer` after `lez/scripts/lez-select.sh v0.4.0` (no GitHub run of it yet: CI's `lez-040` job runs it in the updater-gate shard as a step not gating yet, since `ae4fed66`).
