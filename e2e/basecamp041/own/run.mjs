// RFP-022 Usability #1 and #2 (ADR 0079): the mini-app's NETWORK session inside one headless Logos Basecamp, with Logos
// modules only (no chain service): own/hook.sh runs it. Every user step is a click in the mini-app; every Ethereum send is
// approved in evm_signer_ui; every LEZ transaction is prepared by ferrata_bridge_module, shown in the view's approval,
// approved there, then proven and sent by lez_core (private) or signed by the module (public, admin).
//   - Basecamp's set-up (the host's, not the user's): the signing roles, eth_rpc_module at the run's anvil, the run's
//     Ethereum keys imported into keystore_module, lez_core's wallet made from the user's phrase (create_new, then
//     restore_storage), ferrata_relayer_module started, the module's host settings (`wallet host`: the bridge program's
//     binary, the relayer module, the vault's role accounts).
//   - The user: opens the network session with the phrase (a bare LEZ RPC address: the run's zone, its deployment found
//     by its zone id from FERRATA_DEPLOYMENT), connects, deposits twice (to the private account, to public /0), claims
//     the first privately and the second in plaintext, burns privately and in public, releases the private burn through
//     ferrata_relayer_module. A LEZ admin call from the user's phrase is refused before anything is signed.
//   - The admin: a session from the admin phrase (it holds the configuration's admin and freeze authority accounts):
//     LEZ SetCap, Freeze, its lift, Tick, each approved in the view and signed by the module; Pause refused (no watcher);
//     the vault's freeze and lift through tx_sender_module, approved in evm_signer_ui.
//   - Records: the module's own count of every call it made, by target and method (`wallet calls`), checked to hold only
//     lez_core, eth_rpc_module, tx_sender_module, ferrata_relayer_module and the module's LEZ JSON-RPC calls.
// Helpers from e2e/basecamp041/roundtrip.mjs (copied: that file is shared and not changed here).
import { execFileSync } from "node:child_process";
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fw, OUT, log, idOf, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep } from "../../../modules/ferrata_bridge_ui/basecamp/lib.mjs";
const { test, run } = fw;

const V = "ferrata.root";
const SIGNER = "signerTabs";                     // an item of evm_signer_ui's SignerView: its context holds `root`
const CORE = (process.env.BASECAMP_CORE || "").split(/\s+/).filter(Boolean);
const APPS = (process.env.BASECAMP_APPS || "evm_signer_ui").split(/\s+/).filter(Boolean);
const WAIT = parseInt(process.env.BC041_WAIT_MS || "10800000", 10);
const CP_WAIT = parseInt(process.env.BC041_CHECKPOINT_WAIT_MS || "21600000", 10);
const HOST_CAP_MS = 20000;
mkdirSync(`${OUT}/signer`, { recursive: true });
const st = { fresh: "", chain: {}, approvals: [], relayerSince: 0 };
// Resuming (hook.sh, BC041_KEEP=1): when a later step failed, the zone, the fork, the chain service and the proofs are
// kept and this test runs again in a new Basecamp from the step BC041_RESUME_FROM names (a prefix of its title), with
// the state the earlier Basecamp saved after its last passing step (BC041_RESUME_STATE). The first SETUP_STEPS steps
// (Basecamp, the modules, the host's setup, the session, connect) run every time; the steps in between are logged as
// skipped, with the Basecamp that passed them named in the record (hook.sh).
const RESUME_FROM = process.env.BC041_RESUME_FROM || "";
// BC041_GASDROP=1 (RFP-022 U.5, Priv.7): the view as it opens, its gas-drop box checked; the network's relayer (behind
// the test network's gateway) pays the private claim's and burn's LEZ fees; the user holds no native LEZ and nobody funds
// it. The run ends after the burn: the steps of the whole round trip (checkpoint, admin, release, revocation) are skipped.
const GASDROP = process.env.BC041_GASDROP === "1";
const SETUP_STEPS = 5;
if (RESUME_FROM) Object.assign(st, JSON.parse(readFileSync(process.env.BC041_RESUME_STATE, "utf8")), { chain: {} });
let resumed = false, stepCount = 0;
function saveState() { writeFileSync(`${OUT}/state.json`, JSON.stringify({ ...st, chain: undefined }, null, 1) + "\n"); }

// ---- secrets: read from their files here, never logged, never in an error ----------------------------------------
const KEYFILES = (process.env.BC041_KEYFILES || "").split(/\s+/).filter(Boolean);
const PASSWORD = process.env.BC041_PASSWORD_FILE ? readFileSync(process.env.BC041_PASSWORD_FILE, "utf8").replace(/\n$/, "") : "";
// The phrases (the user's, the admin's: typed into the view only) and lez_core's wallet password (the host's set-up).
const USER_PHRASE = readFileSync(process.env.BC041_USER_PHRASE_FILE, "utf8").trim();
const ADMIN_PHRASE = process.env.BC041_ADMIN_PHRASE_FILE ? readFileSync(process.env.BC041_ADMIN_PHRASE_FILE, "utf8").trim() : "";
const LEZCORE_PASSWORD = readFileSync(process.env.BC041_LEZCORE_PASSWORD_FILE, "utf8").trim();
const SECRETS = [PASSWORD, USER_PHRASE, ADMIN_PHRASE, LEZCORE_PASSWORD, ...KEYFILES.map((f) => readFileSync(f, "utf8").trim())].filter((s) => s.length >= 8);
const scrub = (s) => SECRETS.reduce((t, x) => t.split(x).join("<secret>"), String(s));

let failed = "";
function step(name, fn, { last = false, roundTrip = false } = {}) {
  const index = stepCount++;
  test(name, async (app) => {
    if (failed) throw new Error(`not run: "${failed}" failed`);
    if (GASDROP && roundTrip) { log({ step: name, skipped: "not in the gas drop's run (it ends after the burn)" }); return; }
    if (RESUME_FROM && index >= SETUP_STEPS && !resumed) {
      if (name.startsWith(RESUME_FROM)) { resumed = true; log({ resumed_at: name }); }
      else if (last) { failed = name; throw new Error(`BC041_RESUME_FROM "${RESUME_FROM}" names no step`); }
      else { log({ step: name, skipped: "passed in an earlier Basecamp of this run (resumed after a later step failed there)" }); return; }
    }
    const t0 = Date.now();
    try { await fn(app); log({ step: name, ok: true, ms: Date.now() - t0 }); saveState(); }
    catch (e) { failed = name; const m = scrub(e.message); log({ step: name, ok: false, ms: Date.now() - t0, error: m }); throw new Error(m); }
  });
}
function check(cond, what) { if (!cond) throw new Error(`check failed: ${what}`); log({ check: what }); }
const has = (text, part) => String(text).indexOf(part) >= 0;
const hex = (h) => String(h || "").toLowerCase().replace(/^0x/, "");
const word = (data, i) => BigInt("0x" + hex(data).slice(64 * i, 64 * (i + 1)));

function ops(args) {
  const t0 = Date.now();
  let out = "";
  // No shell: each word of `args` is one argument of ops.sh (a note such as "the candidate's wait (Delta 3600 s)" is
  // passed as words, not parsed).
  const [cmd, ...pre] = process.env.BC041_OPS.trim().split(/\s+/);
  try { out = execFileSync(cmd, [...pre, ...String(args).trim().split(/\s+/)], { encoding: "utf8", maxBuffer: 64 << 20, stdio: ["ignore", "pipe", "pipe"] }); }
  catch (e) { log({ ops: args, ms: Date.now() - t0, exit: e.status, out: String(e.stdout || "").slice(-1500), err: String(e.stderr || "").slice(-1500) }); throw new Error(`ops ${args}: exit ${e.status}: ${String(e.stderr || "").slice(-300)}`); }
  log({ ops: args, ms: Date.now() - t0, exit: 0, out: out.slice(-1500) });
  const last = out.trim().split("\n").pop();
  try { return JSON.parse(last); } catch (e) { return last; }
}
const ENV = ops("env");
// The chains' own state (not the view's, not the module's): ops.sh chain.
function chain(label) {
  const j = ops(`chain ${st.fresh}`);
  appendFileSync(`${OUT}/chain-checks.jsonl`, JSON.stringify({ t: new Date().toISOString(), label, ...j }) + "\n");
  st.chain[label] = j;
  return j;
}
const lezTx = (j, txHash) => j.lez.txs.find((t) => hex(t.tx) === hex(txHash));

