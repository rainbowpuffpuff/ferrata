// RFP-022 Usability #1 and #2 (ADR 0079), the recovery: a SECOND Logos Basecamp whose user directory and HOME are new
// and empty (own/hook.sh starts it after the round trip's Basecamp has exited). The host's set-up: eth_rpc_module at the
// run's anvil, lez_core's wallet made from the user's phrase (create_new, restore_storage), the module's host settings.
// The person opens the network session with the phrase, connects and recovers: both deposits claimed, both burns found,
// the private one released to its fresh address; the registry as the admin left it. Nothing is sent. Records in
// $BASECAMP_OUT. Helpers: own/run.mjs's (copied from e2e/basecamp041/roundtrip.mjs).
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
  await waitFor(app, async () => { if ((await get(app, "approval !== null")) !== true) throw new Error("no prompt"); }, 60000, "the view's review prompt");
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
async function signerHasRequest(app) {
  try { const s = await signerState(app); return s.ready && (s.showing || s.queue.length > 0); } catch (e) { return false; }
}
// Opens the Signer app, takes the request (shown already by the intent the view raised, or clicked in the queue), records
// its three sections, sets the keystore password into its field, clicks Approve once armed, and records the outcome.
async function signerApprove(app, name, { timeout = 600000, wantHandle = "" } = {}) {
  const n = st.approvals.length + 1, tag = `s${String(n).padStart(2, "0")}-${name}`;
  await openApp(app, "evm_signer_ui");
  await waitFor(app, async () => {
    const s = await signerState(app);
    if (!s.ready) throw new Error("the Signer app is not ready");
    if (!s.showing && s.queue.length === 0) throw new Error(`no request (${s.status})`);
  }, timeout, `a signing request in the Signer app (${name})`);
  let s = await signerState(app);
  let how = "shown by the intent evm.signing.approve";
  if (!s.showing) {
    await shot(app, `${tag}-a-queue`);
    const q = s.queue.find((e) => wantHandle && e.handle === wantHandle) || s.queue[0];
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
  check(has(after.status, "Approved"), `approved in evm_signer_ui (${name}): ${after.status}`);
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
  await waitFor(app, async () => { await relayerLines(app); if (!(await signerHasRequest(app))) throw new Error("no request yet"); }, timeout, `the relayer's ${name} in the Signer app`);
  return signerApprove(app, name, { timeout: 60000 });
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
const txOf = (j, h) => (h ? lezTx(j, h) : null);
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

const B1 = JSON.parse(readFileSync(process.env.BC041_STATE, "utf8"));   // what Basecamp 1 did (no secret in it)

step("a second, empty Basecamp opens the mini-app", async (app) => {
  await waitFor(app, async () => { if ((await get(app, "inLogos")) !== true) throw new Error("the page is not loaded"); }, 120000, "the view");
  await sleep(1000);
  check((await get(app, "inLogos")) === true && (await get(app, "transport")) === "module", "inside Logos: the view's transport is the core module");
  await shot(app, "r01-empty-basecamp-opens-the-mini-app");
});

step("the modules of the recovery loaded (Module Inspector); no chain service", async (app) => {
  const loaded = {};
  for (const m of CORE) { loaded[m] = await load(app, "Module Inspector", m, 180000); log({ loaded: m, ...loaded[m] }); }
  await sleep(1500);
  await shot(app, "r02-module-inspector");
  await openApp(app, "ferrata_bridge_ui");
  writeJson("loaded.json", { loaded });
  await calls(app, true);
});

step("the host's setup: the Ethereum endpoint, lez_core's wallet from the phrase, the module's host settings", async (app) => {
  const setup = {};
  setup.init_defaults = await callModule(app, "eth_rpc_module", "init_defaults", []);
  setup.chain_config = await callModule(app, "eth_rpc_module", "set_chain_config", [ENV.chain_id, JSON.stringify({ endpoint: ENV.rpc })]);
  setup.chain_enabled = await callModule(app, "eth_rpc_module", "set_chain_enabled", [ENV.chain_id, true]);
  setup.verify_chain_id = await callModule(app, "eth_rpc_module", "verify_chain_id", [ENV.chain_id]);
  check(has(JSON.stringify(setup.verify_chain_id), String(ENV.chain_id)), `eth_rpc_module reaches chain ${ENV.chain_id}`);
  await lezCoreFromPhrase(app, USER_PHRASE, setup);
  setup.host = await wallet(app, "host", { program_bin: `${ENV.tools}/ferrata_bridge.bin`, relayer: JSON.parse(process.env.BC041_RELAYER_CFG) });
  check(setup.host.ok === true, `wallet host: ${setup.host.error ?? ""}`);
  writeFileSync(`${OUT}/host-setup.json`, scrub(JSON.stringify(setup, null, 2)) + "\n");
});

step("the user opens the network session with the phrase", async (app) => {
  const o = await openNet(app, USER_PHRASE, "r03-user");
  writeJson("user-session.json", o);
  check(o.session.network_kind === "lez_rpc" && has(String(o.session.deployment_source), "FERRATA_DEPLOYMENT"), `the zone's deployment found by its zone id (${o.session.deployment_source})`);
  await click(app, "wallet.connect");
  await waitFor(app, async () => { if ((await get(app, "selecting")) !== true) throw new Error("not selecting"); }, 10000, "account selection");
  await idle(app);
  await click(app, "wallet.account.0");
  await waitFor(app, async () => { if (!(await get(app, "connectedAccount"))) throw new Error("not connected"); }, 10000, "connected");
});

step("everything found again from the phrase: both deposits claimed, both burns, the private one released", async (app) => {
  await tab(app, "positions");
  const want = (p) => {
    if (!p || !p.deposits || !p.burns) return "no positions yet";
    const d1 = p.deposits.find((d) => d.leaf_index === B1.depPriv.leaf), d2 = p.deposits.find((d) => d.leaf_index === B1.depPub.leaf);
    const b1 = p.burns.find((b) => hex(b.recipient) === hex(B1.fresh)), b2 = p.burns.find((b) => hex(b.recipient) === hex(B1.fresh2));
    const ok = d1 && d1.state === "claimed" && d2 && d2.state === "claimed" && b1 && b1.released === true && b2;
    return ok ? true : JSON.stringify({ d1: d1 && d1.state, d2: d2 && d2.state, b1: b1 && b1.released, b2: !!b2 });
  };
  await readPositions(app, async () => want(await getJson(app, "positions")), "the positions recovered");
  const p = await getJson(app, "positions");
  writeJson("positions-recovered.json", p);
  check(want(p) === true, `the private deposit #${B1.depPriv.leaf} and the public deposit #${B1.depPub.leaf} claimed; the private burn released to ${B1.fresh}; the public burn to ${B1.fresh2} found`);
  const b1 = p.burns.find((b) => hex(b.recipient) === hex(B1.fresh)), b2 = p.burns.find((b) => hex(b.recipient) === hex(B1.fresh2));
  check(b1.i === 0 && b1.burn_index === 1 && b2.i === 1 && b2.burn_index === 2, `the burns' places in the zone's burn tree (the operator's burn is 0): ${b1.burn_index} and ${b2.burn_index}, their counters ${b1.i} and ${b2.i}`);
  zoneAgrees(p, B1.checkpoint);
  log({ positions_summary: await evalIn(app, "positions.summary", "text") });
  await picture(app, "r04-positions-recovered");
});

step("the registry as the admin left it; the module's calls (Logos modules and LEZ JSON-RPC only)", async (app) => {
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry");
  const g = await getJson(app, "registry");
  writeJson("registry.json", g);
  const lez = g.tokens[0].lez || {};
  check(String(lez.mint_cap && lez.mint_cap.capacity) === "12000000000", `the admin's mint cap read back (${JSON.stringify(lez.mint_cap)})`);
  await picture(app, "r05-registry");
  const c = await calls(app);
  writeJson("calls.json", c);
  const targets = targetsOf(c), other = targets.filter((t) => !ALLOWED_TARGETS.includes(t));
  check(targets.length > 0 && other.length === 0 && !targets.includes("tx_sender_module"), `the recovery called only ${targets.join(", ")}; nothing sent`);
  writeJson("view-calls.json", await getJson(app, "callLog"));
  await closeInView(app);
  writeJson("calls-after-close.json", await calls(app));
}, { last: true });

run();
