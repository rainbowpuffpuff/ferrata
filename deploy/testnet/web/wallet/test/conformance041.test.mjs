// LEZ v0.4.1 public-side conformance (node --test, no network): every signature is bound to the zone its chain runs
// in (LEZ #1168): SHA-256(KEYED_PREFIX || zone || message hash || next keys), the keyed domains at v0.4
// (`/LEE/v0.4/KeyedMessage/Public/` + 2 zero bytes, `/LEE/v0.4/KeyedMessage/Privacy/` + 1 zero byte). The small
// vectors below are copied from the LEZ source tests named in each test (zone [0; 32]); the zone-bound values for a
// non-zero zone are computed here independently of the codec (plain SHA-256 over the prefix, zone, message hash and
// next keys of the v0.4.0 fixture, whose messages and next keys v0.4.1 keeps). What LEZ v0.4.1's own crates
// computed — its vectors file, lez-v041-vectors.json — is held to this wallet's code in test/vectors041.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as lez from '../lez041.js';
import * as v040 from '../lez040.js';
import { sha256, schnorr } from '../vendor/noble.js';

const B = (a) => Uint8Array.from(a);
const H = lez.unhex;
const Z0 = new Uint8Array(32);
const ZONE = B(Array(32).fill(0x41));
const OTHER = B(Array(32).fill(0x5a));
const AUX = new Uint8Array(32).fill(9);

function publicPinnedMessage() {
  const id = new Uint8Array(32).fill(42), to = { account: id, program: new Uint8Array(32) };
  return lez.encodeMessage({
    actors: [{ actor: to, authority: 'signer' }], to, data: B([0]),
    nonces: [[id, 1n]], fee: null, evidence: [],
  });
}

/** LEZ's own privacy pinned message (privacy_preserving_transaction/message.rs). */
function privacyPinnedMessage() {
  const id = new Uint8Array(32).fill(2);
  return lez.concat(
    ...Array.from({ length: 6 }, () => B([0, 0, 0, 0])), // context, boundary, publications (four of six)
    B([0, 0, 0, 0]),                                     // recovery bindings
    B([0]),                                              // public_root
    B([0, 0, 0, 0]),                                     // private actions
    B([0, 0]), B([0, 0]),                                // validity windows
    B([0, 0, 0, 0]),                                     // program image claims
    B([0]),                                              // proven fee
    B([1, 0, 0, 0]), id, B([1, ...new Array(15).fill(0)]),
    B([0]), B([1, 0, 0, 0, 1]), new Uint8Array(32), new Uint8Array(32).fill(1),
  );
}

function key(fill) { return lez.concat(Uint8Array.of(0), new Uint8Array(32).fill(fill)); }

test('public keyed messages with the zone: message.rs message_with_keys_has_known_answers (zone [0; 32])', () => {
  const bytes = publicPinnedMessage();
  assert.equal(lez.hex(lez.messageWithKeys(bytes, Z0, [key(7)], 'public')),
    '17129c53b9df268ef9ca62845d71543b0b13ccec7c8443cadb86b2d87e25a19d');
  assert.equal(lez.hex(lez.messageWithKeys(bytes, Z0, [key(1), key(2), key(3)], 'public')),
    '66ff4a6c2c393beac5f738ecb4e7bc24054c8af88eb79ac270979a4e2d8c7043');
  // Another zone is another signed value (LEZ #1168: a transaction for one chain does not verify on another), and
  // v0.4.0's unbound value (the v0.3 keyed domain, no zone) is neither.
  assert.notEqual(lez.hex(lez.messageWithKeys(bytes, ZONE, [key(7)], 'public')),
    lez.hex(lez.messageWithKeys(bytes, Z0, [key(7)], 'public')));
  assert.notEqual(lez.hex(lez.messageWithKeys(bytes, ZONE, [key(7)], 'public')),
    lez.hex(v040.messageWithKeys(bytes, [key(7)], 'public')));
});

test('privacy keyed messages with the zone: privacy_preserving_transaction/message.rs known answers (zone [0; 32])', () => {
  const bytes = privacyPinnedMessage();
  assert.equal(lez.hex(lez.messageWithKeys(bytes, Z0, [key(7)], 'privacy')),
    'fc5cbf1fbd6d80fd98546fe2f842c5a4b643faa8866a948c96b3c80e20e5e9f9');
  assert.equal(lez.hex(lez.messageWithKeys(bytes, Z0, [key(1), key(2), key(3)], 'privacy')),
    '64e0037b5c9925d326e5247ad4ded68fcbdd5114701dc3fb84672b3eb770d0e7');
  // message.rs a_public_and_a_privacy_message_with_the_same_bytes_and_next_keys_differ: the public message's bytes
  // under the privacy keyed prefix and domain (the zone between the prefix and the message hash).
  const publicBytes = publicPinnedMessage();
  const cross = sha256(lez.concat((() => { const p = new Uint8Array(32); p.set(new TextEncoder().encode('/LEE/v0.4/KeyedMessage/Privacy/')); return p; })(),
    Z0, lez.messageHash(publicBytes, 'privacy'), key(7)));
  assert.equal(lez.hex(cross), '3336107d31c5191f08d893652499418bd141b7144c37c9260685ae64353e742f');
});

