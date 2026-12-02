// The network's settings (config.json) as the page needs them. A file that parses but lacks what the page reads
// (`{}`, `null`, a token without decimals) is refused here, so the page says it could not read the network's settings
// and stops, instead of failing later on a missing value.
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

/** Returns `c` when it holds `rpc`, `token.decimals` and `token.symbol`; throws naming the first that is missing. */
export function checkConfig(c) {
  if (!isObject(c)) throw new Error('not a settings object');
  if (typeof c.rpc !== 'string' || !c.rpc.trim()) throw new Error('rpc is missing');
  if (!isObject(c.token)) throw new Error('token is missing');
  const d = c.token.decimals;
  if (!Number.isInteger(d) || d < 0 || d > 36) throw new Error('token.decimals is not a whole number from 0 to 36');
  if (typeof c.token.symbol !== 'string' || !c.token.symbol.trim()) throw new Error('token.symbol is missing');
  // The optional zone pin of a v0.4.1 network (LEZ #1168), net.js `pinnedZone`: a file that names one badly is
  // refused here, so the page says so at load rather than signing with a pin it cannot read.
  if (c.zoneId !== undefined && c.zoneId !== null && !/^(0x)?[0-9a-fA-F]{64}$/.test(String(c.zoneId).trim())) {
    throw new Error('zoneId is not a zone id (64 hex digits)');
  }
  return c;
}

/** The Settings row: rc3 is identified by the privacy circuit evidence it exposes, as before the v0.4.0 probe. */
export function lezVersionText(net, ppcHex) {
  if (net.version === 'v0.4.0-rc3') {
    return ppcHex && ppcHex.startsWith('631f0c96')
      ? 'v0.4.0-rc2/rc3 (privacy circuit 631f0c96…)'
      : 'see the privacy circuit id';
  }
  return net.readOnly ? `unreadable${net.accountsAs ? ` (accounts shown as on ${net.accountsAs})` : ''}: ${net.error}` : net.version;
}
