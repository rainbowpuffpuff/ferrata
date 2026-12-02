// LEZ v0.4.1's own vectors (node --test, no network): deploy/testnet/web/wallet/test/fixtures/lez-v041-vectors.json,
// made by deploy/testnet/web/lez040-vectors in its v0.4.1 mode (`--features lez-041`) on the build machine, where LEZ
// v0.4.1's own crates computed every value: three public and one privacy-preserving transaction signed for the zone
// [0x41; 32] (each vector's `zone`, LEZ #1168), their keyed hashes (`message_with_keys`), witness entries,
// transaction and wire encodings and hashes, a key tree, and a block with receipts. Every value below is re-derived
// with this wallet's own code (lez041.js) and held to LEZ's answer, as conformance040.test.mjs holds the v0.4.0 codec
// to lez-v040-vectors.json. The negative checks pin the zone in: the same messages with the zone set to zeros, or
// signed the way v0.4.0 signed (its `/LEE/v0.3/KeyedMessage/...` prefix, no zone), give none of LEZ's values and
// verify none of LEZ's signatures. The layout checks against LEZ's source-test known answers stay in
// conformance041.test.mjs; the two files share no constants.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as lez from '../lez041.js';
import * as v040 from '../lez040.js';
import { base64, sha256, schnorr } from '../vendor/noble.js';

const H = lez.unhex;
const Z0 = new Uint8Array(32);
const AUX = new Uint8Array(32).fill(9);
const fixture = JSON.parse(readFileSync(
  fileURLToPath(new URL('./fixtures/lez-v041-vectors.json', import.meta.url)), 'utf8'));

const zoneOf = (v) => H(v.zone);
/** v0.4.1's keyed prefix for a domain, padded to 32 bytes as LEZ's `KEYED_PREFIX` consts are. */
function keyedPrefix(domain) {
  const p = new Uint8Array(32);
  p.set(new TextEncoder().encode(`/LEE/v0.4/KeyedMessage/${domain === 'privacy' ? 'Privacy' : 'Public'}/`));
  return p;
}

/** The fixture's `parts`, as lez040.js `encodeMessage` takes them (the generator's `public_vector`). */
function partsMessage(parts) {
  const actor = (a) => ({ account: H(a.account), program: H(a.program) });
  return {
    actors: parts.actors.map((a) => ({ actor: actor(a.actor), authority: a.authority })),
    promotions: parts.promotions.map(BigInt), privateSigners: parts.private_signers.map(actor),
    to: actor(parts.to), data: H(parts.data), nonces: parts.nonces.map(([id, n]) => [H(id), BigInt(n)]),
    fee: parts.fee && { payer: H(parts.fee.payer), gasLimit: BigInt(parts.fee.gas_limit),
      tip: BigInt(parts.fee.tip), maxFee: BigInt(parts.fee.max_fee) },
    evidence: parts.evidence.map((e) => e.key ? { key: H(e.key) } : {
      pda: { program: H(e.pda.program), seed: H(e.pda.seed) },
    }),
  };
}

/** The signature and public key at the end of a witness entry's auth_data (an initial key may precede them). */
function authTail(auth) {
  return { signature: auth.subarray(-96, -32), pk: auth.subarray(-32) };
}

test('the fixture is LEZ v0.4.1\'s, every vector naming its zone', () => {
  assert.equal(fixture.lez.tag, 'v0.4.1');
  assert.equal(fixture.lez.commit, '347821138');
  assert.equal(fixture.lez.zone, '41'.repeat(32));
  // the counts the generator writes, so that no loop below can pass by having nothing to check
  assert.equal(fixture.public.length, 3);
  assert.equal(fixture.private.length, 1);
  assert.ok(fixture.keys.nodes.length > 0 && fixture.blocks.length > 0 && fixture.receipts.length > 0);
  for (const v of [...fixture.public, ...fixture.private]) {
    assert.equal(v.zone, fixture.lez.zone, `${v.name}: signed for the fixture's one zone`);
    assert.equal(zoneOf(v).length, 32);
  }
});