test('the zone sits between the keyed prefix and the message hash, and 32 bytes it must be', () => {
  const bytes = publicPinnedMessage();
  const h = lez.messageHash(bytes, 'public');
  const prefix = new Uint8Array(32); prefix.set(new TextEncoder().encode('/LEE/v0.4/KeyedMessage/Public/'));
  assert.deepEqual(lez.messageWithKeys(bytes, ZONE, [key(7)], 'public'), sha256(lez.concat(prefix, ZONE, h, key(7))));
  assert.throws(() => lez.messageWithKeys(bytes, new Uint8Array(31), [key(7)], 'public'), /zone id is 32 bytes/);
  assert.throws(() => lez.messageWithKeys(bytes, Z0, [new Uint8Array(32)], 'public'), /key state is 33 bytes/);
});

// The v0.4.0 fixture's messages and next key states are v0.4.1's (LEZ v0.4.1 changed only the signed value): the
// zone-bound hashes below are computed from them for a fixed non-zero zone, independently of the codec, and the
// same three values are what LEZ v0.4.1's own crates recorded in lez-v041-vectors.json (test/vectors041.test.mjs
// checks that file end to end; the `want` table here stays a hand-computed cross-check of it).
const fixturePath = fileURLToPath(new URL('./fixtures/lez-v040-vectors.json', import.meta.url));
const fixture = existsSync(fixturePath) ? JSON.parse(readFileSync(fixturePath, 'utf8')) : null;

test('the fixture messages signed for a non-zero zone: the keyed hash each signer signs', { skip: fixture ? false : 'no fixture' }, () => {
  // Computed independently of the codec (SHA-256 over prefix, zone, the message's public-domain hash, the next keys).
  const want = {
    'transfer-nonce0': 'bb08b75824616d11fb49ace809cf0c6a232eef97bf512cc146cec02e23c234f3',
    'call-two-signers': 'd1f925f7c86091eae94f9073ff7081ffee4e09fd57e9fa9c47fb42e9ccbff8d8',
    'fee-exempt': '55567abccee15f44bbf7eb9fd61bc63d8edf4a84e537dae4ac5d54139cba42c9',
  };
  for (const p of fixture.public) {
    const bytes = H(p.message);
    const next = p.next_keys.map(H);
    const keyed = lez.messageWithKeys(bytes, ZONE, next, 'public');
    assert.equal(lez.hex(keyed), want[p.name], p.name);
    assert.notEqual(lez.hex(keyed), p.message_with_keys, `${p.name}: not v0.4.0's unbound value`);
    assert.notEqual(lez.hex(keyed), lez.hex(lez.messageWithKeys(bytes, OTHER, next, 'public')), `${p.name}: another zone`);
    // v0.4.0's recorded signatures do not verify over the zone-bound value; a v0.4.1 signature does.
    for (const e of p.witness_entries.map((e) => H(e.auth_data))) {
      const at = e.length - 96; // the signature, then the nonce's public key
      assert.equal(schnorr.verify(e.subarray(at, at + 64), keyed, e.subarray(at + 64)), false,
        `${p.name}: the v0.4.0 signature is not over the zone-bound hash`);
    }
    const made = lez.signEntries(p.signers.map((s) => ({ secret: H(s.secret), nonce: BigInt(s.nonce) })), bytes, ZONE, 'public', AUX);
    for (const e of made) {
      const at = e.auth_data.length - 96;
      assert.ok(lez.verify(e.auth_data.subarray(at, at + 64), keyed, e.auth_data.subarray(at + 64)), `${p.name}: signed for the zone`);
    }
  }
});

test('a transfer built for a zone signs that zone and no other', () => {
  const SEED = Uint8Array.from({ length: 64 }, (_, i) => i + 1);
  const from = lez.deriveNode(SEED, [0]), to = lez.deriveNode(SEED, [1]);
  const args = { from, to: to.accountId, toKey: lez.initialKey(to.secret), amount: 5n, nonce: 0n, gasLimit: 1000n, maxFee: 5000n, aux: AUX };
  const tx = lez.buildTransfer({ ...args, zone: ZONE });
  const decoded = lez.decodeWire(tx.wire);
  const keyed = lez.messageWithKeys(decoded.tx.messageBytes, ZONE, [decoded.tx.entries[0].next], 'public');
  assert.equal(lez.hex(keyed), tx.messageWithKeys);
  assert.throws(() => lez.buildTransfer({ ...args }), /zone id is 32 bytes/);
  const elsewhere = lez.buildTransfer({ ...args, zone: OTHER });
  assert.notEqual(elsewhere.messageWithKeys, tx.messageWithKeys);
  assert.equal(elsewhere.wire.length, tx.wire.length);
});