// ---- Basecamp: its inspectors and sidebar ---------------------------------------------------------------------------
async function shownToggle(app, name) {
  for (const id of await idsOf(app, "objectName", `moduleRow.loadToggle.${name}`)) {
    const r = await app.inspector.send("evaluate", { objectId: id, expression: "visible ? text : ''" });
    if (!r.error && r.result) return { id, text: r.result };
  }
  return null;
}
// A visible item whose text is exactly `text`, clicked by id (the framework's findAndClick matches a substring).
async function clickText(app, text) {
  const r = await app.findByProperty("text", text);
  for (const m of r.matches ?? []) {
    const v = await app.inspector.send("evaluate", { objectId: m.id, expression: "visible && width > 0 && height > 0" });
    if (v.result !== true) continue;
    const c = await app.inspector.send("click", { objectId: m.id });
    if (c.error) throw new Error(`click ${text}: ${c.error}`);
    log({ click_text: text, type: m.type });
    await sleep(300);
    return;
  }
  throw new Error(`no visible item with the text ${text}`);
}
async function load(app, inspector, name, timeout) {
  await clickName(app, await sidebarSection(app, "Settings"));
  await sleep(500);
  await clickText(app, inspector);
  await sleep(800);
  await waitFor(app, async () => { if (!(await shownToggle(app, name))) throw new Error("no row"); }, 30000, `${name} in the ${inspector}`);
  const t = await shownToggle(app, name);
  const t0 = Date.now();
  if (t.text === "Load") {
    const r = await app.inspector.send("click", { objectId: t.id });
    if (r.error) throw new Error(`click Load ${name}: ${r.error}`);
    log({ click: `moduleRow.loadToggle.${name}`, inspector });
  }
  await waitFor(app, async () => {
    if (inspector === "Apps Inspector" && (await idsOf(app, "objectName", `sidebar.app.${name}`)).length > 0) return;
    const u = await shownToggle(app, name);
    if (!u || u.text !== "Unload") throw new Error(u ? u.text : "no row");
  }, timeout, `${name} loaded`);
  return { was: t.text, load_ms: Date.now() - t0 };
}
async function openApp(app, name) { await clickName(app, `sidebar.app.${name}`); await sleep(900); }

// ---- the view -------------------------------------------------------------------------------------------------------
const get = (app, expr) => evalIn(app, V, expr);
const getJson = async (app, expr) => JSON.parse(await get(app, `JSON.stringify(${expr})`));
async function idle(app, ms = WAIT) {
  await waitFor(app, async () => { const b = await get(app, "busy"); if (b !== 0) throw new Error(`busy ${b}`); }, ms, "the view's calls to finish");
}
// The view's page scrolls (its Flickable page.flick): an item is brought into the visible part before it is clicked,
// as a person scrolls to it (the inspector clicks at the item's centre in the window).
async function reveal(app, name) {
  const r = await evalIn(app, name, `(function () {
    var f = null, p = parent;
    while (p) { if (p.objectName === "page.flick") { f = p; break; } p = p.parent; }
    if (!f) return "not in the page";
    var q = mapToItem(f.contentItem, 0, 0);
    if (q.y >= f.contentY + 8 && q.y + height <= f.contentY + f.height - 8) return "shown";
    f.contentY = Math.max(0, Math.min(q.y - f.height / 3, f.contentHeight - f.height));
    return "scrolled to " + Math.round(f.contentY);
  })()`);
  if (r !== "shown" && r !== "not in the page") { log({ reveal: name, r }); await sleep(300); }
}
async function toTop(app) { await get(app, "(function () { page.contentY = 0; return true; })()"); await sleep(200); }
async function click(app, name) {
  await sleep(100);
  const vis = await evalIn(app, name, "visible && enabled");
  if (vis !== true) throw new Error(`${name} is not visible and enabled`);
  await reveal(app, name);
  await clickName(app, name);
}
async function tab(app, name) { await click(app, `tab.${name}`); await sleep(250); }
async function setField(app, name, value) {   // the admin's typed value (not secret)
  const r = await app.inspector.send("setProperty", { objectId: await idOf(app, name), property: "text", value });
  if (r.error) throw new Error(`${name}: ${r.error}`);
  log({ typed: name, value });
}
async function approve(app, titlePart, shotName) {   // the view's own review prompt (what the user is about to do)
  await waitFor(app, async () => { if ((await get(app, "approval !== null")) !== true) throw new Error(`no prompt; the view: ${await get(app, "lastError || 'busy ' + busy")}`); }, 60000, "the view's review prompt");
  const title = await get(app, "approval.title");
  check(has(title, titlePart), `the view's review prompt is for "${titlePart}" (${title})`);
  if (shotName) await shot(app, shotName);
  await click(app, "approval.approve");
}
async function picture(app, name) { await idle(app); await sleep(300); await shot(app, name); }
async function userWaits(app, untilExpr) {   // the view's clock moves on past `until` (the user waits)
  const ms = await get(app, `(function () { var ms = Math.max(0, ${untilExpr} - now()) + 1000; clockOffset += ms; return ms; })()`);
  log({ waited_ms: ms, on: "the view's clock", until: untilExpr });
  return ms;
}
// A module call through the view's `logos` (Basecamp's bridge), synchronous; `secret` calls are never logged as sent.
async function callModule(app, module, method, args, { secret = false, quiet = false } = {}) {
  const expr = `JSON.stringify(logos.callModule(${JSON.stringify(module)}, ${JSON.stringify(method)}, ${JSON.stringify(args)}))`;
  const r = await app.inspector.send("evaluate", { objectId: await idOf(app, V), expression: expr });
  if (r.error) throw new Error(`${module}.${method}: ${secret ? scrub(r.error) : r.error}`);
  let v = r.result; for (let i = 0; i < 4 && typeof v === "string"; i++) { try { v = JSON.parse(v); } catch (e) { break; } }
  if (!quiet) log({ host_call: `${module}.${method}`, args: secret ? "<secret>" : JSON.stringify(args).slice(0, 600), reply: scrub(JSON.stringify(v)).slice(0, 2000) });
  return v;
}
async function wallet(app, method, params) {
  const r = await callModule(app, "ferrata_bridge_module", "wallet", [JSON.stringify({ method, params })], { quiet: true });
  log({ host_call: `wallet ${method}`, params: JSON.stringify(params).slice(0, 400), reply: JSON.stringify(r).slice(0, 2000) });
  return r;
}
// The relayer daemon's lines since the last read (ferrata_relayer_module status), appended to the record.
async function relayerLines(app) {
  const s = await callModule(app, "ferrata_relayer_module", "status", [JSON.stringify({ since: st.relayerSince })], { quiet: true });
  for (const e of s.events || []) appendFileSync(`${OUT}/relayer-events.jsonl`, JSON.stringify(e) + "\n");
  if (typeof s.events_total === "number") st.relayerSince = s.events_total;
  return s;
}

