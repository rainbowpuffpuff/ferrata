// LEZ v0.4.0's built-in programs as the explorer reads them (node:test, no browser): the sequencer_stake messages with
// v0.4.0's ChannelParams (finality_depth, LEZ #1026), the program loader's CreateHeaderOf and AssertMutable (LEZ #946),
// no cross-zone dead letters asked of a v0.4.0 network and no removed program listed (LEZ #1147); rc3 unchanged.
// Messages are built here byte by byte from LEZ v0.4.0's Rust definitions (lez/programs/sequencer_stake/core/src/lib.rs,
// lee/program_loader/src/lib.rs at a255b42c), each field's bytes named beside it.
import test from "node:test";
import assert from "node:assert/strict";
import * as lez from "../assets/lez040.js";
import * as rc3 from "../assets/lez.js";
import { plain, field } from "../assets/idl.js";
import { hex } from "../assets/util.js";

const u8 = (n) => [n];
const u32 = (n) => [n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255];
const u64 = (n) => { const b = []; let x = BigInt(n); for (let i = 0; i < 8; i++) { b.push(Number(x & 255n)); x >>= 8n; } return b; };
const u128 = (n) => { const b = []; let x = BigInt(n); for (let i = 0; i < 16; i++) { b.push(Number(x & 255n)); x >>= 8n; } return b; };
const fill = (byte, n = 32) => new Array(n).fill(byte);
const vec = (items) => [...u32(items.length), ...items]; // a Vec<u8>
const vecOf = (count, encoded) => [...u32(count), ...encoded]; // a Vec<T> of `count` encoded items
const bytes = (...parts) => Uint8Array.from(parts.flat());
const arg = (decoded, name) => decoded.args.find(([n]) => n === name)[1];

// ChannelParams at v0.4.0: minimum_sequencer_stake u128, posting_timeframe u32, posting_timeout u32, max_block_size
// u64, finality_depth u64 (LEZ's local.json values).
const PARAMS_040 = [...u128(149), ...u32(300), ...u32(25), ...u64(1048576), ...u64(35)];

test("v0.4.0 sequencer_stake: InitChannelParams carries finality_depth after max_block_size", () => {
  const msg = bytes(u8(4), PARAMS_040, fill(1)); // tag 4 InitChannelParams { params, channel_id: [1; 32] }
  const d = lez.STAKE_IDL_040.decodeInstruction(msg);
  assert.equal(d.ins.name, "init_channel_params");
  const params = arg(d, "params");
  assert.deepEqual(params.fields.map(([n]) => n),
    ["minimum_sequencer_stake", "posting_timeframe", "posting_timeout", "max_block_size", "finality_depth"]);
  assert.deepEqual(["minimum_sequencer_stake", "posting_timeframe", "posting_timeout", "max_block_size", "finality_depth"]
    .map((n) => plain(field(params, n))), [149, 300, 25, 1048576, 35]);
  assert.equal(hex(arg(d, "channel_id").v ?? Uint8Array.from(plain(arg(d, "channel_id")))), "01".repeat(32));
  // rc3's IDL reads the same tag with exit_delay in max_block_size's place: on v0.4.0 bytes it is not v0.4.0's reading.
  const asRc3 = rc3.STAKE_IDL.decodeInstruction(bytes(u8(4), [...u128(149), ...u32(300), ...u32(25), ...u64(7), ...u64(1048576)], fill(1)));
  assert.equal(plain(field(arg(asRc3, "params"), "exit_delay")), 7);
  assert.equal(field(arg(asRc3, "params"), "finality_depth"), undefined);
});

