// The page's one choice of LEZ network codec. Account and transaction construction is version-specific; byte encoders,
// base58 ids and the fee calculation shared by both versions stay in their codecs (or rc3's shared helpers).
import * as rc3 from './lez.js';
import * as v040 from './lez040.js';
import * as v041 from './lez041.js';

const accountNode = (account) => account?.node ?? account;
const paths = (codec, path) => typeof path === 'string' ? codec.parsePath(path) : path;

function network(version, codec, seq) {
  const is041 = version === 'v0.4.1';
  // v0.4.1 keeps v0.4.0's accounts, keys, messages and receipts; only the signed value differs (the zone, LEZ #1168).
  const is040 = version === 'v0.4.0' || is041;
  const net = {
    version, codec, seq, readOnly: false, error: null, is040, accountsAs: version,
    /** The zone every signature is bound to on v0.4.1 (hex, from getZoneId); null before it is read or on another version. */
    zone: null,
    admissionKind: is040 ? '33-byte initial key state' : '32-byte public key',
    admissionForm: is040 ? 'initial key state (66 hex digits, starting 00)' : 'public key (64 hex digits)',
    deriveAccount(seed, path) { return codec.deriveNode(seed, paths(codec, path)); },
    importAccount(text) {
      if (!is040) return rc3.rawKeyNode(text);
      const secret = codec.unhex(String(text).trim());
      if (secret.length !== 32) throw new Error('an account secret is 32 bytes (64 hex digits)');
      return { secret, path: null, accountId: codec.publicAccountId(secret) };
    },
    admissionKeyOf(account) {
      const node = accountNode(account);
      return is040 ? codec.initialKey(node.secret) : node.pk;
    },
    /** Parse a first-recipient key and derive its account id. The other LEZ version's key gets a specific refusal. */
    parseAdmissionKey(text) {
      let t = String(text ?? '').trim();
      if (t.startsWith('0x')) t = t.slice(2);
      // v0.4.1 keeps v0.4.0's admission keys (only the signed value changed, LEZ #1168): the refusal names the
      // network's own version, never a v0.4.0 it does not run.
      const named = is041 ? 'v0.4.1' : 'v0.4.0';
      if (is040 && /^(0x)?[0-9a-fA-F]{64}$/.test(String(text ?? '').trim())) {
        throw new Error(`That is a 32-byte public key from LEZ v0.4.0-rc3. This ${named} network needs the recipient\'s 33-byte initial key state (66 hex digits, starting 00).`);
      }
      if (!is040 && /^(0x)?00[0-9a-fA-F]{64}$/.test(String(text ?? '').trim())) {
        throw new Error('That is a 33-byte initial key state from LEZ v0.4.0. This v0.4.0-rc3 network needs the recipient\'s 32-byte public key (64 hex digits).');
      }
      const key = codec.unhex(t);
      if (is040) {
        if (key.length !== 33 || key[0] !== 0) throw new Error(`A ${named} admission key is a 33-byte initial key state: 66 hex digits, starting 00.`);
        return { id: codec.accountIdForInitialKey(key), key };
      }
      if (key.length !== 32) throw new Error('An rc3 admission key is a 32-byte public key: 64 hex digits.');
      return { id: codec.accountIdOf(key), key };
    },
    buildTransfer(args) { return codec.buildTransfer(args); },
    buildCall(args) { return codec.buildCall(args); },
    feeFor(args) { return rc3.feeFor(args); },
    /** Prefer v0.4.0's receipt RPC; a supplied raw or decoded block works on either version. */
    async outcome(hash, block) {
      if (is040 && (block === undefined || block === null)) {
        const receipt = await seq.receipt(hash);
        if (receipt === null || receipt === undefined) return 'missing';
        if (typeof receipt.success !== 'boolean') throw new Error('getTransactionReceipt answered without a success boolean');
        return receipt.success ? 'applied' : 'reverted';
      }
      if (block === undefined || block === null) throw new Error('a block is needed to read an rc3 transaction outcome');
      const decoded = typeof block === 'string' ? codec.decodeBlock(block) : block;
      return codec.outcomeIn(decoded, hash);
    },
    // Messaging keys are stable account material, not a v0.4.0 per-transaction signing key.
    messagingSecretOf(account) { const n = accountNode(account); return is040 ? n.secret : n.ssk; },
    accountSecretHex(account) { const n = accountNode(account); return codec.hex(is040 ? n.secret : n.ssk); },
  };
  if (is041) {
    // The zone is read from the network before anything is signed (recheck/connect set it): without it, nothing is
    // signed, rather than signed for a zone the caller guesses (LEZ #1168).
    const withZone = (args) => {
      if (!net.zone) throw new Error('the network\'s zone could not be read, so nothing is signed');
      return { ...args, zone: rc3.unhex(net.zone) };
    };
    net.buildTransfer = (args) => codec.buildTransfer(withZone(args));
    net.buildCall = (args) => codec.buildCall(withZone(args));
  }
  return net;
}

