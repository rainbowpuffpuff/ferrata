// LEZ v0.4.1 as the explorer reads it (node:test, no browser): v0.4.0's layouts with the one payload that changed —
// sequencer_stake's `Message::InitChannelParams` gains `salt: [u8; 32]` after `channel_id`
// (lez/programs/sequencer_stake/core/src/lib.rs at 34782113) — and the version probe that tells v0.4.1 from v0.4.0:
// both answer getSequencerStatus, only v0.4.1 answers getZoneId (lez/sequencer/service/rpc/src/lib.rs).
// Messages are built here byte by byte from LEZ v0.4.1's Rust definitions, each field's bytes named beside it;
// the blocks and transactions are LEZ v0.4.0's own generated vectors, which v0.4.1 decodes identically (its diff
// changes values — the note keystream, the signatures — not shapes), and LEZ v0.4.1's own generated vectors
// (fixtures/lez-v041-vectors.json: the same shapes, every signature bound to the zone [0x41; 32]), which the
// v0.4.1 decoder must decode to exactly the values LEZ v0.4.1's crates recorded.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join, resolve } from "node:path";
import * as lez041 from "../assets/lez041.js";
import * as lez040 from "../assets/lez040.js";
import { Rpc } from "../assets/rpc.js";
import { plain, field } from "../assets/idl.js";
import { b64decode, hex } from "../assets/util.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = resolve(HERE, "../../../../..");
const fixture = JSON.parse(readFileSync(join(REPO, "deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json"), "utf8"));
// LEZ v0.4.1's own vectors (the generator's `--features lez-041` mode): the same shapes, every signature bound to
// the zone [0x41; 32] each vector names in `zone` (LEZ #1168) — auth_data values, not layouts.
const vectors = JSON.parse(readFileSync(join(REPO, "deploy/testnet/web/wallet/test/fixtures/lez-v041-vectors.json"), "utf8"));

const H = (s) => Uint8Array.from(s.match(/../g).map((x) => parseInt(x, 16)));
const u8 = (n) => [n];
const u32 = (n) => [n & 255, (n >>> 8) & 255, (n >>> 16) & 255, (n >>> 24) & 255];
const u64 = (n) => { const b = []; let x = BigInt(n); for (let i = 0; i < 8; i++) { b.push(Number(x & 255n)); x >>= 8n; } return b; };
const u128 = (n) => { const b = []; let x = BigInt(n); for (let i = 0; i < 16; i++) { b.push(Number(x & 255n)); x >>= 8n; } return b; };
const fill = (byte, n = 32) => new Array(n).fill(byte);
const vec = (items) => [...u32(items.length), ...items]; // a Vec<u8>
const vecOf = (count, encoded) => [...u32(count), ...encoded]; // a Vec<T> of `count` encoded items
const bytes = (...parts) => Uint8Array.from(parts.flat());
const arg = (decoded, name) => decoded.args.find(([n]) => n === name)[1];

// ChannelParams at v0.4.1: v0.4.0's (minimum_sequencer_stake u128, posting_timeframe u32, posting_timeout u32,
// max_block_size u64, finality_depth u64) — unchanged.
const PARAMS = [...u128(149), ...u32(300), ...u32(25), ...u64(1048576), ...u64(35)];

test("v0.4.1 sequencer_stake: InitChannelParams carries salt after channel_id", () => {
  const msg = bytes(u8(4), PARAMS, fill(1), fill(2)); // tag 4 InitChannelParams { params, channel_id: [1; 32], salt: [2; 32] }
  const d = lez041.STAKE_IDL_041.decodeInstruction(msg);
  assert.equal(d.ins.name, "init_channel_params");
  const params = arg(d, "params");
  assert.deepEqual(params.fields.map(([n]) => n),
    ["minimum_sequencer_stake", "posting_timeframe", "posting_timeout", "max_block_size", "finality_depth"]);
  assert.deepEqual(["minimum_sequencer_stake", "posting_timeframe", "posting_timeout", "max_block_size", "finality_depth"]
    .map((n) => plain(field(params, n))), [149, 300, 25, 1048576, 35]);
  assert.equal(hex(arg(d, "channel_id").v ?? Uint8Array.from(plain(arg(d, "channel_id")))), "01".repeat(32), "channel_id");
  assert.equal(hex(arg(d, "salt").v ?? Uint8Array.from(plain(arg(d, "salt")))), "02".repeat(32), "the genesis salt, LEZ #1168");
  // v0.4.0's IDL refuses the same bytes: 32 trailing bytes it does not know. Its reading is unchanged.
  assert.throws(() => lez040.STAKE_IDL_040.decodeInstruction(msg), /left after init_channel_params|byte\(s\) left/);
  // And v0.4.1's IDL refuses v0.4.0's (no salt): the missing field.
  assert.throws(() => lez041.STAKE_IDL_041.decodeInstruction(bytes(u8(4), PARAMS, fill(1))));
});