test("v0.4.0 sequencer_stake: every variant decodes in LEZ's order, the rc3-only fields gone", () => {
  const key = fill(7), acct = fill(9);
  const cases = [
    ["stake", bytes(u8(0), key, u128(500), u8(1), acct)], // sequencer_key, amount, has_record, funding
    ["unstake_request", bytes(u8(1), key, u128(149), acct)], // no requested_at on v0.4.0
    ["finalize_unstake", bytes(u8(2), key)],
    ["slash", bytes(u8(3), key, fill(3), vecOf(1, [...key, ...vec(fill(5, 64))]))], // approvals: [{signer, signature}]
    ["init_channel_params", bytes(u8(4), PARAMS_040, fill(1))],
    ["record_stake", bytes(u8(5), key, acct, u128(149), u8(0))],
    ["track_unstake_request", bytes(u8(6), key, acct, u128(149), acct)], // no requested_at on v0.4.0
    ["verify_approvals", bytes(u8(7), fill(2), vec(fill(4, 3)), vecOf(1, [...key, ...u64(99), ...vec(fill(6, 64))]))],
    ["vote_channel_params", bytes(u8(8), key, PARAMS_040)],
    ["record_channel_params_vote", bytes(u8(9), key, acct, PARAMS_040)],
    ["withdraw_channel_params_vote", bytes(u8(10), key)],
    ["drop_channel_params_vote", bytes(u8(11), key, acct)],
  ];
  for (const [name, msg] of cases) assert.equal(lez.STAKE_IDL_040.decodeInstruction(msg).ins.name, name, name);
  const approval = arg(lez.STAKE_IDL_040.decodeInstruction(cases[7][1]), "approvals");
  assert.equal(plain(field(approval.v ? approval.v[0] : approval.items[0], "valid_until")), 99);
  // rc3's unstake request still has requested_at: the v0.4.0 bytes are one u64 short for it.
  assert.throws(() => rc3.STAKE_IDL.decodeInstruction(cases[1][1]));
  assert.throws(() => rc3.STAKE_IDL.decodeInstruction(cases[8][1]), /discriminator 8/);
});

test("v0.4.0's sequencer_stake account takes v0.4.0's IDL, rc3's keeps rc3's", () => {
  assert.equal(lez.BUILTINS.get(hex(lez.systemProgramId("sequencer_stake"))).idl, lez.STAKE_IDL_040);
  assert.equal(lez.BUILTINS.get(hex(rc3.builtinProgramId("sequencer_stake"))).idl, rc3.STAKE_IDL);
  assert.equal(rc3.BUILTINS.get(hex(rc3.builtinProgramId("sequencer_stake"))).idl, rc3.STAKE_IDL);
});

test("v0.4.0 program loader: CreateHeaderOf (tag 3) and AssertMutable (tag 4); rc3's messages as before", () => {
  const imageWords = fill(0xab); // ProgramId = [u32; 8], 32 bytes
  const createOf = bytes(u8(3), fill(0x11), imageWords, u8(1)); // first_segment, image_id, immutable
  const d = lez.LOADER_IDL_040.decodeInstruction(createOf);
  assert.equal(d.ins.name, "create_header_of");
  assert.equal(hex(arg(d, "image_id").v), "ab".repeat(32));
  assert.equal(plain(arg(d, "immutable")), true);
  assert.equal(lez.LOADER_IDL_040.decodeInstruction(bytes(u8(4))).ins.name, "assert_mutable");
  assert.throws(() => rc3.LOADER_IDL.decodeInstruction(createOf), /discriminator 3/);
  // The loader's 0xfe account is the same on both: the shared map takes the superset, which reads rc3's tags 0-2 alike.
  assert.equal(lez.BUILTINS.get(hex(rc3.PROGRAM_LOADER_ID)).idl, lez.LOADER_IDL_040);
  const create = bytes(u8(1), fill(0x22), u8(0)); // CreateHeader { first_segment, immutable }
  assert.deepEqual(lez.LOADER_IDL_040.decodeInstruction(create).args.map(([n, x]) => [n, plain(x)]),
    rc3.LOADER_IDL.decodeInstruction(create).args.map(([n, x]) => [n, plain(x)]));
});

test("no cross-zone dead letters asked of a v0.4.0 network; rc3 (or an unread version) as before", () => {
  assert.equal(lez.wantsDeadLetters("v0.4.0"), false);
  assert.equal(lez.wantsDeadLetters("v0.4.0-rc3"), true);
  assert.equal(lez.wantsDeadLetters(null), true);
});

