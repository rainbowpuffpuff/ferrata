# The clients' tests on the laptop after the third review round (28 Nov 2026)

On copies of the tree beside LEZ v0.4.0 (`a255b42c`) for the v0.4.0 builds, and on the tree itself for the release
candidate's CLI (LEZ v0.4.0-rc1). Logs in [`logs/`](logs/) (only the test lines; paths written `<scratch>/`,
`<worktree>/` and `<spike>/`).

The rc1 CLI links libpcsclite; the laptop has only the runtime library (`/usr/lib64/libpcsclite.so.1`), so its build
ran with `PCSC_LIB_DIR` naming a folder that holds a `libpcsclite.so` link to it (pcsc-sys's build script then skips
pkg-config). Before this, the rc CLI tests ran only in GitHub's cli job.

| What | Command | Result |
|---|---|---|
| rc1 CLI: `keys` (the JSON result `{}` again, 53dc34cf) and the version check, the relayer's case included | `cargo test --locked --test keys --test lez_version` in `cli/` | keys 2/2, lez_version 4/4 ([`logs/cli-rc1-keys-lez_version.log`](logs/cli-rc1-keys-lez_version.log)) |
| v0.4.0 CLI: `keys` (the accounts and initial keys in the JSON result) | `NO_HARNESS=1 RISC0_SKIP_BUILD=1 cli/v040/build.sh SRC test --test keys` | 2/2 ([`logs/cli-v040-keys.log`](logs/cli-v040-keys.log)) |
| C16: LEZ's own wallet configuration type reads the tools' gas limit, 4,000,000 (54e6be79) | rc1: `cargo test --lib -- lez::tests::the_wallet_configuration`; v0.4.0: `cli/v040/build.sh SRC test --lib --features seqnet -- lez::tests::the_wallet_configuration` | 1/1 on each ([`logs/cli-rc1-c16.log`](logs/cli-rc1-c16.log), [`logs/cli-v040-c16.log`](logs/cli-v040-c16.log)) |
| seqnet-txs and seqnet-fund with the shared configuration writer | rc1: `cargo test --features seqnet --bins --no-run`; v0.4.0: `cargo check --features lez-040,seqnet --bins` in the copy | built ([`logs/cli-rc1-seqnet-bins.log`](logs/cli-rc1-seqnet-bins.log)), checked ([`logs/cli-v040-seqnet-bins-check.log`](logs/cli-v040-seqnet-bins-check.log)) |
| the bridge module's calls crate on v0.4.0, with the round-3 checks of what each sent transaction declares | `modules/scripts/v040-calls.sh SRC ferrata_bridge_module`, then `cargo test --offline --features lez-040` in its calls crate | 78 + 1 + 1 ([`logs/bridge-module-calls-v040.log`](logs/bridge-module-calls-v040.log)) |
| the same crate on rc1 | stage.py on a copy, the module's `Cargo.lock` beside the calls crate, `cargo test --offline` | 74 + 1 + 1, as before ([`logs/bridge-module-calls-rc1.log`](logs/bridge-module-calls-rc1.log)) |
| after review round 4: the tests' v0.4.0 decoders refuse what LEZ refuses (a third evidence variant, a repeated actor, nonces out of order, authorized accounts other than the nonce keys) | the v0.4.0 command; the rc1 command | 81 + 1 + 1 (the 78 and `decode040_*`: a well-formed message read, an unknown evidence tag and a repeated actor refused) ([`logs/bridge-module-calls-v040-round4.log`](logs/bridge-module-calls-v040-round4.log)); rc1 74 + 1 + 1 ([`logs/bridge-module-calls-rc1-round4.log`](logs/bridge-module-calls-rc1-round4.log)) |
| after review round 5: the decoders also refuse an authority byte other than None (0) or Signer (1) and an evidence key whose type is not Schnorr (0) | the v0.4.0 command; the rc1 command | 83 + 1 + 1 (`decode040_refuses_an_unknown_authority`, `decode040_refuses_an_unknown_key_type` added) ([`logs/bridge-module-calls-v040-round5.log`](logs/bridge-module-calls-v040-round5.log)); rc1 74 + 1 + 1 ([`logs/bridge-module-calls-rc1-round5.log`](logs/bridge-module-calls-rc1-round5.log)) |
| after review round 6: the decoders also refuse a Signer actor or a fee payer outside the nonce map (LEZ's UnsignedAuthority, `is_fee_authorized`) | the v0.4.0 command; the rc1 command | 85 + 1 + 1 (`decode040_refuses_a_signer_outside_the_nonces`, `_a_payer_outside_the_nonces` added) ([`logs/bridge-module-calls-v040-round6.log`](logs/bridge-module-calls-v040-round6.log)); rc1 74 + 1 + 1 ([`logs/bridge-module-calls-rc1-round6.log`](logs/bridge-module-calls-rc1-round6.log)) |
| mutant: every actor's authority None (`signs.push(false)`) | the v0.4.0 command on the mutated copy | `h1_…` and `network_session` FAILED ([log](logs/bridge-module-calls-v040-mutant-every-actor-none.log)) |
| mutant: every actor's authority Signer (`signs.push(true)`) | the same | `h1_…` and `network_session` FAILED (the other six lib failures follow from h1's panic holding the tests' shared lock) ([log](logs/bridge-module-calls-v040-mutant-every-actor-signer.log)) |
| mutant: the fee ceiling sized without the witness entries | the same | `h1_…` FAILED ([log](logs/bridge-module-calls-v040-mutant-size-without-entries.log)) |

What the module's v0.4.0 tests now hold that they did not (`cli/results/v040-laptop-tests-2`'s README said the
stand-in decoded the authority bytes; it stepped over them):

- h1 (`net.rs`): the burn's message read back field by field: its own actor (/0 under the bridge) Signer, the
  configuration's PDA None, the authorized accounts and the nonces /0's alone at the stand-in's nonce, /0 paying the
  declared gas, the fee ceiling priced at the size sent (`lezkey::fee_for` of the wire's length); the entry's key is
  the nonce's key; and a second burn at nonce 3: a 96-byte entry (no initial key state), the next key state that of
  nonce 4, the signature over the approved keyed hash by the nonce-3 key, the ceiling at the smaller size.
- `tests/network_session.rs`: the session's claim and burn: /0 alone authorized and paying at nonce 0; the claim's
  actors all None, the burn's only Signer /0's own actor.