// ---- evm_signer_ui: the person approving a send -----------------------------------------------------------------------
const sget = (app, expr) => evalIn(app, SIGNER, expr);
async function signerState(app) {
  return JSON.parse(await sget(app, `JSON.stringify({ ready: root.ready, showing: root.showing, queue: root.queue,
    status: root.backend ? root.backend.statusText : "", error: root.backend ? root.backend.lastError : "",
    handle: root.backend ? root.backend.renderedHandle : "" })`));
}
async function textsOf(app, name) {
  const out = [];
  for (const id of await idsOf(app, "objectName", name)) {
    const r = await app.inspector.send("evaluate", { objectId: id, expression: "visible ? String(typeof heading === 'string' && heading !== '' ? heading : text) : null" });
    if (!r.error && r.result !== null && r.result !== undefined) out.push(r.result);
  }
  return out;
}
// A relayer's request in the Signer app's queue, by the purpose it states ("Ferrata relayer: release, call 0x…").
const relayers = (name) => (e) => has(String(e.purpose || ""), `Ferrata relayer: ${name.replace("relayer-", "")},`);
async function signerHas(app, name) {
  try { const s = await signerState(app); return (s.ready && s.queue.find(relayers(name))) || null; } catch (e) { return null; }
}
// Opens the Signer app, takes the request (shown already by the intent the view raised, or clicked in the queue), records
// its three sections, sets the keystore password into its field, clicks Approve once armed, and records the outcome.
// The request is the one the view named (`wantHandle`), or the relayer's by its purpose. Another in front of it can only be
// the relayer withdrawing its fee, which the person decides first, as the relayer's.
async function signerApprove(app, name, { timeout = 600000, wantHandle = "" } = {}) {
  const wanted = wantHandle ? (e) => e.handle === wantHandle : relayers(name);
  await openApp(app, "evm_signer_ui");
  let s = null;
  await waitFor(app, async () => {
    s = await signerState(app);
    if (!s.ready) throw new Error("the Signer app is not ready");
    if (!s.queue.some(wanted)) throw new Error(`no such request (${s.status}: ${s.queue.map((e) => e.purpose).join("; ")})`);
  }, timeout, `a signing request in the Signer app (${name})`);
  const first = s.showing ? s.queue.find((e) => e.handle === s.handle) : null;
  if (first && !wanted(first)) {
    check(first.requester === "tx_sender_module" && relayers("claimOwed")(first), `in front of ${name}: the relayer's fee withdrawal (${first.requester}: ${first.purpose})`);
    await signerApprove(app, "relayer-claimOwed", { timeout: 60000, wantHandle: first.handle });
    return signerApprove(app, name, { timeout, wantHandle });
  }
  const n = st.approvals.length + 1, tag = `s${String(n).padStart(2, "0")}-${name}`;
  let how = "shown by the intent evm.signing.approve";
  if (!s.showing) {
    await shot(app, `${tag}-a-queue`);
    const q = s.queue.find(wanted);
    const text = (q.requester || "unknown") + " — " + (q.purpose || "signature") + "  [" + String(q.handle).substring(0, 12) + "]";
    await clickText(app, text);
    how = `clicked in the queue (${s.queue.length} waiting): ${text}`;
    await waitFor(app, async () => { if ((await sget(app, "root.showing")) !== true) throw new Error("not shown"); }, 30000, "the request shown");
  }
  await sleep(700);
  const req = JSON.parse(await sget(app, `JSON.stringify({ handle: root.backend.renderedHandle, bundle_id: root.backend.renderedBundleId,
    requester: root.backend.renderedRequester, collects: root.backend.renderedCollects, needs_secret: root.needsSecret,
    signer_line: root.signerLine, status: root.backend.statusText })`));
  req.name = name; req.how = how; req.at = new Date().toISOString();
  req.sections = {};
  for (const k of ["sectionRequester", "claimLine", "noClaimLine", "sectionSigned", "renderLine", "sectionInterpretation", "interpretationLine", "noInterpretationLine", "signerLine"]) {
    req.sections[k] = await textsOf(app, k);
  }
  if (wantHandle) { req.view_named = wantHandle; req.same_as_the_view_named = req.handle === wantHandle; log({ signer_handle: req.handle, view_named: wantHandle, same: req.handle === wantHandle }); }
  check(req.sections.sectionRequester.length > 0 && req.sections.sectionSigned.length > 0, `the request's sections are on screen (${name}: ${req.sections.sectionRequester.join(" ")})`);
  await shot(app, `${tag}-b-request`);
  if (req.needs_secret) {
    const r = await app.inspector.send("setProperty", { objectId: await idOf(app, "vaultPasswordField"), property: "text", value: PASSWORD });
    if (r.error) throw new Error(`the password field: ${scrub(r.error)}`);
    log({ typed: "vaultPasswordField", value: "<the keystore password, not recorded>" });
  }
  await waitFor(app, async () => { const t = await evalIn(app, "signerApproveButton", "text + '|' + enabled"); if (t !== "Approve|true") throw new Error(t); }, 20000, "Approve armed after the dwell");
  await shot(app, `${tag}-c-armed`);
  const c = await app.inspector.send("click", { objectId: await idOf(app, "signerApproveButton") });
  if (c.error) throw new Error(`click Approve: ${c.error}`);
  log({ click: "signerApproveButton", request: name, handle: req.handle });
  await waitFor(app, async () => {
    const a = await signerState(app);
    if (a.showing && a.handle === req.handle) throw new Error(`still shown (${a.status} ${a.error})`);
  }, 120000, "the request decided");
  await sleep(500);
  const after = await signerState(app);
  req.after = { status: after.status, error: after.error, queue: after.queue.length };
  writeFileSync(`${OUT}/signer/${tag}.json`, scrub(JSON.stringify(req, null, 2)) + "\n");
  st.approvals.push({ tag, name, handle: req.handle, requester: req.requester, status: after.status });
  // With another request waiting, the app's status line goes back to "1 waiting" within a second.
  const left = after.error === "" && after.queue.length > 0 && !after.queue.some((e) => e.handle === req.handle);
  check(has(after.status, "Approved") || left, `approved in evm_signer_ui (${name}): ${after.status}${after.error ? " " + after.error : ""}`);
  await shot(app, `${tag}-d-approved`);
  await openApp(app, "ferrata_bridge_ui");
  return req;
}
// The view's send waits for the Logos signer: the view says so, then the person approves it in the Signer app.
async function viewSend(app, name, shotName) {
  await waitFor(app, async () => { if ((await get(app, "approvalText")) === "") throw new Error(await get(app, "lastError")); }, 300000, `the ${name} waits for the Logos signer`);
  const text = await get(app, "approvalText");
  check(has(await evalIn(app, "header.job", "text"), "Approve this"), `the view names the request: ${text.slice(0, 200)}`);
  const m = /handle ([0-9a-zA-Z_-]+)/.exec(text);
  if (shotName) await shot(app, shotName);
  return signerApprove(app, name, { wantHandle: m ? m[1].replace(/[.,]$/, "") : "" });
}
// A relayer send (not raised by the view): waits for its request in the Signer app, approves it.
async function relayerSend(app, name, timeout) {
  await waitFor(app, async () => { await relayerFees(app); if (!(await signerHas(app, name))) throw new Error("no request yet"); }, timeout, `the relayer's ${name} in the Signer app`);
  return signerApprove(app, name, { timeout: 60000 });
}
// The relayer's own send after a release: it withdraws what the vault credited it (`claimOwed`). It waits in the Signer app
// like any send, holds the relayer's other work and stands in front of the next request, so it is decided when it comes.
async function relayerFees(app, timeout = 0) {
  for (const t0 = Date.now(); ; await sleep(3000)) {
    await relayerLines(app);
    const q = await signerHas(app, "claimOwed");
    if (q) return await signerApprove(app, "relayer-claimOwed", { timeout: 60000, wantHandle: q.handle });
    if (Date.now() - t0 >= timeout) { if (timeout) log({ relayer_fees: `no claimOwed request in the Signer app within ${timeout} ms` }); return null; }
  }
}

// ---- from roundtrip.mjs's run section: reading positions and the registry again, a job's progress ----------------
// The positions read again (positions.recover) until `ok` holds: the view's call is cut at 20 s, and lez_core first syncs
// the blocks made since its last read (190 after the fee's proof in bc041-9: "async callMethod timed out", the claim
// then held as "waiting for the root import"). `ok` answers true, or what it saw.
async function readPositions(app, ok, what, ms = 900000, button = "positions.recover") {
  let tries = 0;
  await waitFor(app, async () => {
    tries++;
    await click(app, button);
    await idle(app);
    const r = await ok();
    if (r !== true) throw new Error(`not yet, try ${tries}: ${r} (${await get(app, "lastError")})`);
  }, ms, what);
  log({ positions_read: what, tries });
}
const depositStates = async (app) => get(app, "positions && positions.deposits ? positions.deposits.map(function (d) { return d.state; }).join(', ') : 'none'");

// The registry read again until the module has answered: the view's call is cut at 20 s, and while lez_core first syncs
// the zone (its wallet's first open in this Basecamp) the module's reads can take longer ("async callMethod timed out").
async function readRegistry(app, ready, what) {
  let tries = 0;
  await waitFor(app, async () => {
    tries++;
    await click(app, "registry.refresh");
    await idle(app);
    if ((await get(app, ready)) !== true) throw new Error(`not read yet, try ${tries} (${await get(app, "lastError")})`);
  }, 600000, what);
  log({ registry_read: what, tries });
}
async function jobOf(app, kind) {
  await waitFor(app, async () => { if ((await get(app, `${kind}Job !== null`)) !== true) throw new Error(`no ${kind} job: ${await get(app, "lastError")}`); }, 60000, `the ${kind}'s job`);
  return getJson(app, `${kind}Job`);
}
async function jobDone(app, kind) {
  await waitFor(app, async () => { if ((await get(app, `jobOver(${kind}Job)`)) !== true) throw new Error(await get(app, `${kind}Job.state`)); }, WAIT, `the ${kind}'s job done`);
  const j = await getJson(app, `${kind}Job`);
  log({ job_done: kind, id: j.id, state: j.state, elapsed_ms: j.elapsed_ms, proving_ms: j.proving_ms, tx_hash: j.tx_hash, phases: j.phases.map((p) => p.state) });
  check(j.state === "settled", `the ${kind}'s job ${j.id} settled (${j.state}${j.error ? ": " + j.error : ""}) after ${j.elapsed_ms} ms, its proof ${j.proving_ms} ms`);
  return j;
}
async function whileProving(app, kind, shotName) {
  await waitFor(app, async () => { const s = await get(app, `${kind}Job ? ${kind}Job.state : ""`); if (s === "" || s === "queued") throw new Error(s); }, 300000, `the ${kind}'s job past queued`);
  const j = await getJson(app, `${kind}Job`);
  if (j.state === "proving") {
    check((await evalIn(app, `${kind}.submit`, "enabled")) === false, `while job ${j.id} proves, the view's ${kind} button is disabled`);
    await sleep(4000);
    log({ job_in_progress: kind, id: j.id, text: await evalIn(app, `${kind}.job`, "text") });
    await shot(app, shotName);
  } else log({ job_in_progress: kind, id: j.id, state: j.state });
}

