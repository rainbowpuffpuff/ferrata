// LEZ v0.4.0 (commit a255b42c): the explorer-compatible decoder for the layouts that changed after rc3.
// Objects keep assets/lez.js's public shape (including snake_case names and inner-transaction hashes). In particular,
// a receipt-bearing block still has `reverted`, while witness entries have auth_data/next instead of signatures.
// Layouts: lez/common/src/block.rs, lee/state_machine/src/transaction_message.rs, public_transaction/,
// privacy_preserving_transaction/, and lee/state_machine/core/src/{circuit_io,execution_state,signing_key}.rs.

import { Reader, DecodeError } from "./borsh.js";
import { sha256 } from "./sha256.js";
import { Idl } from "./idl.js";
import { hex, concat, utf8 } from "./util.js";
import {
  BEDROCK_STATUS, BLOCK_HASH_PREFIX, BUILTINS as RC3_BUILTINS, forPublicPda, builtinProgramId, NATIVE_TOKEN_PROGRAM_ID,
  PROGRAM_LOADER_ID, LOADER_IDL, CLOCK_IDL, FEE_IDL, LEZ_BRIDGE_IDL, signerAccounts as rc3SignerAccounts,
} from "./lez.js";

export * from "./lez.js";
export { DecodeError };

// core/src/program/mod.rs: system_upgrader itself is 0xfd; every other v0.4.0 system program is one of its PDAs,
// not rc3's direct name hashes. Keep both generations in the map because the page modules are shared by both decoders.
const pad32 = (s) => { const b = new Uint8Array(32); b.set(utf8(s)); return b; };
const SYSTEM_UPGRADER_ID = new Uint8Array(32).fill(0xfd);
const SYSTEM_PROGRAM_SEED_PREFIX = pad32("/LEE/SystemUpgrader/v1/Name");

export function systemProgramId(name) {
  if (name === "system_upgrader") return SYSTEM_UPGRADER_ID;
  const seed = sha256(SYSTEM_PROGRAM_SEED_PREFIX, pad32(name));
  return forPublicPda(SYSTEM_UPGRADER_ID, seed);
}

const acctT = "account_id";
const keyT = { array: ["u8", 32] };

// lee/program_loader/src/lib.rs at v0.4.0: rc3's three messages and two more (LEZ #946). A superset of rc3's IDL: the
// loader keeps its 0xfe account on both, rc3 never carries tags 3 and 4, and every rc3 message decodes as before.
export const LOADER_IDL_040 = new Idl({
  name: "program_loader",
  instructions: [
    ...LOADER_IDL.json.instructions,
    { name: "create_header_of", discriminator: [3], args: [{ name: "first_segment", type: acctT }, { name: "image_id", type: "program_id" }, { name: "immutable", type: "bool" }] },
    { name: "assert_mutable", discriminator: [4], args: [] },
  ],
  accounts: LOADER_IDL.json.accounts,
  types: LOADER_IDL.json.types,
});

// lez/programs/sequencer_stake/core/src/lib.rs at v0.4.0 (`Message`, variant order = tag): unstake requests carry no
// `requested_at` and `ChannelParams` has `finality_depth` after `max_block_size` in place of rc3's `exit_delay` (LEZ
// #1026); committee approvals and the votes on channel parameters are new.
const CHANNEL_PARAMS_040 = { kind: "struct", fields: [
  { name: "minimum_sequencer_stake", type: "u128" }, { name: "posting_timeframe", type: "u32" },
  { name: "posting_timeout", type: "u32" }, { name: "max_block_size", type: "u64" }, { name: "finality_depth", type: "u64" },
] };
export const STAKE_IDL_040 = new Idl({
  name: "sequencer_stake",
  instructions: [
    { name: "stake", discriminator: [0], args: [{ name: "sequencer_key", type: keyT }, { name: "amount", type: "u128" }, { name: "has_record", type: "bool" }, { name: "funding", type: acctT }] },
    { name: "unstake_request", discriminator: [1], args: [{ name: "sequencer_key", type: keyT }, { name: "amount", type: "u128" }, { name: "destination", type: acctT }] },
    { name: "finalize_unstake", discriminator: [2], args: [{ name: "sequencer_key", type: keyT }] },
    { name: "slash", discriminator: [3], args: [{ name: "sequencer_key", type: keyT }, { name: "inscription", type: keyT }, { name: "approvals", type: { vec: { defined: "SlashApproval" } } }] },
    { name: "init_channel_params", discriminator: [4], args: [{ name: "params", type: { defined: "ChannelParams" } }, { name: "channel_id", type: keyT }] },
    { name: "record_stake", discriminator: [5], args: [{ name: "sequencer_key", type: keyT }, { name: "ownership", type: acctT }, { name: "amount", type: "u128" }, { name: "has_record", type: "bool" }] },
    { name: "track_unstake_request", discriminator: [6], args: [{ name: "sequencer_key", type: keyT }, { name: "ownership", type: acctT }, { name: "amount", type: "u128" }, { name: "destination", type: acctT }] },
    { name: "verify_approvals", discriminator: [7], args: [{ name: "domain", type: keyT }, { name: "payload", type: { vec: "u8" } }, { name: "approvals", type: { vec: { defined: "CommitteeApproval" } } }] },
    { name: "vote_channel_params", discriminator: [8], args: [{ name: "sequencer_key", type: keyT }, { name: "params", type: { defined: "ChannelParams" } }] },
    { name: "record_channel_params_vote", discriminator: [9], args: [{ name: "sequencer_key", type: keyT }, { name: "ownership", type: acctT }, { name: "params", type: { defined: "ChannelParams" } }] },
    { name: "withdraw_channel_params_vote", discriminator: [10], args: [{ name: "sequencer_key", type: keyT }] },
    { name: "drop_channel_params_vote", discriminator: [11], args: [{ name: "sequencer_key", type: keyT }, { name: "ownership", type: acctT }] },
  ],
  types: [
    { name: "SlashApproval", type: { kind: "struct", fields: [{ name: "signer", type: keyT }, { name: "signature", type: { vec: "u8" } }] } },
    { name: "CommitteeApproval", type: { kind: "struct", fields: [{ name: "signer", type: keyT }, { name: "valid_until", type: "u64" }, { name: "signature", type: { vec: "u8" } }] } },
    { name: "ChannelParams", type: CHANNEL_PARAMS_040 },
  ],
});