test("v0.4.1 sequencer_stake: every other variant decodes as v0.4.0's", () => {
  const key = fill(7), acct = fill(9);
  const cases = [
    ["stake", bytes(u8(0), key, u128(500), u8(1), acct)],
    ["unstake_request", bytes(u8(1), key, u128(149), acct)],
    ["finalize_unstake", bytes(u8(2), key)],
    ["slash", bytes(u8(3), key, fill(3), vecOf(1, [...key, ...vec(fill(5, 64))]))],
    ["record_stake", bytes(u8(5), key, acct, u128(149), u8(0))],
    ["track_unstake_request", bytes(u8(6), key, acct, u128(149), acct)],
    ["verify_approvals", bytes(u8(7), fill(2), vec(fill(4, 3)), vecOf(1, [...key, ...u64(99), ...vec(fill(6, 64))]))],
    ["vote_channel_params", bytes(u8(8), key, PARAMS)],
    ["record_channel_params_vote", bytes(u8(9), key, acct, PARAMS)],
    ["withdraw_channel_params_vote", bytes(u8(10), key)],
    ["drop_channel_params_vote", bytes(u8(11), key, acct)],
  ];
  for (const [name, msg] of cases) {
    assert.equal(lez041.STAKE_IDL_041.decodeInstruction(msg).ins.name, name, name);
    assert.equal(lez040.STAKE_IDL_040.decodeInstruction(msg).ins.name, name, `${name}: v0.4.0's reading unchanged`);
  }
});

test("v0.4.1 builtins: v0.4.0's programs, the stake program's IDL reading v0.4.1's", () => {
  // No program was added or removed; the accounts are the same (system_upgrader PDAs, LEZ #946).
  assert.deepEqual(lez041.builtinPrograms("v0.4.1").map(([n]) => n), lez040.builtinPrograms("v0.4.0").map(([n]) => n));
  assert.deepEqual(lez041.builtinPrograms("v0.4.1").map(([, id]) => hex(id)),
                   lez040.builtinPrograms("v0.4.0").map(([, id]) => hex(id)));
  assert.equal(lez041.wantsDeadLetters("v0.4.1"), false, "v0.4.1 keeps v0.4.0's removed dead letters (LEZ #1147)");
  const stake = hex(lez041.systemProgramId("sequencer_stake"));
  assert.equal(lez041.BUILTINS.get(stake).idl, lez041.STAKE_IDL_041);
  for (const [h, entry] of lez040.BUILTINS) {
    if (h === stake) continue;
    assert.equal(lez041.BUILTINS.get(h).idl, entry.idl, `${entry.name}: only the stake program's IDL changes`);
  }
});

test("v0.4.1 decoding: v0.4.0's vectors decode to the same objects through the v0.4.1 codec", () => {
  for (const b of fixture.blocks) {
    const a = lez040.decodeBlock(b64decode(b.json)), c = lez041.decodeBlock(b64decode(b.json));
    assert.deepEqual(c, a, b.name);
    assert.equal(hex(c.computed_hash), hex(a.computed_hash));
  }
  for (const group of ["public", "private"]) {
    for (const v of fixture[group]) {
      const raw = Uint8Array.from(v.lee_transaction.match(/../g).map((x) => parseInt(x, 16)));
      assert.deepEqual(lez041.decodeTransaction(raw), lez040.decodeTransaction(raw), v.name || group);
    }
  }
});