// ---- the network session: what this run adds to roundtrip.mjs's helpers ------------------------------------------------
// The phrase typed into the view's phrase field one character at a time (the field's own key handler, phraseChar): it
// never sits in a text property, a log or this test's records.
async function typePhrase(app, phrase) {
  const id = await idOf(app, V);
  await get(app, "(function () { phraseClear(); return true; })()");
  for (const ch of phrase) {
    const r = await app.inspector.send("evaluate", { objectId: id, expression: `(function () { phraseChar(${ch.charCodeAt(0)}); return true; })()` });
    if (r.error) throw new Error("typing the phrase: the view refused a key");
  }
  log({ typed: "net.phrase", value: "<the phrase, not recorded>", words: await get(app, "phraseWords") });
}
// A module call asked as the mini-app asks its own (callModuleAsync), its reply kept in an item of the view until it is
// read: the test framework gives up on a synchronous one after 15 s.
let longCalls = 0;
async function longModuleCall(app, module, method, args) {
  const name = `host.reply.${++longCalls}`;
  const expr = `(function () { var o = Qt.createQmlObject('import QtQuick; Item { objectName: "${name}"; visible: false; property string text: "" }', root);
    logos.callModuleAsync(${JSON.stringify(module)}, ${JSON.stringify(method)}, ${JSON.stringify(args)}, function (r) { o.text = JSON.stringify({ reply: r }); });
    return true; })()`;
  const r = await app.inspector.send("evaluate", { objectId: await idOf(app, V), expression: expr });
  if (r.error) throw new Error(`${module}.${method}: ${scrub(r.error)}`);
  let v = null;
  await waitFor(app, async () => { v = await evalIn(app, name, "text"); if (!v) throw new Error("no reply yet"); }, 120000, `${module}.${method}'s reply`);
  v = JSON.parse(v).reply;
  for (let i = 0; i < 4 && typeof v === "string"; i++) { try { v = JSON.parse(v); } catch (e) { break; } }
  return v;
}
// lez_core's wallet made from the phrase (Basecamp's set-up, before the person opens the mini-app's session): create_new
// with the host's own password (the module never sees it), then restore_storage from the phrase; its accounts listed.
async function lezCoreFromPhrase(app, phrase, setup) {
  const dir = process.env.BC041_LEZCORE_DIR;
  // lez_core writes its wallet to disk before it answers. On a busy disk that takes longer than the 15 s the UI test
  // framework gives one evaluation, or the 20 s Basecamp gives a module: so each call is asked as the mini-app asks its
  // own, and lez_core answers the next one when it is done.
  const lezCore = async (method, args = []) => await longModuleCall(app, "lez_core", method, args);
  const accounts = async () => await lezCore("list_accounts");
  const late = (v) => !!v && typeof v === "object" && has(v.message || "", "timed out");
  const created = await lezCore("create_new", [`${dir}/wallet_config.json`, `${dir}/storage.json`, LEZCORE_PASSWORD, true]);
  let made = typeof created === "string" && created.trim().split(/\s+/).length >= 12;
  setup.lez_core_create_new = made ? "a new wallet (it answered with a mnemonic of its own: not recorded, replaced by the restore)" : `no wallet: ${scrub(JSON.stringify(created)).slice(0, 200)}`;
  if (late(created)) {
    await waitFor(app, async () => { const a = await accounts(); if (!Array.isArray(a)) throw new Error(`not yet: ${JSON.stringify(a).slice(0, 200)}`); }, 300000, "lez_core's new wallet");
    made = true;
    setup.lez_core_create_new = "a new wallet (Basecamp stopped waiting after 20 s, lez_core went on; its mnemonic is replaced by the restore)";
  }
  log({ host_call: "lez_core.create_new", args: "<config, storage, the host's password>", reply: setup.lez_core_create_new });
  check(made, "lez_core.create_new made a wallet (the run's set-up)");
  const depth = parseInt(process.env.BC041_RESTORE_DEPTH || "2", 10);
  // lez_core reads every block of the zone while it restores (4 s when run abc-4 began, 11 s after 18 minutes, 20 s after
  // 43), and Basecamp stops waiting for a module after 20 s. lez_core goes on, and answers the next call when it is done:
  // the restore is there once its accounts are others than those of the wallet create_new made.
  const made0 = JSON.stringify(await accounts()), t0 = Date.now();
  let restored = await lezCore("restore_storage", [phrase, depth]);
  if (late(restored)) {
    log({ host_call: "lez_core.restore_storage", args: `<the phrase>, depth ${depth}`, reply: "Basecamp stopped waiting after 20 s; lez_core goes on" });
    await waitFor(app, async () => {
      const now = await accounts();
      if (!Array.isArray(now) || !now.length || JSON.stringify(now) === made0) throw new Error(`still restoring: ${JSON.stringify(now).slice(0, 200)}`);
    }, 1200000, "lez_core's accounts after the restore");
    restored = 0;
  }
  setup.lez_core_restore_ms = Date.now() - t0;
  setup.lez_core_restore_storage = { depth, reply: restored };
  log({ host_call: "lez_core.restore_storage", args: `<the phrase>, depth ${depth}`, reply: JSON.stringify(restored), ms: setup.lez_core_restore_ms });
  check(String(restored) === "0", `lez_core.restore_storage from the phrase answered ${JSON.stringify(restored)} (0: success)`);
  setup.lez_core_save = await lezCore("save");
  setup.lez_core_sequencer = await lezCore("get_sequencer_addr");
  setup.lez_core_accounts = await accounts();
  log({ lez_core: { save: setup.lez_core_save, sequencer: setup.lez_core_sequencer, accounts: setup.lez_core_accounts } });
}
// The person opens the mini-app's network session: a bare LEZ RPC address (the run's zone), Ethereum through Logos
// Core's eth_rpc_module, the depositor's address, the phrase typed; then Open.
async function openNet(app, phrase, tag) {
  await toTop(app);
  if ((await evalIn(app, "net.bare", "checked")) !== true) await click(app, "net.bare");
  await setField(app, "net.address", ENV.sequencer);
  if ((await evalIn(app, "net.ethLogos", "checked")) !== true) await click(app, "net.ethLogos");
  await setField(app, "net.depositor", ENV.depositor);
  await typePhrase(app, phrase);
  check((await get(app, "canOpen()")) === true, "the view can open: an address and 12 words");
  await picture(app, `${tag}-a-network-panel-filled`);
  await click(app, "net.open");
  await waitFor(app, async () => { if ((await get(app, "netOpening")) === true) throw new Error("opening"); }, 600000, "the open answered");
  const status = await get(app, "netStatus");
  log({ net_status: status });
  check((await get(app, "netOpen")) === true, `the network session is open: ${status.slice(0, 600)}`);
  const s = await getJson(app, "netSession");
  delete s.words_sealed;
  check((await get(app, "phraseLen")) === 0, "the phrase field is empty after the open");
  await idle(app);
  await picture(app, `${tag}-b-session-open`);
  return { status, session: s };
}
// The module's own count of every call it made, by target and method. With a session open only its view may call the
// module (each call under the session's key): the view's `info` carries the count (header.refresh). With none open the
// host asks `wallet calls`.
async function calls(app, reset = false) {
  if ((await get(app, "netOpen")) === true) {
    check(!reset, "the count is reset only while no session is open");
    await get(app, "(function () { refreshInfo(); return true; })()");   // the view's own info call (its header's Refresh)
    await idle(app, 120000);
    const c = await getJson(app, "info && info.calls ? info.calls : null");
    check(!!c && !!c.targets, "the view's info carries the module's count of its calls");
    return c;
  }
  const r = await wallet(app, "calls", reset ? { reset: true } : {});
  check(r.ok === true, `wallet calls: ${r.error ?? ""}`);
  return r.result;
}
async function closeInView(app) {
  await toTop(app);
  await click(app, "net.close");
  await waitFor(app, async () => { if ((await get(app, "netOpen")) !== false) throw new Error("still open"); }, 120000, "the session closed in the view");
}
const ALLOWED_TARGETS = ["lez_core", "eth_rpc_module", "tx_sender_module", "ferrata_relayer_module", "LEZ JSON-RPC"];
function targetsOf(c) {
  const t = c && (c.by_target || c.targets || c.calls || c);
  return Array.isArray(t) ? t.map((x) => x.target) : Object.keys(t || {});
}
async function claimOf(app, leaf, ok, what) {
  await tab(app, "positions");
  await readPositions(app, async () => { const s = await get(app, `positions && positions.deposits ? JSON.stringify(positions.deposits.filter(function (d) { return d.leaf_index === ${leaf}; }).map(function (d) { return d.state; })) : 'none'`); return ok(s) || s; }, what);
}
// A job of `kind` other than the one the view held before (`oldId`), followed to its end.
async function newJobDone(app, kind, oldId, timeout = WAIT) {
  await waitFor(app, async () => { if ((await get(app, `!!${kind}Job && ${kind}Job.id !== ${JSON.stringify(oldId)} && jobOver(${kind}Job)`)) !== true) throw new Error(`${await get(app, `${kind}Job ? ${kind}Job.state : ''`)} ${await get(app, "lastError")}`); }, timeout, `the new ${kind} job done`);
  const j = await getJson(app, `${kind}Job`);
  log({ job_done: kind, id: j.id, state: j.state, elapsed_ms: j.elapsed_ms, tx_hash: j.tx_hash, phases: (j.phases || []).map((p) => p.state) });
  return j;
}
// The transaction a reply names (by hash), else the newest one the zone has now that it did not have `before`.
function txOf(j, h, before) {
  const t = h ? lezTx(j, h) : null;
  if (t || !before) return t;
  const fresh = j.lez.txs.filter((x) => !before.lez.txs.some((b) => b.tx === x.tx));
  return fresh.length ? fresh[fresh.length - 1] : null;
}
// The module has read every block of the zone, and the burn tree it made from them has the root the checkpoint has.
function zoneAgrees(p, checkpoint) {
  const z = p.zone_read || {};
  check(z.whole === true && !z.trouble, `the zone's blocks ${z.from} to ${z.read_to} read by the module, its head ${z.head}`);
  check(z.burns === checkpoint.burnCount && hex(z.burn_root) === hex(checkpoint.burnRoot), `the module's burn tree is the checkpoint's: ${z.burns} burns, root ${z.burn_root}`);
}
// A LEZ admin call of the admin's session: prepared by the module, shown in the view's approval, approved there, then
// signed by the module (the role's account, the fee paid by public /0) and sent; followed to its job's end.
async function lezAdminCall(app, button, titlePart, shotName) {
  const before = await get(app, "ethJob ? ethJob.id : ''");
  await click(app, button);
  await approve(app, titlePart, shotName);
  await waitFor(app, async () => { if ((await get(app, `!!ethJob && ethJob.id !== ${JSON.stringify(before)} && jobOver(ethJob)`)) !== true) throw new Error(`${await get(app, "ethJob ? ethJob.state : ''")} ${await get(app, "lastError")}`); }, 900000, `the ${button} job ended`);
  const job = await getJson(app, "ethJob");
  log({ lez_admin: button, state: job.state, error: job.error ?? null, result: job.result ?? null, admin_text: await get(app, "adminText") });
  return job;
}
async function lezGate(app) {
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry read again");
  const g = await getJson(app, "registry");
  return g.tokens && g.tokens[0] ? g.tokens[0].lez : null;
}
// Refused before anything was signed: the view's error banner says so, and no approval was asked.
async function refusedInView(app, button, what) {
  await get(app, "(function () { lastError = ''; return true; })()");
  await click(app, button);
  await waitFor(app, async () => { if ((await get(app, "lastError")) === "") throw new Error("no answer yet"); }, 120000, `the module's answer to ${button}`);
  const e = await get(app, "lastError");
  log({ refused: button, error: e });
  check(/refused before anything was signed/i.test(e), `${what}: ${e.slice(0, 400)}`);
  check((await get(app, "approval === null")) === true, `no approval was asked for ${button}`);
  return e;
}

