# The bridge module's network session on LEZ v0.4.0: tests run on a laptop (28 Nov 2026)

The bridge module's calls crate with its network session (`src/net.rs`) wired to the v0.4.0 encoder
(`src/lezkey040.rs`) under feature `lez-040`, run twice on copies of the tree: on LEZ v0.4.0 (`a255b42c`) with the
feature, and on the repository's build (LEZ v0.4.0-rc1) without it, which must be unchanged. Logs in
[`logs/`](logs/) (only the test lines; paths written `<scratch>/` and `<spike>/`).

| What | Command | Result |
|---|---|---|
| v0.4.0 build | `modules/scripts/v040-calls.sh SRC ferrata_bridge_module` stages it; then `cargo test --offline --features lez-040` in its calls crate | 78 passed (the 77 of [`v040-laptop-tests-1`](../v040-laptop-tests-1/) and `refuses_a_sequencer_of_another_lez`), `endpoints` 1/1, `network_session` 1/1 ([`logs/bridge-module-calls-v040.log`](logs/bridge-module-calls-v040.log)) |
| rc build (no feature) | `modules/scripts/stage.py ferrata_bridge_module` on a copy, the module's `rust-lib/Cargo.lock` beside the calls crate (it pins RISC Zero 3.0.5, which crates.io has yanked), an empty `[workspace]`, `cargo test --offline` | 74 passed, `endpoints` 1/1, `network_session` 1/1: the same counts as before the wiring ([`logs/bridge-module-calls-rc1.log`](logs/bridge-module-calls-rc1.log)) |
| a mutant: `prepare` approves the plain message hash, not the keyed hash over the next key states | the v0.4.0 command, on the mutated copy | `h1_a_lez_transaction_is_signed_only_when_confirmed_as_prepared` FAILED (the approved hash is not the keyed hash) and `network_session` FAILED ("the signed message is the approved one") ([`logs/bridge-module-calls-v040-mutant-plain-hash.log`](logs/bridge-module-calls-v040-mutant-plain-hash.log)) |

What the v0.4.0 tests check that the rc ones did not:

- the session's accounts are v0.4.0's (account /0 `E6Mb7gptmMnFDmL7r4fxeAvYwcWf6hpBFDVi5xUd9ddC`, the account a LEZ
  v0.4.0 sequencer credited in [`v040-standalone-1`](../v040-standalone-1/)), and the faucet is given its initial key
  state `000537b6…6381`, the value the ferrata CLI's `keys`, the web wallet's v0.4.0 page and
  `e2e/runs/v040-roundtrip-1` give;
- a claim and a burn are signed in v0.4.0's format: the stand-in network decodes each sent transaction's message
  (actors with their authority byte, the private signers' list), its one witness entry (at nonce 0: the initial key
  state, the BIP-340 signature, the key; then the next key state), recomputes the keyed hash, compares it with the hash
  the person approved and verifies the signature over it;
- at open, `getSequencerStatus`: an answer of LEZ v0.4.0 (a state, or -31902 not online) goes on to the next check;
  -32601 (also behind the gateway's HTTP 403) is refused as a LEZ before v0.4.0, and a null result, an unknown state or
  another error as an unknown version, each before anything is signed.

Not covered: no LEZ v0.4.0 test network is deployed, so `KNOWN` (the deployments the module accepts) still names only
the rc3 test network, which a v0.4.0 build refuses at the version check. A v0.4.0 entry (bridge program, configuration,
vault, chain) is added at the test network's redeploy, and the session is then run against it.

Correction (review round 3): the second item above says the stand-in decodes "actors with their authority byte"; it
stepped over those bytes and did not hold them (a module that gave every actor the same authority passed). Since
cli/results/v040-laptop-tests-3 the tests hold the authorities, the signers, the nonce, the fee payer and the fee
ceiling, at nonce 0 and at a later nonce.
