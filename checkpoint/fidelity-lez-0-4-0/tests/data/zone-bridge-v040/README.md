# A rule (B) input of the zone round trip on LEZ v0.4.0, kept for ci_zone_040's test

`zone-25-114.input` (sha256 `043586bacf64f06be623cc1b7c42975af1f930b42cd0bc4bd22c8ad705e1d2a8`) is
`e2e/runs/zone-bridge-v040/checkpoint/zone-25-114.input` of d4efb77c: the zone piece's real checkpoint over the zone's
blocks 26..=114 (a LEZ v0.4.0 sequencer's, with the bridge's two burns), whose record gives burn count 2 and burn root
`0xe3a8e11501cdc6deb4696ad5020e8ae9ebd4615e1dcb86c260fb131a98cfc237` (`zone-25-114.json`). `tests/ci_zone.rs` takes its
blocks and its configuration, not its keys or attestations.