// ---- the run ----------------------------------------------------------------------------------------------------------
step("Basecamp opens the mini-app", async (app) => {
  await waitFor(app, async () => { if ((await get(app, "inLogos")) !== true) throw new Error("the page is not loaded"); }, 120000, "the view");
  await sleep(1000);
  check((await get(app, "inLogos")) === true && (await get(app, "transport")) === "module", "inside Logos: the view's transport is the core module");
  await shot(app, "n01-basecamp-opens-the-mini-app");
});

step("every module of the run loaded in this Basecamp (Module Inspector, Apps Inspector); no chain service", async (app) => {
  const loaded = {};
  for (const m of CORE) { loaded[m] = await load(app, "Module Inspector", m, 180000); log({ loaded: m, ...loaded[m] }); }
  await sleep(1500);
  await shot(app, "n02-module-inspector-every-core-module-loaded");
  for (const a of APPS) { loaded[a] = await load(app, "Apps Inspector", a, 120000); log({ loaded_app: a, ...loaded[a] }); }
  await sleep(1500);
  await openApp(app, "evm_signer_ui");
  await waitFor(app, async () => { const s = await signerState(app); if (!s.ready) throw new Error(`not ready: ${s.status}`); }, 60000, "the Signer app ready");
  const s0 = await signerState(app);
  check(s0.ready && !s0.showing && s0.queue.length === 0, `the Signer app is ready, nothing waiting (${s0.status})`);
  await openApp(app, "ferrata_bridge_ui");
  const versions = {};
  for (const m of CORE.filter((x) => !["lez_core", "ferrata_bridge_module"].includes(x))) versions[m] = await callModule(app, m, "version", []);
  check(ENV.chain_url === "", "this run names no chain service (ops env: chain_url empty)");
  writeJson("loaded.json", { loaded, versions });
  await calls(app, true);
});

step("the host's setup: signing roles, the Ethereum endpoint, the keys, lez_core's wallet from the phrase, the relayer", async (app) => {
  const setup = {};
  setup.keystore = await callModule(app, "keystore_module", "configure", [JSON.stringify({ approvers: ["evm_signer_ui"], custodians: ["evm_keystore_ui", "evm_keystore_cli"], managers: ["signer_manager_module"] })]);
  setup.signer_manager = await callModule(app, "signer_manager_module", "configure", [JSON.stringify({ approvers: ["evm_signer_ui"], custodians: ["evm_keystore_ui"], signers: ["keystore_module"] })]);
  setup.init_defaults = await callModule(app, "eth_rpc_module", "init_defaults", []);
  setup.chain_config = await callModule(app, "eth_rpc_module", "set_chain_config", [ENV.chain_id, JSON.stringify({ endpoint: ENV.rpc })]);
  setup.chain_enabled = await callModule(app, "eth_rpc_module", "set_chain_enabled", [ENV.chain_id, true]);
  setup.verify_chain_id = await callModule(app, "eth_rpc_module", "verify_chain_id", [ENV.chain_id]);
  check(has(JSON.stringify(setup.verify_chain_id), String(ENV.chain_id)), `eth_rpc_module reaches chain ${ENV.chain_id} (the run's anvil)`);
  setup.imports = [];
  for (const f of KEYFILES) {
    const key = readFileSync(f, "utf8").trim();
    let reply;
    try { reply = await callModule(app, "evm_keystore_cli", "import_private_key", [key, PASSWORD], { secret: true, quiet: true }); }
    catch (e) { reply = { error: scrub(e.message) }; }
    const text = scrub(JSON.stringify(reply));
    const addrs = [...new Set((text.match(/0x[0-9a-fA-F]{40}(?![0-9a-fA-F])/g) || []).map((a) => a.toLowerCase()))];
    setup.imports.push({ file: f.split("/").pop(), addresses: addrs });
    log({ imported: f.split("/").pop(), addresses: addrs });
  }
  const want = [ENV.relayer, ENV.depositor, ENV.freeze_authority].map((a) => a.toLowerCase());
  await waitFor(app, async () => {
    setup.accounts = await callModule(app, "signer_manager_module", "accounts", [], { quiet: true });
    const missing = want.filter((a) => !has(JSON.stringify(setup.accounts).toLowerCase(), a));
    if (missing.length) throw new Error(`missing ${missing.join(", ")}`);
  }, 120000, "the three accounts in signer_manager_module");
  await lezCoreFromPhrase(app, USER_PHRASE, setup);
  setup.relayer_start = await callModule(app, "ferrata_relayer_module", "start", [process.env.BC041_RELAYER_ARGS]);
  await waitFor(app, async () => { const r = await relayerLines(app); if (r.running !== true) throw new Error(JSON.stringify(r).slice(0, 300)); }, 60000, "the relayer daemon running");
  setup.host = await wallet(app, "host", { program_bin: `${ENV.tools}/ferrata_bridge.bin`, relayer: JSON.parse(process.env.BC041_RELAYER_CFG), admin: ENV.admin, freeze_authority: ENV.freeze_authority });
  check(setup.host.ok === true, `wallet host (this machine's settings: the bridge program's binary, the relayer module, the vault's role accounts): ${setup.host.error ?? ""}`);
  writeFileSync(`${OUT}/host-setup.json`, scrub(JSON.stringify(setup, null, 2)) + "\n");
});

step("the user opens the network session with the phrase: the zone's deployment found by its zone id, every check passed", async (app) => {
  const o = await openNet(app, USER_PHRASE, "n03-user");
  st.userSession = o.session;
  writeJson("user-session.json", o);
  const s = o.session;
  check(s.network_kind === "lez_rpc", `a bare LEZ RPC address (${s.network_kind})`);
  check(has(String(s.deployment_source), "FERRATA_DEPLOYMENT"), `the deployment named by this machine's settings: ${s.deployment_source}`);
  check(s.eth_sends === true && has(String(s.eth_via), "eth_rpc_module"), `Ethereum through eth_rpc_module, sends through tx_sender_module (${s.eth_via}, sends ${s.eth_sends})`);
  check(!!s.private_calls && typeof s.private_calls === "object" && !!s.private_calls.through, `private claims and burns through lez_core, its wallet checked: ${JSON.stringify(s.private_calls).slice(0, 600)}`);
  const c = await calls(app);
  writeJson("calls-after-open.json", c);
  log({ calls_after_open: c });
});

