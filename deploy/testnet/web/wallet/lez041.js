// LEZ v0.4.1 (commit 34782113), public side: v0.4.0's codec with every signature bound to the zone its chain runs in
// (LEZ #1168: SHA-256(KEYED_PREFIX || zone || message hash || next keys), the keyed domain at v0.4 —
// `/LEE/v0.4/KeyedMessage/Public/` + 2 zero bytes, `/LEE/v0.4/KeyedMessage/Privacy/` + 1 zero byte; v0.4.0 signed
// `/LEE/v0.3/...` with no zone). The key tree, per-nonce keys, message layout, witness entries and the sequencer
// JSON-RPC are v0.4.0's, re-exported unchanged; the signed value and the builders that make it take the zone as an
// argument — never a default: a caller that cannot name its zone does not sign. test/conformance041.test.mjs checks the
// layouts against LEZ's own known answers and the vectors of deploy/testnet/web/lez040-vectors's v0.4.1 mode.
import {
  hex, unhex, concat, utf8, equalBytes, compareBytes,
  idToString, idFromString, parseUnits, big, RpcError, programIdHex,
  nativeActor, NATIVE_TOKEN_PROGRAM_ID, pathString, parsePath, sign, verify,
  messageHash, encodeMessage, encodePublicTransaction, wrapPublic, transferData,
  publicAccountId, accountIdForInitialKey, initialKey, keyState, signingKey,
  Sequencer, detectLezVersion as detectGeneration,
} from './lez040.js';
import { sha256 } from './vendor/noble.js';

// Everything else is v0.4.0's, unchanged; the local exports below shadow the same names of the star re-export.
export * from './lez040.js';

const pad32 = (s) => { const b = new Uint8Array(32); b.set(utf8(s)); return b; };
const DOMAINS = {
  public: pad32('/LEE/v0.4/KeyedMessage/Public/'),
  privacy: pad32('/LEE/v0.4/KeyedMessage/Privacy/'),
};

/** A zone id, as the builders take it: 32 bytes. */
function zoneOf(zone) {
  if (!(zone instanceof Uint8Array) || zone.length !== 32) throw new Error('a zone id is 32 bytes (64 hex digits, from the network\'s getZoneId)');
  return zone;
}

/** transaction_message.rs `hash_with_keys` at v0.4.1 (LEZ #1168): KEYED_PREFIX || zone || hash || next states. */
export function messageWithKeys(messageBytes, zone, nextKeys, domain) {
  const d = domain === 'private' || domain === 'privacy-preserving' ? 'privacy' : domain;
  const prefix = DOMAINS[d];
  if (!prefix) throw new Error("message domain must be 'public' or 'privacy-preserving'");
  return sha256(concat(prefix, zoneOf(zone), messageHash(messageBytes, domain), ...nextKeys.map((k) => {
    if (k.length !== 33) throw new Error('a signing key state is 33 bytes');
    return k;
  })));
}

/** signature/signing_keys.rs `Signer::new`: its sort id, current key, optional initial state, and next state. */
function signerState(s) {
  const nonce = big(s.nonce);
  if (nonce === (1n << 128n) - 1n) throw new Error('the next public-account nonce overflows u128');
  return {
    ...s, nonce, accountId: publicAccountId(s.secret), current: signingKey(s.secret, nonce),
    next: keyState(s.secret, nonce + 1n),
  };
}

/** witness_set.rs `sign_entries` at v0.4.1: one entry per signer in account-id order, all over the zone-bound hash. */
export function signEntries(signers, messageBytes, zone, domain, aux) {
  const sorted = signers.map(signerState).sort((a, b) => compareBytes(a.accountId, b.accountId));
  const h = messageWithKeys(messageBytes, zone, sorted.map((s) => s.next), domain);
  return sorted.map((s, i) => {
    const a = aux instanceof Uint8Array || aux === undefined ? aux : aux[i];
    const authData = concat(s.nonce === 0n ? initialKey(s.secret) : new Uint8Array(),
      sign(s.current.sk, h, a), s.current.pk);
    return { auth_data: authData, next: s.next };
  });
}

