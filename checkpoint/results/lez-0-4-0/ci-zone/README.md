# ci_zone_040: the zone side of CI's round trip on LEZ v0.4.0 (build box, 28 November 2026)

`ci_zone_040` (`checkpoint/fidelity-lez-0-4-0`: `src/ci_zone.rs`, `src/bin/ci_zone_040.rs`) is `checkpoint/fidelity`'s
`ci_zone` for LEZ v0.4.0: a rule (B) checkpoint, by checkpoint-core's `lez-0-4-0` build (the guest
`checkpoint_b_lez040`'s), over the sequencer's own v0.4.0 blocks from its genesis (`blocks.borsh`, as `crown-driver
export` writes them), with `T` inscribed in Logos Blockchain 0.3.5-rc.1's layout (the deployment's fork digest in
front of the operations) by a test sequencer key and attested by `t` test attestation keys, each certified by a test
sequencer key. Same commands and files as `ci_zone`'s (`genesis --identity`, `checkpoint --identity --blocks
--out-dir`; `cp-ci-b.input`, `cp-ci-b.json`). STAND-IN: no Bedrock node, test keys. Real: the blocks' transactions and
receipts as the sequencer served them, the inscription's layout and signature, the attestations, the rule.

A chain read back from LEZ v0.4.0's RPC (`getBlock`, JSON) does not carry its own hashes in every block: some
transactions do not come back byte for byte (here 22 of 169 blocks, every one a block of one user transaction). Such a
chain is refused unless `--relink yes`, which links the blocks by the hashes of their contents from the genesis on
(`staleHashes`, `relinkedBlocks` in the output): the blocks are then the sequencer's as served, their hashes not the
sequencer's own.

This run ([`steps.txt`](steps.txt)):

- [`tests.log`](tests.log): `cargo test --release --locked` in `checkpoint/fidelity-lez-0-4-0`: the five `ci_zone`
  tests (`tests/ci_zone.rs`: the four-key zone's real blocks from genesis under the test committee, refused by the
  release candidates' rule (B) and with another key set; the inscription checked by the 0.3.5 layout and refused under
  another fork digest; the zone round trip's real blocks 26..=114 giving that run's two burns and burn root
  `0xe3a8…c237`; relinking changing nothing in a chain with its own hashes and linking a changed one; the RPC chain
  checking once relinked, with exactly 22 stale hashes) and the four differential tests: 9 of 9.
- [`genesis.json`](genesis.json): `ci_zone_040 genesis` with [`identity.json`](identity.json) (test values).
- `checkpoint` over the 169 blocks of a v0.4.0 sequencer-attest run (`tests/data/sequencer-attest-v040-1/blocks.borsh`):
  refused without `--relink yes` ([`checkpoint-unlinked-refused.log`](checkpoint-unlinked-refused.log)), refused for
  collecting no burn ([`checkpoint-no-burn-refused.log`](checkpoint-no-burn-refused.log): that run has no bridge), and with
  both flags [`cp-ci-b.json`](cp-ci-b.json) (T = block 169, 168 blocks relinked, 3 attestors, parent state = the genesis
  state; the input's sha256 in [`cp-ci-b.input.sha256`](cp-ci-b.input.sha256)).
- [`guest-exec.log`](guest-exec.log): `ferrata-e2e exec --program checkpoint_b_lez040.bin` (`0x04a6ba29…6e7f`, r0vm
  3.1.0) on that input: the guest's journal equals the native one; 9,373,260 user cycles, 12 segments.

Not shown here: a checkpoint with a burn from CI's own v0.4.0 round trip (its blocks are not kept; the CLI's round
trip runs `ci_zone_040` on them), and the release after it.