step("connect: the account and both sides' balances", async (app) => {
  await click(app, "wallet.connect");
  await waitFor(app, async () => { if ((await get(app, "selecting")) !== true) throw new Error("not selecting"); }, 10000, "account selection");
  await idle(app);
  await click(app, "wallet.account.0");
  await waitFor(app, async () => { if (!(await get(app, "connectedAccount"))) throw new Error("not connected"); }, 10000, "connected");
  await click(app, "header.refresh");
  await idle(app);
  const info = await getJson(app, "info");
  const j = chain("connected");
  check(hex(info.user.depositor) === hex(j.eth.user), "the account the view shows is the chain's depositor");
  check(String(info.user.eth_balance_wei) === String(j.eth.user_balance_wei), `the Ethereum balance the view shows equals anvil's (${j.eth.user_balance_wei} wei)`);
  await toTop(app);
  await picture(app, "n04-connected");
});

step("registry: the vault's token and its LEZ side (Init and Register applied before the user opened)", async (app) => {
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry through the module");
  check(has(await evalIn(app, "registry.token.0", "text"), "ETH  registered"), "ETH registered on the vault");
  log({ registry_lez: await evalIn(app, "registry.lez.0", "text"), registry_eth: await evalIn(app, "registry.token.0", "text"), registry_vault: await evalIn(app, "registry.vault", "text") });
  writeJson("registry-before-deposits.json", await getJson(app, "registry"));
  await picture(app, "n05-registry");
});

async function depositOnce(app, kind, tag) {
  await tab(app, "deposit");
  if ((await evalIn(app, "deposit.relayer", "visible")) === true) {
    if ((await get(app, "relayerOn")) === true) await click(app, "deposit.relayer");
    if ((await evalIn(app, "deposit.relayer.ack", "visible")) === true && (await evalIn(app, "deposit.relayer.ack", "checked")) !== true) await click(app, "deposit.relayer.ack");
  }
  if (kind === "public") {
    await click(app, "deposit.kind.public");
    if ((await evalIn(app, "deposit.public.ack", "checked")) !== true) await click(app, "deposit.public.ack");
    check((await get(app, "destKind")) === "public" && (await get(app, "destAccount")) === 0, "to the user's public account /0, acknowledged");
  } else {
    await click(app, "deposit.kind.private");
    check((await get(app, "destKind")) === "private", "to the user's private account");
  }
  const before = chain(`before the ${kind} deposit`);
  const shown = await get(app, "depositText");   // an earlier deposit's text, on screen until this one is sent (abc-4)
  await picture(app, `${tag}-a-deposit-${kind}`);
  await click(app, "deposit.review");
  await approve(app, "Deposit", `${tag}-b-deposit-review`);
  const approval = await viewSend(app, `deposit-${kind}`, `${tag}-c-deposit-waits-for-the-signer`);
  await waitFor(app, async () => { const t = await get(app, "depositText"); if (t === shown || !has(t, "Deposited")) throw new Error(`${t} ${await get(app, "lastError")}`); }, 300000, "the deposit sent");
  const text = await get(app, "depositText");
  check(has(text, kind === "public" ? "public account" : "private account"), `deposited to a ${kind} account: ${text}`);
  const j = chain(`after the ${kind} deposit`);
  const deps = j.eth.logs.Deposit;
  check(deps.length === before.eth.logs.Deposit.length + 1, `one Deposit log more on the vault (${deps.length})`);
  const d = deps[deps.length - 1];
  check(hex(d.topics[0]).endsWith(hex(j.eth.user)), "the Deposit log names the user's account as depositor");
  await picture(app, `${tag}-d-deposit-sent`);
  return { text, leaf: Number(word(d.data, 1)), tx: d.tx, approval };
}

step("deposit 1: to the user's private account, sent by tx_sender_module, approved in evm_signer_ui", async (app) => {
  st.depPriv = await depositOnce(app, "private", "n06");
});

step("deposit 2: to the user's public account /0 (its claim will be plaintext), approved in evm_signer_ui", async (app) => {
  st.depPub = await depositOnce(app, "public", "n07");
});

step("the operator's import of the user's deposits (not the user's steps)", async (app) => {
  const before = chain("before import");
  st.import = ops("import");
  const j = chain("after import");
  const fresh = j.lez.txs.filter((t) => !before.lez.txs.some((b) => b.tx === t.tx));
  check(fresh.length > 0 && fresh.every((t) => !t.reverted), `the import's LEZ transactions applied, none reverted (${fresh.length})`);
});

step("the private claim, once its random delay has passed (proven and sent by lez_core)", async (app) => {
  const leaf = st.depPriv.leaf;
  await claimOf(app, leaf, (s) => s === '["claimable"]', "the private deposit claimable (its root imported)");
  await tab(app, "claim");
  await click(app, `claim.pick.${leaf}`);
  await click(app, "claim.mode.private");
  check((await get(app, "claimMode")) === "private" && (await get(app, "claimLeaf")) === leaf, `the private claim of deposit #${leaf}`);
  if ((await get(app, `heldUntil[${leaf}] !== undefined`)) === true) {
    check((await evalIn(app, "claim.submit", "enabled")) === false, "held by the deposit's random delay");
    await picture(app, "n08-claim-held-by-its-delay");
    await userWaits(app, `heldUntil[${leaf}]`);
    await waitFor(app, async () => { if ((await get(app, `held(${leaf})`)) !== false) throw new Error("held"); }, 10000, "the delay passed");
  }
  const before = chain("before the private claim");
  await click(app, "claim.submit");
  await approve(app, "Private claim on LEZ", "n09-private-claim-review");
  const started = await jobOf(app, "claim");
  log({ job_started: "claim", id: started.id, state: started.state });
  await whileProving(app, "claim", "n10-private-claim-proving");
  st.claimJob = await jobDone(app, "claim");
  await waitFor(app, async () => { if (!has(await get(app, "claimText"), "Claimed privately")) throw new Error(await get(app, "claimText + ' ' + lastError")); }, 60000, "the claim's reply applied");
  st.claim = await getJson(app, "claimReply");
  check(st.claim.settled && st.claim.private, "settled as a private transaction on the sequencer");
  const j = chain("after the private claim");
  const t = txOf(j, st.claim.tx_hash || st.claimJob.tx_hash, before);
  check(t && t.kind === "private" && !t.reverted, `the claim's transaction is in LEZ block ${t && t.block}, private, not reverted`);
  check(j.lez.txs.length > before.lez.txs.length, "the zone has the claim's transaction more");
  await picture(app, "n11-private-claim-settled");
});

step("the plaintext claim of the public deposit to the user's public account /0", async (app) => {
  const leaf = st.depPub.leaf;
  await claimOf(app, leaf, (s) => s === '["claimable"]', "the public deposit claimable");
  await tab(app, "claim");
  await click(app, `claim.pick.${leaf}`);
  await click(app, "claim.mode.plain");
  if ((await evalIn(app, "claim.plain.ack", "checked")) !== true) await click(app, "claim.plain.ack");
  check((await get(app, "claimMode")) === "plain" && (await get(app, "claimLeaf")) === leaf, `the plaintext claim of deposit #${leaf}, acknowledged`);
  if ((await get(app, `heldUntil[${leaf}] !== undefined`)) === true) {
    await userWaits(app, `heldUntil[${leaf}]`);
    await waitFor(app, async () => { if ((await get(app, `held(${leaf})`)) !== false) throw new Error("held"); }, 10000, "the delay passed");
  }
  const before = chain("before the plaintext claim");
  await picture(app, "n12-plaintext-claim");
  const oldClaim = await get(app, "claimJob ? claimJob.id : ''");
  await click(app, "claim.submit");
  await approve(app, "Plaintext claim on LEZ", "n13-plaintext-claim-review");
  st.plainJob = await newJobDone(app, "claim", oldClaim, 900000);
  check(st.plainJob.state === "settled", `the plaintext claim's job settled (${st.plainJob.state}${st.plainJob.error ? ": " + st.plainJob.error : ""})`);
  await waitFor(app, async () => { if (!has(await get(app, "claimText"), "Claimed:")) throw new Error(await get(app, "claimText + ' ' + lastError")); }, 60000, "the claim's reply applied");
  st.plainClaim = await getJson(app, "claimReply");
  const j = chain("after the plaintext claim");
  const t = txOf(j, st.plainClaim.tx_hash || st.plainJob.tx_hash, before);
  check(t && t.kind !== "private" && !t.reverted, `the plaintext claim is in LEZ block ${t && t.block}, public, not reverted`);
  await picture(app, "n14-plaintext-claim-settled");
});