function readOnlyNetwork(seq, cause) {
  const reason = cause?.message ?? String(cause);
  const error = `the network's LEZ version could not be read, so nothing is signed: ${reason}`;
  const refuse = () => { throw new Error(error); };
  return {
    version: 'unknown', codec: null, seq, readOnly: true, error, is040: false, accountsAs: null, zone: null,
    async recheck() { return false; },
    admissionKind: 'unavailable admission key', admissionForm: 'admission key (network version unknown)',
    deriveAccount: refuse, importAccount: refuse, admissionKeyOf: refuse, parseAdmissionKey: refuse,
    buildTransfer: refuse, buildCall: refuse,
    feeFor(args) { return rc3.feeFor(args); },
    outcome: refuse, messagingSecretOf: refuse, accountSecretHex: refuse,
  };
}

const versionOf = (found) => (found === 'v0.4.0' ? 'v0.4.0' : found === 'v0.4.1' ? 'v0.4.1' : 'v0.4.0-rc3');

// LEZ v0.4.1 (LEZ #1168): every signature is bound to the zone its chain runs in. The network's configuration may pin
// it (`config.json`'s "zoneId", read where the page reads its settings and passed to `connect` as `zoneId`): a network
// whose `getZoneId` answers another zone — a re-genesis, a wrong endpoint — is then refused read-only, before anything
// is signed, on connect and on every recheck. Without a pin (`zoneId` null or absent) nothing changes, on v0.4.1 as on
// every earlier version: the page signs for the zone the network answers.
/** The pinned zone as 32 bytes (`0x` optional, any case), or null when nothing is pinned. */
function pinnedZone(zoneId) {
  if (zoneId === undefined || zoneId === null) return null;
  const t = String(zoneId).trim();
  if (!/^(0x)?[0-9a-fA-F]{64}$/.test(t)) throw new Error('zoneId is not a zone id (64 hex digits)');
  return rc3.unhex(t);
}
/** The zone the network answered, as 32 bytes. */
const answeredZone = (zone) => rc3.unhex(zone);
const storageKey = (rpcUrl) => `ferrata.lezVersion ${rpcUrl}`;
function remembered(storage, rpcUrl) {
  try { const v = storage?.getItem(storageKey(rpcUrl)); return v === 'v0.4.0' || v === 'v0.4.1' || v === 'v0.4.0-rc3' ? v : null; } catch { return null; }
}
function remember(storage, rpcUrl, version) { try { storage?.setItem(storageKey(rpcUrl), version); } catch { /* not kept */ } }
function confirmed(rpcUrl, version, probe) {
  if (version === 'v0.4.1') return network('v0.4.1', v041, probe);
  if (version === 'v0.4.0') return network('v0.4.0', v040, probe);
  // rc3's calls keep lez.js's own timeout (15 s, as before the port): the page's short timeout is the version probe's.
  return network('v0.4.0-rc3', rc3, new rc3.Sequencer(rpcUrl));
}

/**
 * The network as the page and the CLI use it, its version re-read before each signature (`recheck()`): `assumed` is
 * the version its accounts follow. Unread (offline, a timeout, a rate limit, a sequencer restart: `cause`), it still
 * derives and shows accounts but builds, signs and sends nothing; read and equal, it signs; another version, once read,
 * is final for the page (signing refused until a reload, whatever later reads say), so a page left open while its
 * network moves to another LEZ never signs the old format. A failed re-read refuses that one signature only.
 * `pin` (v0.4.1 only, LEZ #1168) is the zone the page's configuration pins, checked against `zone` as the probe read
 * it and against every recheck's answer: another zone is another chain, refused the same final way.
 */