/** v0.4.0's `buildTransfer` with the zone every signature is bound to (LEZ #1168). */
export function buildTransfer({ from, to, toKey = null, amount, nonce, gasLimit, tip = 0n, maxFee, aux, zone }) {
  if (toKey && !equalBytes(accountIdForInitialKey(toKey), to)) throw new Error('the initial key is not the recipient account\'s');
  if (!equalBytes(from.accountId, publicAccountId(from.secret))) throw new Error('the sender secret is not the sender account\'s');
  if (equalBytes(from.accountId, to)) throw new Error('sender and recipient are the same account');
  const messageBytes = encodeMessage({
    actors: [
      { actor: nativeActor(from.accountId), authority: 'signer' },
      { actor: nativeActor(to), authority: 'none' },
    ],
    to: nativeActor(from.accountId), data: transferData(to, amount),
    nonces: [[from.accountId, nonce]],
    fee: { payer: from.accountId, gasLimit, tip, maxFee },
    evidence: toKey ? [{ key: toKey }] : [],
  });
  const entries = signEntries([{ secret: from.secret, nonce }], messageBytes, zone, 'public', aux);
  const h = messageHash(messageBytes, 'public');
  const keyed = messageWithKeys(messageBytes, zone, entries.map((e) => e.next), 'public');
  const tx = encodePublicTransaction(messageBytes, entries);
  return { ...wrapPublic(tx), messageHash: hex(h), messageWithKeys: hex(keyed), messageBytes, entries, txBytes: tx };
}

/** v0.4.0's `buildCall` with the zone every signature is bound to (LEZ #1168). */
export function buildCall({ payer, to, actors = [to], data, nonce, gasLimit, tip = 0n, maxFee, evidence = [], aux, zone }) {
  if (payer.secret && !equalBytes(payer.accountId, publicAccountId(payer.secret))) throw new Error('the payer secret is not the payer account\'s');
  const declared = actors.map((a) => a.actor ? { ...a } : {
    actor: a, authority: equalBytes(a.account, payer.accountId) ? 'signer' : 'none',
  });
  const messageBytes = encodeMessage({ actors: declared, to, data, nonces: [[payer.accountId, nonce]],
    fee: { payer: payer.accountId, gasLimit, tip, maxFee }, evidence });
  const entries = signEntries([{ secret: payer.secret, nonce }], messageBytes, zone, 'public', aux);
  const tx = encodePublicTransaction(messageBytes, entries);
  return { ...wrapPublic(tx), messageHash: hex(messageHash(messageBytes, 'public')),
    messageWithKeys: hex(messageWithKeys(messageBytes, zone, entries.map((e) => e.next), 'public')),
    messageBytes, entries, txBytes: tx };
}

/**
 * v0.4.1's tell from v0.4.0 (LEZ #1168): `getZoneId`, which v0.4.1 serves and v0.4.0 answers with method-not-found
 * (-32601), as getSequencerStatus tells v0.4.0 from rc3. First v0.4.0's own reading of getSequencerStatus
 * (lez040.js `detectLezVersion`): method-not-found is a LEZ before v0.4.0; a status tagged online or bootstrapping, or
 * the not-online error -31902, is v0.4.0 or newer, and only then does getZoneId decide; any other answer (a null, a
 * status without its tag) names no version and throws, so an unknown network never signs. Returns the version, and
 * the zone (hex) when it is v0.4.1.
 */
export async function detectLezVersion(seq) {
  if (await detectGeneration(seq) === 'pre-v0.4.0') return { version: 'pre-v0.4.0', zone: null };
  return zoneOfSequencer(seq);
}

/** `getZoneId` as v0.4.1 serves it (64 lowercase hex digits, no prefix, as LEZ serializes its ids; a `0x` in front is
 * taken too); method-not-found says v0.4.0. */
async function zoneOfSequencer(seq) {
  let zone;
  try { zone = await seq.call('getZoneId', []); }
  catch (error) {
    if (error instanceof RpcError && error.code === -32601) return { version: 'v0.4.0', zone: null };
    // A v0.4.1 sequencer still bootstrapping answers every method with its not-online error: the version is known,
    // the zone is not, so nothing is signed until it is.
    if (error instanceof RpcError && error.code === -31902) return { version: 'v0.4.1', zone: null };
    throw error;
  }
  if (typeof zone !== 'string' || !/^(0x)?[0-9a-fA-F]{64}$/.test(zone)) {
    throw new Error('getZoneId answered without a zone id: the network\'s LEZ version is unknown');
  }
  return { version: 'v0.4.1', zone };
}
