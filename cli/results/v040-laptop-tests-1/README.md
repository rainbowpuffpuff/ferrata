# The clients' v0.4.0 tests run on a laptop (28 Nov 2026)

On the laptop after the build box's spend cap (`cli/results/v040-box-builds-1`), each on a copy of the tree (the v0.4.0
scripts rewrite manifests) with LEZ v0.4.0 (`a255b42c`) beside it. Logs in [`logs/`](logs/) (compile lines and warnings
dropped; paths written `<scratch>/` and `<spike>/`).

| What | Command | Result |
|---|---|---|
| the CLI on v0.4.0 with the relayer's check moved first (59403b3e) | `NO_HARNESS=1 RISC0_SKIP_BUILD=1 cli/v040/build.sh SRC test --lib --test lez_version --test keys` | lib 80 passed, `keys` 2/2, `lez_version` 4/4 ([`logs/cli-lib-keys-lez_version.log`](logs/cli-lib-keys-lez_version.log)) |
| the same test with the relayer's old order (cli/src/relayerd.rs of 59403b3e's parent in the copy) | `... test --test lez_version` | 3 passed, `the_relayer_reads_the_network_before_ethereum` FAILED: "the Ethereum endpoint did not answer within 0 s" in place of the refusal ([`logs/cli-lez_version-old-relayer-order.log`](logs/cli-lez_version-old-relayer-order.log)) |
| the fix restored | `... test --test lez_version` | 4/4 ([`logs/cli-lez_version-restored.log`](logs/cli-lez_version-restored.log)) |
| the bridge module's calls crate on v0.4.0, with its v0.4.0 encoder (`src/lezkey040.rs`) | `modules/scripts/v040-calls.sh SRC ferrata_bridge_module`, then `cargo test --features lez-040` in its calls crate | 77 passed (the 74 of before and the encoder's 3: LEZ v0.4.0's key tree and nonce keys, its three public transactions byte for byte, the refusals), `endpoints` 1/1, `network_session` 1/1 ([`logs/bridge-module-calls.log`](logs/bridge-module-calls.log)) |