test("v0.4.1's own vectors: the v0.4.1 decoder returns LEZ v0.4.1's recorded values", () => {
  // What LEZ v0.4.1's crates computed (deploy/testnet/web/lez040-vectors --features lez-041): the decoder must give
  // exactly it — hashes, raw encodings, the zone-bound witness auth_data, parts, receipts — not merely what the
  // v0.4.0 decoder gives for the same shapes.
  assert.equal(vectors.lez.tag, "v0.4.1");
  assert.equal(vectors.lez.zone, "41".repeat(32));
  const id = (a) => ({ account_id: H(a.account), program_account_id: H(a.program) });
  for (const group of ["public", "private"]) {
    for (const v of vectors[group]) {
      const tx = lez041.decodeTransaction(b64decode(v.wire));
      assert.equal(hex(tx.hash), v.tx_hash, `${v.name} hash`);
      assert.equal(v.tx_hash, v.wire_hash, `${v.name} the wire hash is the transaction's`);
      assert.equal(hex(tx.raw), v.lee_transaction, `${v.name} wrapper`);
      assert.deepEqual(tx.raw, b64decode(v.wire), `${v.name} the wire is the wrapper`);
      assert.equal(tx.size, H(v.tx).length, `${v.name} inner size`);
      // The private vector records only its next keys (the generator writes no witness_entries for it); the public
      // ones record LEZ v0.4.1's own zone-bound auth_data.
      if (v.witness_entries) {
        assert.deepEqual(tx.witnesses, v.witness_entries.map((e) => ({ auth_data: H(e.auth_data), next: H(e.next) })),
          `${v.name} witness entries: LEZ v0.4.1's own zone-bound auth_data and next keys`);
      }
      assert.deepEqual(tx.witnesses.map((w) => hex(w.next)), v.next_keys, `${v.name} next keys`);
      if (tx.kind === "Public") {
        assert.deepEqual(tx.witnesses.map((w) => w.auth_data.length),
          v.signers.map((s) => BigInt(s.nonce) === 0n ? 129 : 96), `${v.name} a nonce-0 entry carries the initial key`);
        assert.deepEqual(lez041.signerAccounts(tx).map(hex), v.signer_ids, `${v.name} signers`);
        const p = v.parts;
        assert.deepEqual(tx.public_context.actors,
          p.actors.map((a) => ({ ...id(a.actor), authority: a.authority })), `${v.name} actors and authorities`);
        assert.deepEqual(tx.nonces, p.nonces.map(([a, n]) => ({ account: H(a), nonce: BigInt(n) })),
          `${v.name} nonces`);
        assert.deepEqual(tx.execution.root, { to: id(p.to), message: H(p.data) }, `${v.name} root call`);
        assert.deepEqual(tx.execution.fee, p.fee && { payer: H(p.fee.payer), gas_limit: BigInt(p.fee.gas_limit),
          tip: BigInt(p.fee.tip), max_fee: BigInt(p.fee.max_fee) }, `${v.name} fee declaration`);
        assert.deepEqual(tx.admission_evidence, p.evidence.map((e) => e.key ? { kind: "key", public_key: H(e.key) } :
          { kind: "pda", program: H(e.pda.program), seed: H(e.pda.seed) }), `${v.name} admission evidence`);
      } else {
        assert.equal(tx.proof.length, 40, `${v.name} the placeholder proof`);
      }
    }
  }
});

test("v0.4.1's own vectors: the block decodes to LEZ v0.4.1's own hash, transaction hashes and receipts", () => {
  for (const b of vectors.blocks) {
    const block = lez041.decodeBlock(b64decode(b.json));
    assert.equal(hex(b64decode(b.json)), b.borsh, `${b.name} the fixture's borsh is the bytes decoded here`);
    assert.equal(hex(block.header.hash), b.hash, `${b.name} hash`);
    assert.equal(hex(block.computed_hash), b.computed_hash ?? b.hash, `${b.name} computed hash`);
    assert.ok(block.hash_ok, `${b.name} the stored hash is the computed one`);
    assert.deepEqual(block.transactions.map((tx) => hex(tx.hash)), b.tx_hashes ?? [], `${b.name} transaction hashes`);
    assert.deepEqual(block.reverted, b.reverted ?? [], `${b.name} reverted`);
    block.receipts.forEach((r, i) => {
      const want = JSON.parse(vectors.receipts[i].json);
      assert.deepEqual(r, { success: want.success, fee: {
        gas_exec: BigInt(want.fee.gas_exec), gas_stor: BigInt(want.fee.gas_stor),
        fee_base: BigInt(want.fee.fee_base), tip: BigInt(want.fee.tip), refund: BigInt(want.fee.refund),
      } }, `${b.name} receipt ${i}`);
    });
    // Each public transaction in the block is one of the vectors above, signed for the zone, and decodes the same.
    for (const tx of block.transactions) {
      if (tx.kind !== "Public") continue;
      const v = vectors.public.find((x) => x.tx_hash === hex(tx.hash));
      assert.ok(v, `${b.name}: ${hex(tx.hash)} is one of the fixture's public vectors`);
      assert.deepEqual(tx.witnesses, v.witness_entries.map((e) => ({ auth_data: H(e.auth_data), next: H(e.next) })));
    }
  }
});


test("RPC: a zone answer selects v0.4.1, keeps the zone, and decodes with v0.4.0's layouts", async (t) => {
  const methods = [];
  const zone = "ef".repeat(32);
  t.mock.method(globalThis, "fetch", async (_url, init) => {
    const q = JSON.parse(init.body); methods.push(q.method);
    const body = { jsonrpc: "2.0", id: 1 };
    if (q.method === "getSequencerStatus") body.result = { state: "online", height: 7, isOurTurn: true };
    else if (q.method === "getZoneId") body.result = zone;
    else body.result = fixture.blocks[0].json;
    return { status: 200, headers: { get: () => null }, text: async () => JSON.stringify(body) };
  });
  const rpc = new Rpc("http://stub");
  const block = await rpc.block(7);
  assert.equal(await rpc.lezVersion(), "v0.4.1");
  assert.equal(rpc.zone, zone, "the zone the probe read, as the pages may show it");
  assert.equal(await rpc.decoder(), lez041);
  assert.ok(Array.isArray(block.receipts), "v0.4.0's receipts, whose layout v0.4.1 keeps");
  assert.deepEqual(methods, ["getSequencerStatus", "getZoneId", "getBlock"]);
  assert.equal(rpc.cacheKey(7, await rpc.decoder()), "v0.4.1:7", "the v0.4.1 cache is its own");
});