test("the registry's built-in programs: v0.4.0's system accounts without the removed programs; rc3's list unchanged", () => {
  const v040 = lez.builtinPrograms("v0.4.0"), old = lez.builtinPrograms("v0.4.0-rc3");
  const names = (l) => l.map(([n]) => n);
  for (const removed of ["bridge lock", "cross-zone inbox", "cross-zone outbox", "wrapped token"]) {
    assert.ok(!names(v040).includes(removed), removed);
    assert.ok(names(old).includes(removed), removed);
  }
  assert.deepEqual(names(old), ["native token", "program loader", "clock", "fee", "bridge", "bridge lock", "sequencer stake",
    "cross-zone inbox", "cross-zone outbox", "wrapped token"]);
  for (const [name, id] of v040) {
    if (["native token", "program loader"].includes(name)) continue;
    assert.equal(hex(id), hex(lez.systemProgramId(name.replaceAll(" ", "_"))), name);
  }
  assert.equal(hex(v040.find(([n]) => n === "system upgrader")[1]), "fd".repeat(32));
  for (const [name, id] of old.filter(([n]) => !["native token", "program loader"].includes(n))) {
    assert.equal(hex(id), hex(rc3.builtinProgramId(name.replaceAll(" ", "_").replace("cross-zone_", "cross_zone_"))), name);
  }
});

// A minimal DOM for ui.js's el(), as test/decode040.test.mjs installs it.
function fakeDom(t) {
  class FakeNode {
    constructor(text) { this.kids = []; this.text = text; this.attributes = {}; }
    append(...c) { this.kids.push(...c); }
    setAttribute(name, value) { this.attributes[name] = value; }
    addEventListener() {}
    get textContent() { return this.text ?? this.kids.map((k) => k.textContent).join(""); }
    set textContent(v) { this.text = String(v); }
  }
  const saved = { document: globalThis.document, Node: globalThis.Node };
  globalThis.Node = FakeNode;
  globalThis.document = { createElement: () => new FakeNode(), createTextNode: (s) => new FakeNode(s) };
  t.after(() => { globalThis.document = saved.document; globalThis.Node = saved.Node; });
}

test("features: the cross-zone row says removed on a v0.4.0 network and keeps rc3's text and dead letters on rc3", async (t) => {
  fakeDom(t);
  const { features } = await import("../assets/features.js");
  const row = (receipts, deadLetters) => {
    const block = { header: { block_id: 7n }, transactions: [], reverted: [], receipts, bedrock_status: "Pending" };
    return features({ view: [block], head: 7, fee: null, ids: null, deadLetters, config: { programs: [] } })
      .find((f) => f.name === "Cross-zone messages");
  };
  const v040 = row([], null);
  assert.match(v040.what, /LEZ v0\.4\.0 has no messages between zones/);
  assert.equal(v040.live.textContent, "removed in LEZ v0.4.0");
  assert.equal(v040.sources[0].attributes.href, "https://github.com/logos-blockchain/logos-execution-zone/pull/1147");
  const old = row(undefined, { total_retired: 2, retained: [1] });
  assert.match(old.what, /^Inbox and outbox programs for messages between zones are in the code/);
  assert.equal(old.live.textContent, "dead letters: 2 retired, 1 retained");
});

test("activity: a v0.4.0 CreateHeaderOf reads as a deployment naming its image id; AssertMutable as a check", async (t) => {
  fakeDom(t);
  const { activityOf } = await import("../assets/activity.js");
  const text = (a) => a.parts.map((p) => (typeof p === "string" ? p : p.textContent)).join("");
  const at = fill(0x33);
  const tx = { kind: "Public", witnesses: [], entries: [], public_context: { actors: [] }, nonces: [],
    execution: { root: { to: { account_id: Uint8Array.from(at), program_account_id: rc3.PROGRAM_LOADER_ID }, message: new Uint8Array(0) } } };
  const loader = (message) => ({
    decodeMessage: async () => ({ info: { name: "program loader", kind: "builtin", idl: lez.LOADER_IDL_040 },
      decoded: lez.LOADER_IDL_040.decodeInstruction(message) }),
    info: async () => ({ name: null }),
  });
  const block = { reverted: [], transactions: [tx] };
  const created = text(await activityOf(tx, block, 0, loader(bytes(u8(3), fill(0x11), fill(0xab), u8(1))), { native: { symbol: "LGO", decimals: 9 } }));
  assert.match(created, / deployed a program at .* with the image id it named, 0x(ab){32}/);
  const checked = text(await activityOf(tx, block, 0, loader(bytes(u8(4))), { native: { symbol: "LGO", decimals: 9 } }));
  assert.match(checked, / checked that the program at .* can still be updated/);
});