// v0.4.0's system programs (lee/state_machine/core/src/program/mod.rs, lez/programs/*/core, signing_key.rs);
// cross-zone messaging and its programs were removed (LEZ #1147). The map serves both generations' pages (rc3's ids
// keep rc3's entries); the loader's shared 0xfe entry takes the superset IDL.
export const BUILTINS = new Map(RC3_BUILTINS);
BUILTINS.set(hex(PROGRAM_LOADER_ID), { id: PROGRAM_LOADER_ID, name: "program loader", idl: LOADER_IDL_040 });
for (const [name, idl] of [["system_upgrader", null], ["clock", CLOCK_IDL], ["fee", FEE_IDL], ["bridge", LEZ_BRIDGE_IDL],
  ["sequencer_stake", STAKE_IDL_040], ["signature", null]]) {
  const id = systemProgramId(name);
  BUILTINS.set(hex(id), { id, name: name.replaceAll("_", " "), idl });
}

/** Whether a page asks the network for cross-zone dead letters: LEZ v0.4.0 removed them and their RPC (LEZ #1147);
 * v0.4.1 keeps v0.4.0's program set (lez041.js). */
export function wantsDeadLetters(version) {
  return version !== "v0.4.0" && version !== "v0.4.1";
}

/** The home and features pages' dead-letter read, gated by the network version; failures leave the row without evidence. */
export function deadLetters(rpc) {
  return rpc.lezVersion().catch(() => null)
    .then((version) => (wantsDeadLetters(version) ? rpc.call("getCrossZoneDeadLetters") : null)).catch(() => null);
}

/** The programs built into a zone of `version`, as the registry page lists them: [name, account id, what it does].
 * v0.4.1's are v0.4.0's (no program added or removed; lez041.js). */
export function builtinPrograms(version) {
  if (version === "v0.4.0" || version === "v0.4.1") {
    return [
      ["native token", NATIVE_TOKEN_PROGRAM_ID, "balances and transfers of the zone's native token"],
      ["program loader", PROGRAM_LOADER_ID, "deploys programs: segments of RISC Zero bytecode and a header naming the image"],
      ["system upgrader", systemProgramId("system_upgrader"), "the system programs' own account: the committee schedules, cancels and installs their upgrades by signed approvals (LEZ #946)"],
      ["clock", systemProgramId("clock"), "the block id and time, ticked by the sequencer as each block's last transaction"],
      ["fee", systemProgramId("fee"), "the fee market: base fees, the block's distribution to the producer"],
      ["bridge", systemProgramId("bridge"), "LEZ's native bridge from Logos Blockchain deposits (genesis allocations come this way)"],
      ["sequencer stake", systemProgramId("sequencer_stake"), "the sequencers' stake, committee approvals and votes on the channel's parameters; a stake is released once its key's removal is final on the Logos Blockchain (LEZ #1026)"],
      ["signature", systemProgramId("signature"), "public accounts' per-nonce Schnorr keys (LEZ #1135)"],
    ];
  }
  return [
    ["native token", NATIVE_TOKEN_PROGRAM_ID, "balances and transfers of the zone's native token"],
    ["program loader", PROGRAM_LOADER_ID, "deploys programs: segments of RISC Zero bytecode and a header naming the image"],
    ["clock", builtinProgramId("clock"), "the block id and time, ticked by the sequencer as each block's last transaction"],
    ["fee", builtinProgramId("fee"), "the fee market: base fees, the block's distribution to the producer"],
    ["bridge", builtinProgramId("bridge"), "LEZ's native bridge from Logos Blockchain deposits (withdrawals disabled in this version)"],
    ["bridge lock", builtinProgramId("bridge_lock"), "locks for LEZ's native bridge"],
    ["sequencer stake", builtinProgramId("sequencer_stake"), "the sequencers' stake"],
    ["cross-zone inbox", builtinProgramId("cross_zone_inbox"), "messages arriving from other zones"],
    ["cross-zone outbox", builtinProgramId("cross_zone_outbox"), "messages leaving for other zones"],
    ["wrapped token", builtinProgramId("wrapped_token"), "LEZ's wrapped-token program"],
  ];
}