step("the private burn to a fresh Sepolia address (proven and sent by lez_core)", async (app) => {
  await tab(app, "redeem");
  await click(app, "burn.kind.private");
  await click(app, "burn.denom.0");
  st.fresh = ops("fresh");
  await get(app, `(function () { recipient = ${JSON.stringify(st.fresh)}; return true; })()`);
  log({ typed: "burn.recipient", value: st.fresh });
  check((await get(app, "burnKind")) === "private" && (await get(app, "recipient")) === st.fresh, `the private holder; the recipient ${st.fresh}`);
  await picture(app, "n15-private-burn");
  const delayMs = (await get(app, "releaseDelayHours")) * 3600 * 1000;
  const before = chain("before the private burn");
  await click(app, "burn.submit");
  await approve(app, "Private burn on LEZ", "n16-private-burn-review");
  const started = await jobOf(app, "burn");
  log({ burn_job_params: started.params, view_release_delay_ms: delayMs });
  await whileProving(app, "burn", "n17-private-burn-proving");
  st.burnJob = await jobDone(app, "burn");
  await waitFor(app, async () => { if (!has(await get(app, "burnText"), "Burned privately")) throw new Error(await get(app, "burnText + ' ' + lastError")); }, 60000, "the burn's reply applied");
  st.burn = await getJson(app, "burnReply");
  check(st.burn.settled && st.burn.private && hex(st.burn.recipient) === hex(st.fresh), "settled privately, the note for the fresh recipient");
  const j = chain("after the private burn");
  const t = txOf(j, st.burn.tx_hash || st.burnJob.tx_hash, before);
  check(t && t.kind === "private" && !t.reverted && has(t.visible, "Burn"), `the burn's transaction is in LEZ block ${t && t.block}, private, its Burn call visible to the checkpoint`);
  await picture(app, "n18-private-burn-settled");
});

step("the public burn from public /0 to another fresh address", async (app) => {
  await tab(app, "redeem");
  await click(app, "burn.kind.public");
  if ((await evalIn(app, "burn.public.ack", "checked")) !== true) await click(app, "burn.public.ack");
  await click(app, "burn.denom.0");
  st.fresh2 = ops("fresh");
  await get(app, `(function () { recipient = ${JSON.stringify(st.fresh2)}; return true; })()`);
  log({ typed: "burn.recipient", value: st.fresh2 });
  check((await get(app, "burnKind")) === "public", "the public holder, acknowledged");
  const before = chain("before the public burn");
  const oldBurn = await get(app, "burnJob ? burnJob.id : ''");
  await click(app, "burn.submit");
  await approve(app, "Burn on LEZ (public)", "n19-public-burn-review");
  st.pubBurnJob = await newJobDone(app, "burn", oldBurn, 900000);
  check(st.pubBurnJob.state === "settled", `the public burn's job settled (${st.pubBurnJob.state}${st.pubBurnJob.error ? ": " + st.pubBurnJob.error : ""})`);
  st.pubBurn = await getJson(app, "burnReply");
  const j = chain("after the public burn");
  const t = txOf(j, st.pubBurn.tx_hash || st.pubBurnJob.tx_hash, before);
  check(t && t.kind !== "private" && !t.reverted && t.variant === "Burn", `the public burn is in LEZ block ${t && t.block}, public, not reverted`);
  await picture(app, "n20-public-burn-settled");
});

step("the checkpoint's input (the operator's burn, then both of the user's) and its real proof started (the operator's prover)", async (app) => {
  st.checkpoint = ops("checkpoint-prove");
  check(st.checkpoint.burnCount === 3, `the checkpoint covers the zone's ${st.checkpoint.zone_txs} transactions, three burns, root ${st.checkpoint.burnRoot}`);
});

step("refused before anything is signed: a LEZ admin call from the user's phrase, which holds no role's account", async (app) => {
  await tab(app, "admin");
  await setField(app, "admin.cap.capacity", "12000000000");
  st.userAdminRefusal = await refusedInView(app, "admin.setcap", "SetCap from a phrase without the admin's account");
  await picture(app, "n21-admin-call-refused-for-the-users-phrase");
});

step("the checkpoint: its real proof, then the relayer's submitCandidate and finalizeAttested, each approved in evm_signer_ui", async (app) => {
  let last = 0;
  await waitFor(app, async () => {
    const s = ops("checkpoint-status");
    if (Date.now() - last > 600000) { last = Date.now(); log({ checkpoint_proof: s.steps.slice(-2) }); await relayerLines(app); }
    if (!s.done) throw new Error(`proving: ${s.steps.slice(-1)[0] || "started"}`);
    if (s.rc !== 0) throw new Error(`the checkpoint's proof failed (rc ${s.rc})`);
  }, CP_WAIT, "the checkpoint's proof");
  st.checkpointProof = ops("checkpoint-status");
  check(st.checkpointProof.rc === 0, "the checkpoint proven for real");
  const before = chain("before checkpoint");
  st.checkpointJob = ops("checkpoint-job");
  st.submitApproval = await relayerSend(app, "relayer-submitCandidate", 1800000);
  await waitFor(app, async () => { await relayerLines(app); const j = ops(`chain ${st.fresh}`); if (j.eth.logs.CandidateSubmitted.length <= before.eth.logs.CandidateSubmitted.length) throw new Error("no CandidateSubmitted yet"); }, 600000, "the candidate on the vault");
  ops("pass-time 3601 the candidate's wait (Delta 3600 s)");
  st.finalizeApproval = await relayerSend(app, "relayer-finalizeAttested", 1800000);
  await waitFor(app, async () => { await relayerLines(app); const k = ops(`chain ${st.fresh}`); if (k.eth.logs.CheckpointFinalized.length <= before.eth.logs.CheckpointFinalized.length) throw new Error("no CheckpointFinalized yet"); }, 600000, "the checkpoint finalized on the vault");
  const j = chain("after finalizeAttested");
  check(j.eth.final_state.toLowerCase() === String(st.checkpoint.newState).toLowerCase(), `the vault's final state is the checkpoint's (${j.eth.final_state})`);
});

step("the release of the private burn: proven here, handed to ferrata_relayer_module, its send approved in evm_signer_ui", async (app) => {
  await tab(app, "redeem");
  await readPositions(app, async () => (await get(app, "positions && positions.burns ? positions.burns.length : -1")) === 2 || `burns: ${await get(app, "positions && positions.burns ? positions.burns.length : 'none'")}`,
    "both burns found from the phrase", 900000, "redeem.refresh");
  const burns = await getJson(app, "positions.burns");
  const mine = burns.find((b) => hex(b.recipient) === hex(st.fresh));
  // Its counter names it in the view; its place among the zone's burns is the one the release proves (the operator's
  // burn came first).
  check(!!mine && mine.i === 0 && mine.burn_index === 1, `the private burn found from the phrase: its counter ${mine && mine.i}, the zone's burn ${mine && mine.burn_index}`);
  zoneAgrees(await getJson(app, "positions"), st.checkpoint);
  const bi = mine.i;
  st.releaseBurnIndex = mine.burn_index;
  await click(app, `release.pick.${bi}`);
  if ((await get(app, `releaseHeldUntil[${bi}] !== undefined`)) === true) {
    check((await evalIn(app, "release.submit", "enabled")) === false, "the release is held by its random delay");
    await picture(app, "n22-release-held-by-its-delay");
    await userWaits(app, `releaseHeldUntil[${bi}]`);
  }
  ops("pass-time 121 the vault release delay after finalizeAttested");
  await waitFor(app, async () => { if ((await get(app, `releaseHeld(${bi})`)) !== false) throw new Error("held"); }, 10000, "the delay passed");
  check(has(await evalIn(app, "release.submit", "text"), "relayer"), `the button names the relayer: ${await evalIn(app, "release.submit", "text")}`);
  await click(app, "release.submit");
  await approve(app, "Release", "n23-release-review");
  await waitFor(app, async () => {
    await relayerFees(app);
    if (has(await get(app, "releaseText"), "Not released")) return;
    if (!(await signerHas(app, "release"))) throw new Error(`waiting: ${(await get(app, "approvalText")).slice(0, 120)}`);
  }, WAIT, "the relayer's release send in the Signer app");
  if (has(await get(app, "releaseText"), "Not released")) throw new Error(await get(app, "releaseText"));
  await shot(app, "n24-release-handed-to-the-relayer");
  st.releaseApproval = await signerApprove(app, "relayer-release", { timeout: 60000 });
  await waitFor(app, async () => { await relayerLines(app); if (!has(await get(app, "releaseText"), "Released:")) throw new Error(await get(app, "releaseText + ' ' + lastError")); }, 1800000, "the release");
  st.releaseJob = await getJson(app, "ethJob");
  const res = st.releaseJob.result;
  check(res.relayer && res.relayer.job && res.proof && res.proof.dev_mode !== true, `handed to ${res.relayer && res.relayer.module}; proven by ${res.proof && res.proof.by} in ${res.proof && res.proof.prove_ms} ms`);
  const j = chain("after release");
  check(BigInt(j.eth.fresh.balance_wei) > 0n, `the fresh address holds ${j.eth.fresh.balance_wei} wei on anvil`);
  const rel = j.eth.logs.Release;
  check(rel.length === 1 && hex(rel[0].topics[2]).endsWith(hex(st.fresh)) && hex(rel[0].tx) === hex(res.tx_hash), "one Release log on the vault, to the fresh address, in the job's transaction");
  st.replay = ops(`replay ${res.tx_hash}`);
  check(st.replay.reverted && st.replay.nullifier_already_used, `the same release again reverts with NullifierAlreadyUsed() (${st.replay.selector})`);
  await relayerFees(app, 180000);
  await openApp(app, "ferrata_bridge_ui");
  await toTop(app);
  await picture(app, "n25-released-to-the-fresh-address");
});

