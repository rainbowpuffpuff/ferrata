# ADR 0076: In Logos Basecamp, the module proves the release and `ferrata_relayer_module` wraps and sends it; every Ethereum send is approved in `evm_signer_ui`

- **Date:** 22–23 December 2026
- **Status:** accepted; built and run in one headless Logos Basecamp on a local LEZ v0.4.1 zone and an anvil fork of Sepolia (EVIDENCE row 356)
- **Requirements:** RFP-022 U.1, U.2

## Context

RFP-022 U.1 and U.2 ask for the bridge's user flow inside Logos's own app, with Logos's own modules. Before this
change, the mini-app's release on the `eth` path (Ethereum through Logos Core's `eth_rpc_module` and
`tx_sender_module`) was sent by `release_sender`: another Ethereum account of the user's, held by `keystore_module`.
The proof came from the chain service's stand-in prover (`seqnet-chain`'s `module.prove_release`), with the vault's
verifier replaced by the tests' mock. `ferrata_relayer_module` existed and could send through `tx_sender_module`
(`--send-via logos`), but no run had the mini-app hand it a release.

A release proof has two parts:

1. The STARK of the release guest. It needs the burn's private witness: the note, the secret and the Merkle path.
2. The Groth16 wrap. It needs only the succinct receipt, and it runs RISC Zero's x86 prover image.

Whoever makes part 1 learns which burn is being released, so it learns the link between the burn and the recipient.

## Options considered

1. **The user's own account sends** (`release_sender`, the earlier path). *Recorded:* EVIDENCE rows 199 and 322. The user
   needs a second funded account and pays the gas. There is no relayer and no relay fee. The proof still has to come from
   somewhere: here, the chain service's stand-in prover.
2. **The relayer module proves and sends.** The module hands the burn's witness to the relayer.
   *Ruled out:* RFP-022 Priv.4 (information that would connect the two legs must never leave the user's control): the
   relayer would learn the link between the burn and the recipient.
3. **The module proves the release; the relayer module wraps and sends it.** The module proves the release guest on
   the user's machine (through `RISC0_SERVER_PATH`), checks the receipt's image id against the vault's
   `releaseImageId`, and refuses a dev-mode receipt. It then writes the succinct receipt as a `release-succinct` job
   into the relayer's inbox. The relayer learns only the journal: recipient, amount, nullifier and burn root, which the
   vault publishes anyway. The relayer runs with `--send-via logos` and no key of its own, so each of its sends waits
   for its approval in `evm_signer_ui`.

## Decision

Option 3. The person names their relayer when the session's Ethereum path is configured (`wallet eth`, `relayer`:
module, address, inbox, release guest). The view says on the release screen that the release goes through that
relayer. `signer_manager_module` and `keystore_module` name `evm_signer_ui` as their only approver, so every Ethereum
send of the run, the user's and the relayer's, is approved there by a click.

## Rationale and trade-offs

- The private witness never leaves the user's machine. The relayer sees only what the vault will publish.
- The user needs no second funded Ethereum account. The relayer pays the gas and earns the relay fee, which the journal
  fixes.
- The user's machine makes a STARK: minutes on a CPU. The wrap runs on the relayer's machine, which must have RISC
  Zero's Groth16 prover image (podman, no network).
- The module waits for the relayer to book the job (`ferrata_relayer_module status`), for at most `wait_s`. A relayer
  that stopped is an error, and so is one that refused the job: the job stays in its inbox.
- The relayer still reads Ethereum over plain HTTP (`--eth-rpc`) in these runs. Only its sends go through
  `tx_sender_module`. Reads through `eth_rpc_module` (`--eth-via eth_rpc_module`) came with ADR 0075 and are run in
  EVIDENCE row 355.
- The chain service still holds the session's seed, the zone's history and the LEZ role wallet. The record of the run
  counts what it did (EVIDENCE row 356).