const actor = (r) => ({ account_id: r.bytes(32), program_account_id: r.bytes(32) });
const rootCall = (r) => ({ to: actor(r), message: r.bytesVec() });

function authority(r) {
  const t = r.u8();
  if (t === 0) return "none";
  if (t === 1) return "signer";
  throw new DecodeError(`Authority tag ${t}`);
}

const publicContext = (r) => ({
  actors: r.vec((r) => ({ ...actor(r), authority: authority(r) })),
  authorized_accounts: r.vec((r) => r.bytes(32)),
  promotions: r.vec((r) => r.u64()),
  private_signers: r.vec(actor),
});
const nonces = (r) => r.vec((r) => ({ account: r.bytes(32), nonce: r.u128() }));
const feeDeclaration = (r) => ({ payer: r.bytes(32), gas_limit: r.u64(), tip: r.u64(), max_fee: r.u128() });

/** A 33-byte SigningKeyState (currently only the Schnorr discriminant, zero). */
function keyState(r) {
  const state = r.bytes(33);
  if (state[0] !== 0) throw new DecodeError(`SigningKeyState key type ${state[0]}`);
  return state;
}

const evidence = (r) => {
  const t = r.u8();
  if (t === 0) return { kind: "key", public_key: keyState(r) };
  if (t === 1) return { kind: "pda", program: r.bytes(32), seed: r.bytes(32) };
  throw new DecodeError(`PublicAccountEvidence tag ${t}`);
};
const witnesses = (r) => r.vec((r) => ({ auth_data: r.bytesVec(), next: keyState(r) }));

const note = (r) => ({ ciphertext: r.bytesVec(), epk: r.bytesVec() });
const envelope = (r) => ({ from: actor(r), to: actor(r), message: r.bytesVec() });
const delivery = (r) => ({ envelope: envelope(r), grants: r.vec(actor), pda_seeds: r.vec((r) => r.bytes(32)) });
const BOUNDARY = ["PrivateToPublic", "PublicToPrivate", "EndPrivateSubtree", "EndPublicSubtree"];
const boundaryStep = (r) => {
  const t = r.u8();
  if (t > 3) throw new DecodeError(`BoundaryStep tag ${t}`);
  return t < 2 ? { kind: BOUNDARY[t], delivery: delivery(r) } : { kind: BOUNDARY[t] };
};
const privateAction = (r) => ({ nullifier: r.bytes(32), root: r.bytes(32), commitment: r.bytes(32), encrypted_post_state: note(r) });
const window = (r) => ({ from: r.option((r) => r.u64()), to: r.option((r) => r.u64()) });
const imageClaim = (r) => {
  const t = r.u8();
  if (t === 0) return { kind: "Disclosed", account_id: r.bytes(32), image_id: r.bytes(32) };
  if (t === 1) return { kind: "Undisclosed", root: r.bytes(32) };
  throw new DecodeError(`ProgramImageClaim tag ${t}`);
};

const publication = (r) => {
  const t = r.u8();
  if (t === 0) return { kind: "Clear", envelope: envelope(r) };
  if (t === 1) return { kind: "Sealed", commitment: r.bytes(32), note: note(r) };
  throw new DecodeError(`Publication tag ${t}`);
};
const feeFallback = (r) => ({
  nullifier: r.bytes(32), root: r.bytes(32), commitment: r.bytes(32),
  ciphertext: r.bytesVec(), boundary: r.vec(boundaryStep),
});
const provenFee = (r) => ({
  refund_to: r.option((r) => r.bytes(32)),
  tip: r.u64(),
  fallback: r.option(feeFallback),
});
const provenExecution = (r) => ({
  boundary: r.vec(boundaryStep),
  async_messages: r.vec(publication),
  recovery_bindings: r.vec((r) => ({ address: r.bytes(32), note: note(r) })),
  public_root: r.option(rootCall),
  private_actions: r.vec(privateAction),
  validity: { blocks: window(r), timestamps: window(r) },
  program_image_claims: r.vec(imageClaim),
  fee: r.option(provenFee),
});

