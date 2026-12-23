# The mini-app's network session in Logos Basecamp, with Logos modules only (RFP-022 Usability #1, #2; ADR 0079)

No `seqnet-chain` and no other Ferrata process beside Basecamp: LEZ through `lez_core` and the module's own LEZ JSON-RPC
reads, Ethereum through `eth_rpc_module` and `tx_sender_module` (each send approved in `evm_signer_ui`), a release through
`ferrata_relayer_module`. The files here reuse `e2e/basecamp041/` (its `modules-root.sh`, `ops.sh`, `wrap.sh`, and
helpers copied from `roundtrip.mjs`) without changing them.

## D: the public LEZ testnet, read only

    BC041_SOCKETS=/var/tmp/x bash e2e/basecamp041/own/public-open.sh BASECAMP_DEV UI_INSTALL MODULE_LGX_DIR OUT

One headless Basecamp loads `ferrata_bridge_module` (Module Inspector), opens the mini-app's network session at
`https://testnet.lez.logos.co` (a bare LEZ RPC address) with a new phrase the module makes (its words never read by the
test), Ethereum read from a public Sepolia RPC (`BC041_SEPOLIA_RPC`, default `https://rpc.sepolia.ethpandaops.io`:
the view's default, publicnode, answers the vault's older logs with "pruned history unavailable"). The deployment is
found by the zone id; every check is listed. Then the registry, and the positions: the view waits until the module has
read all of the vault's events and all of the zone's blocks since the configuration's, and the burn tree must hold every
burn of the network (20 or more), though none of them is this phrase's. The module's call count is read after the session is
closed: LEZ JSON-RPC and Ethereum JSON-RPC reads only. Nothing is sent. Record: `records/d-public-open/` (with the
output of `scripts/live-testnet041.py --text` read minutes later).

## A to C: the user's and the admin's run on a LEZ v0.4.1 sequencer

    e2e/basecamp041/run.sh root ROOT LGX_DIR...          # the modules root, as for e2e/basecamp041
    e2e/basecamp041/own/run.sh NAME TOOLS BUNDLE          # BC041_* as run.sh's header says; TOOLS without seqnet-chain

`hook.sh` (the round trip's hook): the CI hook's fork of Sepolia (anvil), zone and vault (RISC Zero's verifier 3.1.0
kept: real proofs); two throwaway phrases made here (`phrase.py`), files 600 in the key directory; the LEZ
configuration's admin and freeze authority the admin phrase's public /1 and /2; the operator's own deposit (printed by
`ferrata deposit --from`, sent from anvil's unlocked dev account 3), Init, Register, ImportRoot; `FERRATA_DEPLOYMENT`
for the zone; native LEZ for the user (public /0, private /0) and the admin (public /0) from the zone's faucet. Before the
user comes, the operator claims its deposit and burns part of it: the zone's first burn is not the user's, so a burn's
place in the zone's tree and the user's own counter are different numbers.

Logos Core's Ethereum endpoint is `eth-front.py`, a small front before anvil: every request goes to anvil as it comes,
except `eth_getBlockByHash` for the block the run's attested record binds. A fork writes a zero state root into its
blocks, so the stand-in committee attests the block with its real state root, whose hash anvil does not know; the front
answers with that header, and the module checks that it hashes to the record's hash. The relayer module and the run's
own checks read anvil itself.

The UI test framework waits 15 s for a new Basecamp's inspector. On a busy machine that can be too short, so a Basecamp
that is not up by then is started again (nothing has been done in it yet); a step that failed is not tried again.

`run.mjs` in Basecamp 1, each user step a click in the mini-app:

- Basecamp's set-up: signing roles, `eth_rpc_module` at anvil, the Ethereum keys into `keystore_module`
  (`evm_keystore_cli`), `lez_core.create_new` and `restore_storage` from the user's phrase, `ferrata_relayer_module`
  started, `wallet host`.
- The user opens the network session with the phrase (typed into the view's phrase field), connects, reads the
  registry, deposits twice (to the private account; to public /0), each sent by `tx_sender_module` and approved in
  `evm_signer_ui`; the operator imports; the private claim and the private burn are approved in the view, then proven
  and sent by `lez_core`; the plaintext claim and the public burn are signed by the module; a LEZ admin call from the
  user's phrase is refused before anything is signed; the checkpoint is proven for real and submitted and finalized by
  `ferrata_relayer_module`; the private burn is released through it, and the relayer's own request to withdraw the fee
  the release credited it (`claimOwed`) is approved when it comes.
- The admin opens a session with the admin phrase: LEZ SetCap, Freeze, its lift and Tick, each prepared, shown,
  approved in the view, then signed by the module; Pause refused (no watcher); the vault's freeze and lift through
  `tx_sender_module`.
- The module's call count: only `lez_core`, `eth_rpc_module`, `tx_sender_module`, `ferrata_relayer_module` and its LEZ
  JSON-RPC calls.

`recover.mjs` in Basecamp 2 (new, empty user directory and HOME): `lez_core` set up from the phrase again, the session
opened with it; both deposits claimed, both burns found, the private one released; the registry as the admin left it.

Records: `e2e/runs/NAME/`. The run of record is [`e2e/runs/bc041-own-1/`](../../runs/bc041-own-1/README.md) (scrubbed: no
machine path, key, phrase or password), checked by `scripts/verify.py basecamp041-logos-modules-only`. It passed in one go on
23 December 2026: 23 of 23 steps, then the recovery's 6 of 6 (EVIDENCE row 364).