- **One RISC Zero recursion circuit on the whole path.** A succinct receipt names the verifier parameters it was made for
  (the recursion circuit's allowed control root). The module checks r0vm's receipt, the relayer checks it again before
  wrapping it, and the vault's verifier checks the wrapped seal against its own control root. All four must have the same
  circuit: r0vm 3.1.0 and the vault's Groth16 verifier 3.1.0 use recursion circuit 4.1.0 (root `e6feef13…551d`).
  - In run `bc041-10` the module refused r0vm's receipt (parameters digest `f57f355f…`, expected `d6f799c1…`). Its build
    had let cargo update the circuits to 4.2.0 when it switched cli/wallet to risc0-zkvm 3.1.0.
  - The relayer module as committed links risc0-zkvm 3.0.5 (circuit 4.0.4). It would refuse the receipt, and the seal it
    wraps would carry verifier 3.0.0's selector, which the vault refuses.
  - `e2e/lezcore041/build-module.sh` now pins the circuits to 4.1.0, and `e2e/lezcore041/build-relayer-module.sh` builds
    the relayer module on LEZ v0.4.1 and risc0-zkvm 3.1.0 with the same pin
    (`e2e/runs/bc041-10/run/basecamp/release-refused.txt`).
  - The committed builds stay on risc0-zkvm 3.0.5, as all our modules' do: `modules/README.md` says which vaults the
    relayer module can release on, and which script builds it for a vault with verifier 3.1.0.
- **And one Groth16 verifying key.** Before sending, the relayer checks its own wrapped seal with risc0-groth16's
  verifying key. That key must belong to the prover image `wrap.sh` runs (`risc0-groth16-prover@sha256:e8c2068f…`) and
  to the vault's verifier.
  - The keys differ between risc0-groth16 versions. The first 16 hex digits of IC0.x are `aa49dcfa27443bf1` for 3.0.4
    and 3.0.5, `4f46216497ab78ee` for 3.0.6, and `8550783fe0ae449a` for 3.0.7.
  - The image, the checkpoint tool and `cli/lockfiles/Cargo.lock.v0.4.1` go with 3.0.6. Moved to risc0-zkvm 3.1.0, cargo
    took 3.0.7 for the relayer, which then refused its own seal 12 times in run `bc041-11`. Nothing reached the signer.
  - `build-relayer-module.sh` now pins risc0-groth16 3.0.6 and risc0-build 3.0.7, and checks every risc0 crate against
    the v0.4.1 lock (`a063d608`).
- **The relayer's own sends wait for approval too.** The vault credits part of a release's fees to the relayer as owed
  (an OwedCredited log). In the round after the release, the relayer withdraws it with `claimOwed`, and that send waits
  in `evm_signer_ui` like any other. While a send of the relayer waits, its inbox waits too. So whoever approves the
  relayer's sends must expect this one. The test approves it right after the release, and before the revocation if one
  is still waiting (`bc041-11`, resume 2; `53e57d22`).

## Sources

- `modules/ferrata_bridge_module/rust-lib/calls/src/session.rs` (`wallet eth`, `release_via_relayer`)
- `cli/src/relayer.rs` (`wrap_release`: the receipt checked, wrapped and checked again before anything is sent)
- `e2e/lezcore041/build-module.sh`, `e2e/lezcore041/build-relayer-module.sh` (the pinned circuits and verifying key)
- `e2e/basecamp041/roundtrip.mjs`, `e2e/basecamp041/recover.mjs` (the run)
- `e2e/runs/bc041-12/README.md` (the run in one go: the module proved the release in 41,279 ms on the CPU; the relayer
  module's whole release step took 168,568 ms), `e2e/runs/bc041-11/README.md`, `e2e/runs/bc041-10/README.md`
- `vault/test/Verifier31.t.sol` (the vault's verifier 3.1.0 refuses a seal with another selector)
- EVIDENCE rows 355, 356