function readPublic(r) {
  const public_context = publicContext(r);
  const execution = { root: rootCall(r) };
  const nonceList = nonces(r);
  execution.fee = r.option(feeDeclaration);
  return {
    kind: "Public", public_context, execution, nonces: nonceList,
    admission_evidence: r.vec(evidence), witnesses: witnesses(r),
  };
}

function readPrivate(r) {
  const public_context = publicContext(r);
  const execution = provenExecution(r);
  const nonceList = nonces(r);
  // Unlike the public transaction's execution.fee, execution.fee here remains the circuit's ProvenFee.
  const fee = r.option(feeDeclaration);
  const msg = {
    kind: "PrivacyPreserving", public_context, execution, nonces: nonceList, fee,
    admission_evidence: r.vec(evidence), witnesses: witnesses(r), proof: r.bytesVec(),
  };
  return msg;
}

/** One `LeeTransaction`; its hash and raw bytes have exactly the same meaning as in assets/lez.js. */
export function readTransaction(r) {
  const tagAt = r.pos;
  const tag = r.u8();
  const start = r.pos;
  let tx;
  if (tag === 0) tx = readPublic(r);
  else if (tag === 1) tx = readPrivate(r);
  else throw new DecodeError(`LeeTransaction tag ${tag}`);
  tx.size = r.pos - start;
  tx.hash = sha256(r.buf.subarray(start, r.pos));
  tx.raw = r.buf.subarray(tagAt, r.pos);
  return tx;
}

/** `getTransaction`'s base64-decoded borsh, with no trailing bytes accepted. */
export function decodeTransaction(bytes) {
  const r = new Reader(bytes);
  const tx = readTransaction(r);
  r.finish("LeeTransaction");
  return tx;
}

const receipt = (r) => ({
  success: r.bool(),
  fee: { gas_exec: r.u64(), gas_stor: r.u64(), fee_base: r.u128(), tip: r.u128(), refund: r.u128() },
});

/** A v0.4.0 block. Receipts parallel the user transactions; trailing system transactions have no receipt. */
export function decodeBlock(bytes) {
  const r = new Reader(bytes);
  const header = { block_id: r.u64(), prev_block_hash: r.bytes(32), hash: r.bytes(32), timestamp: r.u64() };
  const bodyStart = r.pos;
  const transactions = r.vec(readTransaction);
  const receipts = r.vec(receipt);
  const bodyEnd = r.pos;
  const st = r.u8();
  if (st > 2) throw new DecodeError(`bedrock_status ${st}`);
  r.finish("Block");
  const computed = sha256(BLOCK_HASH_PREFIX, bytes.subarray(0, 40), bytes.subarray(72, 80), bytes.subarray(bodyStart, bodyEnd));
  return {
    header, transactions, receipts,
    reverted: receipts.flatMap((r, i) => r.success ? [] : [i]),
    bedrock_status: BEDROCK_STATUS[st],
    size: bytes.length,
    computed_hash: computed,
    hash_ok: hex(computed) === hex(header.hash),
  };
}

/** `Vec<Block>`, as the live driver's concatenated block list uses it. */
export function decodeBlockList(bytes) {
  const r = new Reader(bytes);
  const n = r.u32();
  const out = [];
  for (let i = 0; i < n; i++) {
    const start = r.pos;
    r.u64(); r.bytes(32); r.bytes(32); r.u64();
    r.vec(readTransaction);
    r.vec(receipt);
    r.u8();
    const block = decodeBlock(bytes.subarray(start, r.pos));
    block.raw = bytes.subarray(start, r.pos);
    out.push(block);
  }
  r.finish("Vec<Block>");
  return out;
}

/**
 * v0.4.0 no longer puts a raw account public key in a witness. Its entries follow the sorted nonce map, which names
 * exactly the signer accounts (public_transaction/witness_set.rs and the stateless transaction check).
 */
export function signerAccounts(tx) {
  // A transaction read by rc3's decoder (the pages share this function) keeps rc3's rule: the witness's public key.
  if (tx.witnesses.length && tx.witnesses[0].public_key) return rc3SignerAccounts(tx);
  return tx.witnesses.map((_, i) => tx.nonces[i].account);
}

export function txSummaryCounts(tx) {
  if (tx.kind === "Public") return {};
  const e = tx.execution;
  return {
    nullifiers: e.private_actions.length,
    commitments: e.private_actions.length + e.async_messages.length,
    boundary: e.boundary.length,
    proof_bytes: tx.proof.length,
  };
}

export { concat };
