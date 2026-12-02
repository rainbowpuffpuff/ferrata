// LEZ v0.4.1 (commit 34782113): the explorer decoder for the tag. v0.4.1 changes no transaction or block layout
// against v0.4.0 (lez040.js): the note keystream is keyed by the post-state's commitment instead of its nullifier
// and signatures are bound to the zone (LEZ #1165, #1168) — ciphertext and auth_data values, not shapes — so
// every decoder and re-export below is lez040.js's. What v0.4.1 adds on the wire is the `getZoneId` read
// (lez/sequencer/service/rpc/src/lib.rs), by which a v0.4.1 network is told from a v0.4.0 one, and `salt: [u8; 32]`
// after `channel_id` in sequencer_stake's `Message::InitChannelParams` and `SequencerStakeConfig`
// (lez/programs/sequencer_stake/core/src/lib.rs), which changes how that program's messages decode.

import { Idl } from "./idl.js";
import { STAKE_IDL_040, systemProgramId as systemProgramId040, BUILTINS as BUILTINS_040 } from "./lez040.js";
import { hex } from "./util.js";

export * from "./lez040.js";

const keyT = { array: ["u8", 32] };

// lez/programs/sequencer_stake/core/src/lib.rs at v0.4.1: v0.4.0's `Message` with `InitChannelParams` carrying the
// genesis `salt: [u8; 32]` after `channel_id` (LEZ #1168: committee approvals bind the channel id and the salt).
// Every other variant is v0.4.0's (the tag's other stake change, `SequencerKey::new` refusing small-order keys, is
// a check on values, not a layout).
export const STAKE_IDL_041 = new Idl({
  name: "sequencer_stake",
  instructions: STAKE_IDL_040.json.instructions.map((ins) =>
    ins.name === "init_channel_params"
      ? { ...ins, args: [...ins.args, { name: "salt", type: keyT }] }
      : ins),
  types: STAKE_IDL_040.json.types,
});

// v0.4.1's built-in programs are v0.4.0's (no program added or removed), with the stake program's IDL reading
// v0.4.1's `InitChannelParams`.
export const BUILTINS = new Map(BUILTINS_040);
BUILTINS.set(hex(systemProgramId040("sequencer_stake")), {
  id: systemProgramId040("sequencer_stake"), name: "sequencer stake", idl: STAKE_IDL_041,
});