test('key tree: every secret, per-nonce key/state and account id LEZ v0.4.1 derived', () => {
  for (const expected of fixture.keys.nodes) {
    const node = lez.deriveNode(H(fixture.keys.seed), lez.parsePath(expected.path));
    assert.equal(lez.hex(node.secret), expected.secret, expected.path);
    assert.equal(lez.hex(node.accountId), expected.account_id.hex, expected.path);
    assert.equal(lez.idToString(node.accountId), expected.account_id.base58, expected.path);
    assert.equal(lez.hex(lez.initialKey(node.secret)), expected.initial_key, expected.path);
    for (const k of expected.keys) {
      const nonce = BigInt(k.nonce), pair = lez.signingKey(node.secret, nonce);
      assert.equal(lez.hex(pair.sk), k.sk, `${expected.path}@${nonce}`);
      assert.equal(lez.hex(pair.pk), k.pk, `${expected.path}@${nonce}`);
      assert.equal(lez.hex(lez.keyCommitment(pair.pk)), k.key_commitment, `${expected.path}@${nonce}`);
      assert.equal(lez.hex(lez.keyState(node.secret, nonce)), k.key_state, `${expected.path}@${nonce}`);
    }
  }
});

test('every public vector: the message, its hash, and the zone-bound keyed hash LEZ v0.4.1 signed', () => {
  for (const v of fixture.public) {
    const zone = zoneOf(v);
    const message = lez.encodeMessage(partsMessage(v.parts));
    assert.equal(lez.hex(message), v.message, `${v.name} message`);
    // v0.4.1 keeps v0.4.0's ordinary message domain (only the keyed prefixes moved to v0.4 and grew the zone).
    const prefix = new Uint8Array(32); prefix.set(new TextEncoder().encode('/LEE/v0.3/Message/Public/'));
    assert.deepEqual(lez.messageHash(message, 'public'), sha256(lez.concat(prefix, message)), `${v.name} hash`);
    const next = v.next_keys.map(H);
    const keyed = lez.messageWithKeys(message, zone, next, 'public');
    assert.equal(lez.hex(keyed), v.message_with_keys, `${v.name} keyed hash`);
    assert.deepEqual(keyed, sha256(lez.concat(keyedPrefix('public'), zone, lez.messageHash(message, 'public'), ...next)),
      `${v.name} the layout LEZ v0.4.1 hashes`);
    // Not for another chain: zeros (LEZ's default zone), another zone, and v0.4.0's unbound value are all wrong.
    assert.notEqual(lez.hex(lez.messageWithKeys(message, Z0, next, 'public')), v.message_with_keys,
      `${v.name} zeros zone`);
    assert.notEqual(lez.hex(lez.messageWithKeys(message, new Uint8Array(32).fill(0x5a), next, 'public')),
      v.message_with_keys, `${v.name} another zone`);
    assert.notEqual(lez.hex(v040.messageWithKeys(message, next, 'public')), v.message_with_keys,
      `${v.name} not v0.4.0's prefix without a zone`);
  }
});

test('every public vector: each witness entry signs that keyed hash, and no other value', () => {
  for (const v of fixture.public) {
    const zone = zoneOf(v);
    const message = H(v.message);
    const next = v.next_keys.map(H);
    const keyed = lez.messageWithKeys(message, zone, next, 'public');
    const zeros = lez.messageWithKeys(message, Z0, next, 'public');
    const unbound = v040.messageWithKeys(message, next, 'public');
    v.witness_entries.forEach((e, i) => {
      const auth = H(e.auth_data);
      assert.deepEqual(H(e.next), next[i], `${v.name} entry ${i} next key`);
      const { signature, pk } = authTail(auth);
      assert.deepEqual(pk, lez.signingKey(H(v.signers[i].secret), BigInt(v.signers[i].nonce)).pk,
        `${v.name} entry ${i} signs with the nonce's key`);
      assert.ok(lez.verify(signature, keyed, pk), `${v.name} entry ${i} over the zone-bound hash`);
      // A transaction made for this chain verifies on no other: not over the zeros zone, not over v0.4.0's value.
      assert.equal(lez.verify(signature, zeros, pk), false, `${v.name} entry ${i} not over the zeros zone`);
      assert.equal(lez.verify(signature, unbound, pk), false, `${v.name} entry ${i} not over v0.4.0's unbound hash`);
      assert.equal(schnorr.verify(signature, keyed, pk), true, `${v.name} entry ${i} BIP-340 itself`);
    });
  }
});