step("positions and registry after the user's round trip", async (app) => {
  await tab(app, "positions");
  await readPositions(app, async () => { const t = await evalIn(app, "positions.summary", "text"); return has(t, "0 not claimed") || t; }, "the positions after the round trip");
  st.positionsAfter = await getJson(app, "positions");
  writeJson("positions-after-the-round-trip.json", st.positionsAfter);
  zoneAgrees(st.positionsAfter, st.checkpoint);
  await picture(app, "n26-positions-after-the-round-trip");
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry after the round trip");
  writeJson("registry-after-the-round-trip.json", await getJson(app, "registry"));
  await picture(app, "n27-registry-after-the-round-trip");
  st.userCalls = await calls(app);
  writeJson("calls-user-session.json", st.userCalls);
});

step("the admin opens a session with the admin phrase (it holds the LEZ roles' accounts)", async (app) => {
  await closeInView(app);
  const o = await openNet(app, ADMIN_PHRASE, "n28-admin");
  st.adminSession = o.session;
  writeJson("admin-session.json", o);
});

step("admin: LEZ SetCap, prepared, shown, approved in the view, signed by the module as the admin's account", async (app) => {
  await tab(app, "admin");
  await click(app, "admin.refresh");
  await idle(app);
  await setField(app, "admin.cap.capacity", "12000000000");
  const before = chain("before LEZ SetCap");
  const job = await lezAdminCall(app, "admin.setcap", "LEZ admin call", "n29-admin-lez-setcap-review");
  check(job.state === "settled", `SetCap settled: ${await get(app, "adminText")}`);
  st.setcap = job.result;
  const j = chain("after LEZ SetCap");
  const t = txOf(j, job.result && job.result.tx_hash, before);
  check(t && !t.reverted && j.lez.txs.length > before.lez.txs.length, `SetCap is in LEZ block ${t && t.block}, not reverted`);
  const lez = await lezGate(app);
  log({ lez_gate_after_setcap: lez });
  check(lez && lez.mint_cap && String(lez.mint_cap.capacity) === "12000000000", `the mint cap read back from token(cid, ETH): ${JSON.stringify(lez && lez.mint_cap)}`);
  await picture(app, "n30-registry-lez-cap-set");
});

step("admin: LEZ Freeze, its lift and Tick (each approved in the view, timed by the newest attested record); Pause refused", async (app) => {
  await tab(app, "admin");
  const out = {};
  for (const [name, button] of [["freeze", "admin.lez.freeze"], ["lift", "admin.lez.lift"], ["tick", "admin.lez.tick"]]) {
    await tab(app, "admin");
    const before = chain(`before LEZ ${name}`);
    const job = await lezAdminCall(app, button, "LEZ admin call", `n31-admin-lez-${name}-review`);
    const j = chain(`after LEZ ${name}`);
    const t = txOf(j, job.result && job.result.tx_hash, before);
    out[name] = { state: job.state, error: job.error ?? null, tx: t, result: job.result ?? null, gate_after: await lezGate(app) };
    log({ lez_admin_outcome: { name, state: job.state, block: t && t.block, gate: out[name].gate_after } });
    check(job.state === "settled" && t && !t.reverted, `LEZ ${name} settled in block ${t && t.block} (${job.error ?? ""})`);
    await picture(app, `n32-registry-after-lez-${name}`);
  }
  const fz = out.freeze.gate_after || {}, lf = out.lift.gate_after || {};
  check(Number(fz.mints_frozen_until_ms) > 0, `after the Freeze the token's mints are frozen until ${fz.mints_frozen_until_ms} ms`);
  check(Number(lf.mints_frozen_until_ms || 0) < Number(fz.mints_frozen_until_ms), `after the lift: mints frozen until ${lf.mints_frozen_until_ms} ms`);
  await tab(app, "admin");
  out.pause = { refused: await refusedInView(app, "admin.lez.pause", "Pause needs a watcher this configuration does not name") };
  st.lezAdmin = out;
  writeJson("lez-admin.json", out);
});

step("admin: the vault's freeze authority freezes ETH deposits and lifts it, sent by tx_sender_module, approved in evm_signer_ui", async (app) => {
  await tab(app, "admin");
  await click(app, "admin.refresh");
  await idle(app);
  await waitFor(app, async () => { if ((await get(app, "admin !== null && !!admin.vault_roles")) !== true) throw new Error("no roles"); }, 60000, "the vault's roles read through eth_rpc_module");
  const roles = await getJson(app, "admin.vault_roles");
  check(hex(roles.freeze_authority) === hex(ENV.freeze_authority), `the vault's freeze authority is the keystore's account ${ENV.freeze_authority}`);
  await click(app, "admin.vault.freeze");
  await approve(app, "setTokenDepositsFrozen", "n33-admin-vault-freeze-review");
  st.freezeApproval = await viewSend(app, "vault-freeze", "n34-admin-vault-freeze-waits-for-the-signer");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 300000, "the freeze's job ended");
  check((await get(app, "ethJob.state")) === "settled", `the freeze settled: ${await get(app, "adminText")}`);
  let j = chain("after vault freeze");
  check(j.eth.eth_deposits_frozen_until !== "0" && j.eth.logs.TokenDepositsFrozenSet.length === 1, `anvil: ETH deposits frozen until ${j.eth.eth_deposits_frozen_until}`);
  await click(app, "admin.vault.unfreeze");
  await approve(app, "setTokenDepositsFrozen(false)", "n35-admin-vault-lift-review");
  st.liftApproval = await viewSend(app, "vault-lift", "");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 300000, "the lift's job ended");
  check((await get(app, "ethJob.state")) === "settled", `the lift settled: ${await get(app, "adminText")}`);
  j = chain("after vault lift");
  check(j.eth.eth_deposits_frozen_until === "0" && j.eth.logs.TokenDepositsFrozenSet.length === 2, "anvil: ETH deposits no longer frozen");
  await picture(app, "n36-admin-vault-freeze-lifted");
});

step("records: the module's calls by target and method (Logos modules and LEZ JSON-RPC only), the view's calls, the relayer's lines", async (app) => {
  writeJson("view-calls.json", await getJson(app, "callLog"));
  writeJson("jobs.json", { claim: await getJson(app, "claimJob"), burn: await getJson(app, "burnJob"), eth: await getJson(app, "ethJob") });
  await closeInView(app);
  const c = await calls(app);
  writeJson("calls-admin-session.json", c);
  const targets = [...new Set([...targetsOf(st.userCalls), ...targetsOf(c)])];
  st.targets = targets;
  log({ call_targets: targets });
  const other = targets.filter((t) => !ALLOWED_TARGETS.includes(t));
  check(targets.length > 0 && other.length === 0, `every call the module made went to ${targets.join(", ")} (nothing else: ${other.join(", ") || "none"})`);
  await relayerLines(app);
  writeJson("relayer-status.json", await callModule(app, "ferrata_relayer_module", "status", [JSON.stringify({ since: 0 })], { quiet: true }));
  writeJson("tx-sender-live-sends.json", await callModule(app, "tx_sender_module", "live_sends", [], { quiet: true }));
  writeJson("approvals.json", st.approvals);
  ops("records");
  writeJson("summary.json", { deposits: { private: st.depPriv, public: st.depPub }, claim: st.claim, plain_claim: st.plainClaim, burn: st.burn,
    public_burn: st.pubBurn, fresh: st.fresh, fresh2: st.fresh2, checkpoint: st.checkpoint, release_job: st.releaseJob, replay: st.replay,
    setcap: st.setcap, lez_admin: st.lezAdmin, user_admin_refusal: st.userAdminRefusal, targets: st.targets, approvals: st.approvals });
  await callModule(app, "ferrata_relayer_module", "stop", [JSON.stringify({ reason: "the run's end" })]);
}, { last: true });

run();
