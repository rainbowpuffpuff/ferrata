# Blocks of a v0.4.0 sequencer-attest run, kept for the differential

`blocks.borsh` (sha256 `f16c8fac963f2fb6a62461262e11d18e1956ed7bb08618c3fc9216963742f253`, borsh `Vec<Block>`: 169 blocks as
the sequencer served them) and `attest-transaction.borsh` (sha256
`25262c3381a45311cbe539dda92d68056288f10caad9f53a2143072fb323518e`, the run's private attestation as it was sent) are
`e2e/runs/ci-sequencer-attest-v040/records/blocks.borsh` and `records/private/attest/transaction.borsh` of 6a539b7f.
That directory has since been replaced in place by a later run; these copies keep `tests/differential.rs`'s corpus,
and so its recorded figures (`checkpoint/results/lez-0-4-0/fidelity/`), fixed.
