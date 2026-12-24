# Specified but not built, in full

The README's list in full, moved here unchanged on 16 November 2026 (only the links are rewritten for this folder).
The README keeps a short form of it.

The design notes specify these; there is no code for them here:
- in the bridge program on LEZ (`lez/BRIDGE-RESULTS.md` §9): a transfer that credits a private recipient
  privately, the admin's own handover, the switch to a v0.4 token program when one is released; the nullifier
  account keyed by the configuration id, a holder account per configuration and destination, and an oversized state
  refused with a code: the change that closes the two known issues of 18 November 2026 (a second configuration of
  the same vault can freeze a public-kind deposit whose `s` it knows; a destination's shared holder account can be
  filled; [`bridge.md`](design/bridge.md) §3, [EVIDENCE](EVIDENCE.md) row 136). It changes the bridge program's
  image id, so deploying it is milestone B1's; it is built in the LEZ v0.3.1 port (branch `testnet-v03-bridge` at
  `ff453dcc`) and, for v0.4, in the bridge program since milestone B1 (`lez/guests/bridge`, image `0x847a4336…7515` since ADR 0032, `0xac1fb59b…442e` before,
  [`image-ids.md`](image-ids.md): the two keyed accounts, `Init` refusing a freeze authority that is the admin, the red
  team's F1, and `SetDepth` and `AttestListing`; v0.4 has no state limit, so it has no oversized-state code; its first
  build, `lez/guests/bridge-next`, image `0xc5cad2cd…d6da`, [EVIDENCE](EVIDENCE.md) row 143, is at `f13faee2`). Our
  rc3 network runs that program with the vault of row 232, and this tree's build on LEZ v0.4.1 runs on LEZ's public
  testnet with its own vault (row 335, since 18 December 2026); the program of the November live runs keeps both
  issues, and F1;
- rule (B): the watchers' `monitor` reading attestations (the four-sequencer zone has run the bridge program, both
  burns, their releases through a vault on a local anvil and a rotation its committee proposed,
  `checkpoint/attestor/RESULTS.md` §8, §9; `ferrata_attestor` is built as a program and as a Logos module, which ran
  beside each sequencer of a second run of that zone, `modules/RESULTS.md`);
- the attestation side's monitor against public providers (built and tested on recorded answers: `monitor/attest/`).
  The relayer's Logos module's root imports and LEZ side, and `monitor`'s node view, are built since 23 December 2026:
  with the attestor's module they reach LEZ through `lez_core` and Ethereum through `eth_rpc_module`, in one headless
  Logos Core beside a LEZ v0.4.1 zone we ran ([EVIDENCE](EVIDENCE.md) row 355);
- in the Logos modules (`modules/README.md`, "Left out"; [`modules/LOGOS-CORE-MODULES.md`](../modules/LOGOS-CORE-MODULES.md)):
  Ethereum transactions through Logos Core's own modules beyond the two daemons on a devnet (the monitor's and the
  relayer's sends go through `tx_sender_module`, signed by `keystore_module` through `signer_manager_module`, with
  `--send-via logos`, on anvil only: 7 of 7 equal to the plain path, EVIDENCE rows 119, 120; that needs our patch of
  `eth_rpc_module` 6965f32 for our builder's code generator, a draft upstream PR, and rests on the keystore's and signer
  manager's `configure` being ungated upstream to name our modules custodians; the bridge module's own Ethereum sends,
  user and admin, go through it too since, on anvil and approved at Logos's headless `evm_signer_cli` (EVIDENCE rows
  198, 199), and since 23 December 2026 inside Basecamp, approved in Logos's `evm_signer_ui` (row 356); nothing went to a public network through the send stack, [`modules/results/send-stack-2026-11-14/`](../modules/results/send-stack-2026-11-14/README.md)); LEZ through `lez_core` is
  built for the bridge module's wallet session (its LEZ reads and its private claim and burn, through `lez_core` at
  its merged v0.4 state with a patch of ours, on a devnet: EVIDENCE rows 113, 114) and, with `lez_core` 0.8.1
  unpatched, for the relayer's, `monitor`'s and the attestor's modules, which read the zone's history from a follower
  node `lez_core` runs for the operator (`lez_core` serves blocks only for a sequencer it runs itself; row 355), not
  for the other modules' LEZ reads and sends; verified reads
  beyond the attestation module's (`verified_proxy_module`, built from its source, served that module's reads on public
  Sepolia in `required` mode, and the updater module's light-client data came through `beacon_api_module`,
  [`modules/results/verified-proxy-2026-11-14/`](../modules/results/verified-proxy-2026-11-14/README.md); not the bridge
  module's, the relayer's or the monitor's reads; the proxy serves no devnet and no `eth_getProof`, so storage proofs
  come unverified and the programs check them against a record; the private claim's private execution and proof are the LEZ wallet's: the module builds and checks
  `ClaimPrivately`; the release's Groth16 wrap is the relayer's); A3's gate with its adversary within our own limit of
  0.10 on a running sequencer (`ferrata-updater` is built as a binary and as a Logos module that drives the same daemon with either
  backend, `lez/updater/`, `modules/ferrata_updater_module`: the in-process LEZ chain, or a running LEZ sequencer
  through `lez/updater/sequencer/`'s library, which the module ran inside a headless Logos Core on a crown zone
  following Sepolia, EVIDENCE row 104, and the binary for eight hours, row 99; the gate's
  three daemons are within the limit in process, row 200, and past it on a sequencer, 0.5342, row 361);