test('every public vector: the transaction and wire re-encoded from the parts, signatures and all', () => {
  for (const v of fixture.public) {
    const message = lez.encodeMessage(partsMessage(v.parts));
    const entries = v.witness_entries.map((e) => ({ auth_data: H(e.auth_data), next: H(e.next) }));
    const tx = lez.encodePublicTransaction(message, entries);
    assert.equal(lez.hex(tx), v.tx, `${v.name} transaction`);
    assert.equal(lez.hex(sha256(tx)), v.tx_hash, `${v.name} transaction hash`);
    assert.equal(v.tx_hash, v.wire_hash, `${v.name} the wire hash is the transaction's`);
    assert.equal(lez.hex(lez.concat(Uint8Array.of(0), tx)), v.lee_transaction, `${v.name} LeeTransaction`);
    assert.equal(base64.encode(H(v.lee_transaction)), v.wire, `${v.name} wire`);
    const wrapped = lez.wrapPublic(tx);
    assert.equal(wrapped.wire, v.wire);
    assert.equal(wrapped.hash, v.tx_hash);
    const decoded = lez.decodeWire(v.wire);
    assert.equal(decoded.kind, 'public');
    assert.equal(decoded.hash, v.tx_hash);
    assert.deepEqual(decoded.tx.bytes, tx, `${v.name} decoded bytes`);
    assert.deepEqual(decoded.tx.messageBytes, message, `${v.name} decoded message`);
    assert.deepEqual(decoded.tx.entries, entries, `${v.name} decoded witness`);
    assert.deepEqual(lez.decodePublicTransaction(tx).entries, entries);
  }
});

test('the wallet builds the vector\'s own transfer for its zone, byte for byte', () => {
  const v = fixture.public.find((x) => x.name === 'transfer-nonce0');
  const t = lez.decodeWire(v.wire).tx;
  const transfer = lez.nativeTransferOf(t);
  const secret = H(v.signers[0].secret);
  const built = lez.buildTransfer({
    from: { secret, accountId: lez.publicAccountId(secret) }, to: transfer.to, toKey: t.evidence[0].key,
    amount: transfer.amount, nonce: BigInt(v.signers[0].nonce), gasLimit: t.fee.gasLimit, tip: t.fee.tip,
    maxFee: t.fee.maxFee, aux: AUX, zone: zoneOf(v),
  });
  assert.deepEqual(built.messageBytes, H(v.message), 'the message LEZ v0.4.1 built');
  assert.equal(built.messageWithKeys, v.message_with_keys, 'the keyed hash LEZ v0.4.1 signed');
  // The same builder without the zone has nothing to sign and refuses, as on v0.4.0 it cannot.
  assert.throws(() => lez.buildTransfer({
    from: { secret, accountId: lez.publicAccountId(secret) }, to: transfer.to, toKey: t.evidence[0].key,
    amount: transfer.amount, nonce: 0n, gasLimit: t.fee.gasLimit, tip: t.fee.tip, maxFee: t.fee.maxFee, aux: AUX,
  }), /zone id is 32 bytes/);
});