function watched(rpcUrl, assumed, probe, storage, timeoutMs, cause = null, pin = null, zone = null) {
  const net = confirmed(rpcUrl, assumed, probe);
  const signing = { buildTransfer: net.buildTransfer, buildCall: net.buildCall, outcome: net.outcome };
  const refusing = {
    buildTransfer() { throw new Error(net.error); },
    buildCall() { throw new Error(net.error); },
    async outcome() { throw new Error(net.error); },
  };
  const unreadable = (e) => `the network's LEZ version could not be read, so nothing is signed: ${e?.message ?? String(e)}`;
  // LEZ #1168: on v0.4.1 the zone is read with the version, and a read that fails refuses that signature only.
  const zoneUnreadable = 'the network\'s zone could not be read, so nothing is signed';
  const refusingZone = {
    buildTransfer() { throw new Error(zoneUnreadable); },
    buildCall() { throw new Error(zoneUnreadable); },
  };
  // LEZ #1168: a pinned zone the network does not answer is another chain, refused before anything is signed — read
  // at connect (the `zone` this was built with) and at every recheck. Final, as a version move is: the page's
  // configuration names this page's chain, and a reload re-reads it.
  const zoneRefusal = (answered) =>
    `refused before anything was signed or sent: the network's zone is ${rc3.hex(answeredZone(answered))}, but this page's configuration pins ${rc3.hex(pin)}: another chain (a re-genesis, or another endpoint); reload the page`;
  const refuseZone = (answered) => {
    net.mismatch = true;
    Object.assign(net, { version: 'unknown', readOnly: true, zone: null, error: zoneRefusal(answered) }, refusing);
  };
  const pinMismatch = (answered) => pin && assumed === 'v0.4.1' && answered && !rc3.equalBytes(answeredZone(answered), pin);
  let probing = null; // one read at a time: the timer, the online event and a send share it
  Object.assign(net, {
    mismatch: false,
    /** Read the version again (and, on v0.4.1, the zone); true when it is the one the accounts follow (signing allowed). */
    recheck() {
      if (net.mismatch) return Promise.resolve(false);
      probing ??= (async () => {
        let found, zone;
        try { ({ version: found, zone } = await v041.detectLezVersion(new v040.Sequencer(rpcUrl, { timeoutMs }))); found = versionOf(found); }
        catch (e) {
          net.error = unreadable(e);
          if (net.version === 'v0.4.1') Object.assign(net, { zone: null }, refusingZone);
          return false;
        }
        if (net.mismatch) return false;
        remember(storage, rpcUrl, found);
        if (found !== assumed) {
          net.mismatch = true;
          Object.assign(net, { version: 'unknown', readOnly: true, error: `refused before anything was signed or sent: the network runs LEZ ${found}, but this page's accounts follow LEZ ${assumed}; reload the page` }, refusing);
          return false;
        }
        // The pinned zone, checked against this fresh answer too (a network that moved to another chain while the
        // page was open).
        if (pinMismatch(zone)) { refuseZone(zone); return false; }
        // LEZ #1168: on v0.4.1 every signature is bound to the zone; a zone that cannot be read signs nothing.
        if (found === 'v0.4.1' && !zone) {
          Object.assign(net, { readOnly: true, error: zoneUnreadable, zone: null }, refusingZone, refusing);
          return false;
        }
        Object.assign(net, { version: found, readOnly: false, error: null, zone }, signing);
        return true;
      })().finally(() => { probing = null; });
      return probing;
    },
  });
  if (pinMismatch(zone)) refuseZone(zone);
  if (cause) Object.assign(net, { version: 'unknown', readOnly: true, error: unreadable(cause) }, refusing);
  return net;
}

/**
 * Detect once, then use only that network's account, transaction and outcome rules. Unknown networks never sign.
 * Without options a failed probe gives a network that refuses everything version-specific (the CLI). The page passes
 * `storage` (the last version read from each RPC is kept there) and `fallback` (the version its network runs): a failed
 * probe then gives the unread state of `watched` above, which shows accounts but signs nothing until `recheck()` reads
 * the same version. The page calls `recheck()` before every signature. `zoneId` (v0.4.1 only, LEZ #1168) pins the
 * network's zone, as `pinnedZone` takes it: a network answering another is refused read-only.
 */
export async function connect(rpcUrl, { storage = null, fallback = null, timeoutMs, zoneId = null } = {}) {
  const pin = pinnedZone(zoneId);
  const probe = new v040.Sequencer(rpcUrl, { timeoutMs });
  let found, zone;
  try { ({ version: found, zone } = await v041.detectLezVersion(probe)); found = versionOf(found); }
  catch (e) {
    const assumed = remembered(storage, rpcUrl) ?? fallback;
    return assumed ? watched(rpcUrl, assumed, probe, storage, timeoutMs, e, pin) : readOnlyNetwork(probe, e);
  }
  remember(storage, rpcUrl, found);
  const net = watched(rpcUrl, found, probe, storage, timeoutMs, null, pin, found === 'v0.4.1' ? zone : null);
  // The zone the probe already read (v0.4.1 only): the page's first signature needs no second read.
  if (found === 'v0.4.1' && !net.mismatch) net.zone = zone;
  return net;
}