- a gas-dropped claim or burn from the mini-app with Logos modules only. The user's round trip, the admin's session and
  the recovery run inside Logos Basecamp with Logos modules only since 23 December 2026 (EVIDENCE row 364,
  [`e2e/runs/bc041-own-1/`](../e2e/runs/bc041-own-1/README.md): real proofs, the vault with RISC Zero's verifier 3.1.0);
  there the user's private account pays its LEZ fees, inside its proofs. A claim or burn that the network's relayer pays
  is proven and sent by a stand-in service, `seqnet-chain` (row 360), because `lez_core`'s send names no other fee payer.
  The earlier runs through that service: rows 102, 103, 113, 114, 125, 126, 199 and 356. In all of them the light
  client's committee is a stand-in. Basecamp cuts a view's call to a core module at 20 s, so the module runs long calls
  as jobs the view polls (an upstream fix in logos-view-module-runtime would make that unnecessary);
- the relayer's module on LEZ's public testnet: it reaches a zone through `lez_core`, which cannot follow that one (its
  sequencer configuration is not published), so there the relayer runs as a program with a LEZ wallet. The checkpoint's
  prover and rule (A)'s collector are in the modules since 23 December 2026 (EVIDENCE row 365, ADR 0080); on a rule (B)
  vault the operator still passes `collect`'s output to the relayer by hand;
- in the attestation program: consumers bound to the root id (the bridge, `ferrata_holdings` and the
  reference consumer still pin an instance). The F.8 full-diff test (`docs/design/attestation.md` §6.5) is built
  (EVIDENCE row 152). Chains of
  EIP-2935 hops are built (up to 32 in one transaction on real Sepolia data, four on mainnet; EVIDENCE row 145);
  a private consumer's proof carrying hops is measured at the x86-64 minimum's shape (at most 2 hops declared there, ADR 0056; EVIDENCE row 298), not on the Apple M1 or a laptop.
- a cost for forging a light-client record ([`trust.md`](trust.md) §2.2, "What a forger loses", design only, added 18
  November 2026): bonded or restaked backing a consumer can require of a record (a co-signature slashed on Ethereum on
  proof that the header is not canonical), and anchoring to Ethereum's FFG finality instead of, or beside, the sync
  committee; sync-committee slashing itself (EIP-7657) is Stagnant upstream and not Ferrata's to build;
- for Logos Blockchain 0.3.5-rc.1 (the node LEZ v0.4.0-rc3 pins, which Logos's devnet runs): the bridge and a t-of-n
  checkpoint over a zone of several sequencers on it (four rc3 sequencers ran a zone on it, [EVIDENCE](EVIDENCE.md)
  row 206), Logos's devnet itself, and following a Bedrock era change (a deployment pins one fork digest). The
  reading itself is built, as a second build of the two checkpoint guests, and ran end to end over an rc3 zone of one
  sequencer and one local validator: the rule (B) checkpoint proven for real, wrapped to Groth16 and accepted by vault
  v5 on a local anvil, both burns released ([`lez/results/v0.4.0-rc3/return-leg/`](../lez/results/v0.4.0-rc3/return-leg/README.md),
  [EVIDENCE](EVIDENCE.md) rows 129, 130); a vault for such a zone runs on Sepolia (the earlier vaults' checkpoint ids
  read the `d480efc6` layout and refuse it): the whole round trip with an rc3 zone we ran (rc3's sequencer and node, one
  validator) through a new vault v5 pinning the second build's `checkpoint_b`, rehearsed on a fork and then live on
  18 Nov 2026 as `crown-live-4` ([EVIDENCE](EVIDENCE.md) rows 141, 142, [`e2e/runs/crown-live-4/`](../e2e/runs/crown-live-4/README.md),
  [`e2e/crown/README.md`](../e2e/crown/README.md)).

Changes in [the v3 specification](design/spec/bridge-spec-v3-changes.md) that the prototypes do not
implement yet:
- rule (A) (D13): Δ_g of 3 h when participation is partial (a deployment parameter);
- inbound (D13), built since: the gas drop, for claims and for burns, on by default (EVIDENCE rows 258, 345, 359, 360; the relayer daemon's sealed credit and its sweep inside the `ferrata` tool's
  private claim ran on LEZ v0.4.0-rc1's sequencer with dev-mode proofs, EVIDENCE row 205); the sealed credit to a private one-time account and its sweep inside
  the private claim ran on LEZ v0.4.0-rc3 with real proofs (EVIDENCE row 124: `ferrata-gasdrop`, crown-driver; the
  gas-drop receipt binding `(N, oneTimeAddress, relayer)` is built and the relayer checks it; refunds drawing on the release cap are in the vault; `ImportRoot` attesting slots 0 and 1, and claims refusing
  `leafIndex >= count`, are in the bridge program).