test("RPC: v0.4.1's not-online answer (-31902 on the status) is still told from v0.4.0 by the zone", async (t) => {
  t.mock.method(globalThis, "fetch", async (_url, init) => {
    const q = JSON.parse(init.body);
    const body = { jsonrpc: "2.0", id: 1 };
    if (q.method === "getSequencerStatus") body.error = { code: -31902, message: "Sequencer is not online" };
    else if (q.method === "getZoneId") body.result = "ab".repeat(32);
    else body.result = fixture.blocks[0].json;
    return { status: 200, headers: { get: () => null }, text: async () => JSON.stringify(body) };
  });
  const rpc = new Rpc("http://stub");
  await rpc.block(7);
  assert.equal(await rpc.lezVersion(), "v0.4.1");
});

test("RPC: a getZoneId answer that is no zone id is neither shown nor taken for v0.4.1", async (t) => {
  for (const answer of [null, "ab", { zone: "ef".repeat(32) }, "EF".repeat(32)]) {
    t.mock.method(globalThis, "fetch", async (_url, init) => {
      const q = JSON.parse(init.body);
      const body = { jsonrpc: "2.0", id: 1 };
      if (q.method === "getSequencerStatus") body.result = { state: "online", height: 7, isOurTurn: true };
      else if (q.method === "getZoneId") body.result = answer;
      else body.result = fixture.blocks[0].json;
      return { status: 200, headers: { get: () => null }, text: async () => JSON.stringify(body) };
    });
    const rpc = new Rpc("http://stub");
    assert.equal(await rpc.lezVersion(), "v0.4.0", JSON.stringify(answer));
    assert.equal(rpc.zone, null, `no zone kept for ${JSON.stringify(answer)}`);
    t.mock.restoreAll();
  }
});

test("pages: the stake program's IDL follows the version the rpc named (v0.4.1's, not v0.4.0's)", async (t) => {
  // A minimal DOM for ui.js's el(), as decode040.test.mjs sets up before importing the page modules.
  class FakeNode {
    constructor(text) { this.kids = []; this.text = text; }
    append(...c) { this.kids.push(...c); }
    setAttribute() {}
    addEventListener() {}
    get textContent() { return this.text ?? this.kids.map((k) => k.textContent).join(""); }
    set textContent(v) { this.text = String(v); }
  }
  const saved = { document: globalThis.document, Node: globalThis.Node };
  globalThis.Node = FakeNode;
  globalThis.document = { createElement: () => new FakeNode(), createTextNode: (s) => new FakeNode(s) };
  t.after(() => { globalThis.document = saved.document; globalThis.Node = saved.Node; });
  const { Programs } = await import("../assets/programs.js");
  const stake = lez041.systemProgramId("sequencer_stake");
  const noRpc = { accountView: async () => { throw new Error("no RPC in this test"); } };
  const config = { known_images: {}, programs: [] };
  const v041 = new Programs({ ...noRpc, lezVersion: async () => "v0.4.1" }, config);
  assert.equal((await v041.lookup(stake, hex(stake))).idl, lez041.STAKE_IDL_041,
    "a v0.4.1 network's stake messages decode with v0.4.1's IDL (InitChannelParams with its salt)");
  const v040 = new Programs({ ...noRpc, lezVersion: async () => "v0.4.0" }, config);
  assert.equal((await v040.lookup(stake, hex(stake))).idl, lez040.STAKE_IDL_040,
    "a v0.4.0 network keeps v0.4.0's IDL, unchanged");
  // End to end: the page's own decodeMessage path reads v0.4.1's InitChannelParams, salt and all.
  const msg = bytes(u8(4), PARAMS, fill(1), fill(2));
  const d = await v041.decodeMessage(stake, msg);
  assert.equal(d.decoded.ins.name, "init_channel_params");
  assert.equal(hex(arg(d.decoded, "salt").v ?? Uint8Array.from(plain(arg(d.decoded, "salt")))), "02".repeat(32));
  const old = await v040.decodeMessage(stake, msg);
  assert.equal(old.decoded, null, "v0.4.0's IDL refuses the salt, as on v0.4.0");
});
