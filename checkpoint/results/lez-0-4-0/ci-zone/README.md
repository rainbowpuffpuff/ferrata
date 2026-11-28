# ci_zone_040: the zone side of CI's round trip on LEZ v0.4.0 (build box, 28 November 2026)

`ci_zone_040` (`checkpoint/fidelity-lez-0-4-0`: `src/ci_zone.rs`, `src/bin/ci_zone_040.rs`) is `checkpoint/fidelity`'s
`ci_zone` for LEZ v0.4.0: a rule (B) checkpoint, by checkpoint-core's `lez-0-4-0` build (the guest
`checkpoint_b_lez040`'s), over the sequencer's own v0.4.0 blocks from its genesis, byte for byte as it made them (the
unabridged block log a driver keeps in its run directory, `<--run-dir>/blocks.borsh`), with `T` inscribed in Logos
Blockchain 0.3.5-rc.1's layout (the deployment's fork digest in front of the operations) by a test sequencer key and
attested by `t` test attestation keys, each certified by a test sequencer key. Same commands and files as `ci_zone`'s
(`genesis --identity`; `checkpoint --identity --blocks --out-dir [--tip ID] [--allow-no-burn yes]`; `cp-ci-b.input`,
`cp-ci-b.json`). STAND-IN: no Bedrock node, test keys. Real: the blocks (their transactions, receipts and hashes as
the sequencer made them), the inscription's layout and signature, the attestations, the rule.

A chain in which a block does not carry the hash of its own content is refused, every such block named: for example a
driver's published log (`crown-driver export`'s `blocks.borsh`), which has every program-loader `WriteSegment`'s
bytecode removed (`segments.tsv` lists them) and keeps the original hashes. (8eb24941's `--relink`, which re-hashed
such a chain, was removed in cdbce90d.)

This run ([`steps.txt`](steps.txt)), of the tree at 483fafe5:

- [`tests.log`](tests.log): `cargo test --release --locked` in `checkpoint/fidelity-lez-0-4-0`, 9 of 9: the five
  `ci_zone` tests (`tests/ci_zone.rs`: the four-key zone's real blocks from genesis under the test committee, `T` =
  block 12 inscribed by key 12 mod 4, its three attestations' final tip, certificates and signatures checked, refused
  by the release candidates' rule (B), with another key set and with `T` past the blocks; the inscription checked by
  the 0.3.5 layout and refused under another fork digest or block; the zone round trip's real blocks 26..=114 giving
  that run's two burns and burn root `0xe3a8…c237`; a published log refused with its 22 stripped blocks; the binary as
  a subprocess: genesis, a no-burn chain refused with no file written, accepted with the flag, `--tip`, the published
  log refused with all 22 ids in its message) and the four differential tests.
- [`genesis.json`](genesis.json): `ci_zone_040 genesis` with [`identity.json`](identity.json) (test values).
- `checkpoint` over the four-key zone's real chain from its genesis (checkpoint-core's
  `tests/data/zone-v040-four-keys-1/blocks.hex`, 107 blocks, as `borsh(Vec<Block>)`:
  [`four-key.borsh.sha256`](four-key.borsh.sha256)): refused for collecting no burn
  ([`checkpoint-no-burn-refused.log`](checkpoint-no-burn-refused.log): that zone has no bridge), and with
  `--allow-no-burn yes` [`cp-ci-b.json`](cp-ci-b.json) (`T` = block 107, 227 transactions, inscribed by test key 3; 3
  attestors of n = 4; parent state = the genesis state; `staleHashes` and `relinkedBlocks` 0; the input's sha256 in
  [`cp-ci-b.input.sha256`](cp-ci-b.input.sha256)).
- [`checkpoint-published-log-refused.log`](checkpoint-published-log-refused.log): the published log of a v0.4.0
  sequencer-attest run (`tests/data/sequencer-attest-v040-1/blocks.borsh`, 169 blocks) refused, its 22 stripped blocks
  named.
- [`guest-exec.log`](guest-exec.log): `ferrata-e2e exec --program checkpoint_b_lez040.bin` (`0x04a6ba29…6e7f`, r0vm
  3.1.0) on that input: the guest's journal equals the native one; 6,767,329 user cycles, 8 segments.
- [`deploy-tool-tests.log`](deploy-tool-tests.log): `scripts/test_deploy_sepolia.py`, 15 of 15 (with 457d0000's four
  tests of the validated program triple).

With a burn and the release after it: CI's own v0.4.0 round trip runs `ci_zone_040` on its run directory's blocks
(R3's `lez-040r-clients`; its record is R3's).