test('the private vector: its keyed hash is the zone\'s, and its encodings are LEZ v0.4.1\'s', () => {
  for (const v of fixture.private) {
    const zone = zoneOf(v);
    const d = lez.decodeWire(v.wire);
    assert.equal(d.kind, 'private');
    assert.equal(lez.hex(d.tx.bytes), v.tx, `${v.name} transaction`);
    assert.equal(d.hash, v.tx_hash);
    assert.equal(d.hash, v.wire_hash);
    assert.equal(lez.hex(lez.concat(Uint8Array.of(1), d.tx.bytes)), v.lee_transaction, `${v.name} LeeTransaction`);
    assert.equal(base64.encode(H(v.lee_transaction)), v.wire, `${v.name} wire`);
    const next = v.next_keys.map(H);
    assert.equal(lez.hex(lez.messageWithKeys(d.tx.messageBytes, zone, next, 'privacy')), v.message_with_keys,
      `${v.name} keyed hash for the zone`);
    // The privacy keyed prefix is its own, and neither the zeros zone nor v0.4.0's unbound value is LEZ's.
    assert.deepEqual(lez.messageWithKeys(d.tx.messageBytes, zone, next, 'privacy'),
      sha256(lez.concat(keyedPrefix('privacy'), zone, lez.messageHash(d.tx.messageBytes, 'privacy'), ...next)));
    assert.notEqual(lez.hex(lez.messageWithKeys(d.tx.messageBytes, Z0, next, 'privacy')), v.message_with_keys);
    assert.notEqual(lez.hex(v040.messageWithKeys(d.tx.messageBytes, next, 'privacy')), v.message_with_keys);
    // The fixture records no witness_entries for the private vector, but its signature is in the transaction: it
    // verifies over the keyed hash for the zone (and not over the zeros zone), with the key it carries.
    assert.equal(d.tx.entries.length, next.length, `${v.name} one witness entry per next key`);
    assert.ok(d.tx.entries.length > 0);
    for (const e of d.tx.entries) {
      const { signature, pk } = authTail(e.auth_data);
      assert.ok(lez.verify(signature, lez.messageWithKeys(d.tx.messageBytes, zone, next, 'privacy'), pk),
        `${v.name} the witness signature over the zone-bound hash`);
      assert.equal(lez.verify(signature, lez.messageWithKeys(d.tx.messageBytes, Z0, next, 'privacy'), pk), false,
        `${v.name} not over the zeros zone`);
    }
    assert.equal(d.tx.proofSize, 40, 'the placeholder proof');
  }
});

function expectedReceipt(r) {
  const parsed = lez.parseJsonBig(r.json);
  return { success: parsed.success, fee: {
    gasExec: BigInt(parsed.fee.gas_exec), gasStor: BigInt(parsed.fee.gas_stor),
    feeBase: BigInt(parsed.fee.fee_base), tip: BigInt(parsed.fee.tip), refund: BigInt(parsed.fee.refund),
  } };
}

test('the block: its hash, every transaction hash, reverted position and receipt, and the zone each signature binds', () => {
  let signed = 0;   // the public transactions' witness entries checked across the blocks: at least one
  for (const b of fixture.blocks) {
    const d = lez.decodeBlock(b.json);
    assert.equal(lez.hex(d.bytes), b.borsh, `${b.name} borsh`);
    assert.equal(d.header.hash, b.hash, `${b.name} hash`);
    assert.equal(d.computedHash, b.computed_hash ?? b.hash, `${b.name} computed hash`);
    assert.ok(d.hashOk, `${b.name} the stored hash is the computed one`);
    assert.deepEqual(d.transactions.map((t) => t.hash), b.tx_hashes ?? [], `${b.name} transaction hashes`);
    assert.deepEqual(d.reverted, b.reverted ?? [], `${b.name} reverted`);
    assert.equal(d.status, 'Pending');
    b.tx_hashes?.forEach((hash, i) => assert.equal(lez.outcomeIn(d, hash),
      d.reverted.includes(i) ? 'reverted' : i >= d.receipts.length ? 'system' : 'applied'));
    d.receipts.forEach((receipt, i) => assert.deepEqual(receipt, expectedReceipt(fixture.receipts[i])));
    // End to end: each transaction inside the block verifies against the zone the fixture signed for, and against
    // nothing else (the vectors above did it from the parts; here they come as the sequencer serves them).
    const zone = zoneOf(fixture.public[0]);
    for (const t of d.transactions) {
      if (t.kind !== 'public') continue;
      const keyed = lez.messageWithKeys(t.tx.messageBytes, zone, t.tx.entries.map((e) => e.next), 'public');
      for (const e of t.tx.entries) {
        const { signature, pk } = authTail(e.auth_data);
        assert.ok(lez.verify(signature, keyed, pk), `${b.name} a block transaction's signature over the zone`);
        signed += 1;
        assert.equal(lez.verify(signature, lez.messageWithKeys(t.tx.messageBytes, Z0,
          t.tx.entries.map((x) => x.next), 'public'), pk), false, 'not over the zeros zone');
      }
    }
  }
  assert.ok(signed > 0, 'a public transaction in a block was checked');
});
