#!/usr/bin/env node
// One read-only LEZ-version probe of the JavaScript clients. No method except
// getSequencerStatus is called by this program (ferrata-msg itself only probes
// with --lez-version). The optional forced wallet case simulates accounts
// already open on --assume's generation; its first reply is synthetic, and the
// recheck is the real endpoint. This exercises the pre-signature migration gate.
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const repo = resolve(here, '../..');
const url = process.argv[2];
if (!url || url.startsWith('--')) throw new Error('usage: version-matrix.mjs URL [--assume TAG] [--wallet-only] [--no-msg]');
const flag = (name) => process.argv.includes(name);
const at = process.argv.indexOf('--assume');
const assume = at < 0 ? null : process.argv[at + 1];
if (assume && !['v0.4.0-rc3', 'v0.4.0'].includes(assume)) throw new Error('--assume is v0.4.0-rc3 or v0.4.0');

const { connect } = await import(`${repo}/deploy/testnet/web/wallet/net.js`);
const v040 = await import(`${repo}/deploy/testnet/web/wallet/lez040.js`);
const { Rpc } = await import(`${repo}/deploy/testnet/web/explorer/assets/rpc.js`);
const exp040 = await import(`${repo}/deploy/testnet/web/explorer/assets/lez040.js`);
const text = (e) => e?.message || String(e);

async function detected() {
  try {
    const found = await v040.detectLezVersion(new v040.Sequencer(url, { timeoutMs: 8000 }));
    return { version: found === 'v0.4.0' ? 'v0.4.0' : 'v0.4.0-rc3' };
  }
  catch (e) { return { version: 'unknown', error: text(e) }; }
}

function snap(net, gate = null) {
  return {
    version: net.version,
    signingAllowed: gate === null ? !net.readOnly : gate === true && !net.readOnly,
    readOnly: net.readOnly,
    mismatch: !!net.mismatch,
    recheck: gate,
    accountsAs: net.accountsAs,
    error: net.error,
  };
}

async function automaticWallet() {
  const net = await connect(url, { timeoutMs: 8000 });
  const before = snap(net);
  const gate = await net.recheck();
  return { probe: await detected(), connect: before, afterRecheck: snap(net, gate) };
}

async function forcedWallet(found) {
  // connect() is given the generation of the accounts that are already open.
  // Only when the endpoint has another known generation do we replace its first
  // reply; recheck() always reads the real endpoint. This is a network move as
  // seen by that caller, without any endpoint write or client source change.
  const originalFetch = globalThis.fetch;
  const wanted = assume;
  const synthetic = (version) => new Response(JSON.stringify(version === 'v0.4.0'
    ? { jsonrpc: '2.0', id: 1, result: { state: 'online', height: 0 } }
    : { jsonrpc: '2.0', id: 1, error: { code: -32601, message: 'Method not found' } }),
    { status: 200, headers: { 'content-type': 'application/json' } });
  let first = true;
  globalThis.fetch = async (...args) => {
    const response = await originalFetch(...args);
    if (first) {
      first = false;
      if (found.version === wanted) return response;
      // An unknown first probe also starts with the assumed accounts, just as a
      // successful earlier connection did; recheck below must deny its gate.
      return synthetic(wanted);
    }
    return response;
  };
  let net;
  try { net = await connect(url, { timeoutMs: 8000 }); }
  finally { globalThis.fetch = originalFetch; }
  const before = { ...snap(net), connectVersion: net.version, assumed: wanted };
  const gate = await net.recheck();
  return { assumed: wanted, detected: found, connect: before, afterRecheck: snap(net, gate) };
}

const out = { url, node: process.versions.node, wallet: null, message: null, explorer: null };
try {
  const found = await detected();
  out.wallet = assume ? await forcedWallet(found) : await automaticWallet();

  if (!flag('--wallet-only')) {
    const rpc = new Rpc(url, { timeoutMs: 8000 });
    try {
      const version = await rpc.lezVersion();
      const decoder = await rpc.decoder();
      out.explorer = { version, versionKnown: rpc.versionKnown, decoder: decoder === exp040 ? 'lez040' : 'lez-rc3' };
    } catch (e) { out.explorer = { error: text(e) }; }

    if (!flag('--no-msg')) {
      const cli = `${repo}/deploy/testnet/web/msg/ferrata-msg.mjs`;
      const env = { ...process.env };
      for (const key of Object.keys(env)) if (key.startsWith('FERRATA_')) delete env[key];
      const child = spawnSync(process.execPath, [cli, '--rpc', url, '--lez-version'], {
        env, encoding: 'utf8', timeout: 20000, maxBuffer: 1024 * 1024,
      });
      const output = `${child.stdout || ''}${child.stderr || ''}`;
      const lines = output.trim().split(/\r?\n/).filter(Boolean);
      out.message = {
        exitCode: child.status,
        signal: child.signal,
        error: child.error ? text(child.error) : null,
        output,
        version: lines.at(-1) || '',
      };
    }
  }
} catch (e) {
  out.error = text(e);
}
process.stdout.write(`${JSON.stringify(out)}\n`);
