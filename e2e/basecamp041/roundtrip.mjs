// RFP-022 U.1/U.2 on LEZ v0.4.1 (e2e/basecamp041/README.md): the user's private round trip in the mini-app INSIDE one
// headless Logos Basecamp, its Ethereum side through Logos's own modules and approval app, the release through
// ferrata_relayer_module. Run by e2e/basecamp041/hook.sh (records in $BASECAMP_OUT: events.jsonl, shots/, signer/,
// chain-checks.jsonl, relayer-events.jsonl).
//   - Every module is loaded by a click on its Load button in Basecamp's Module Inspector (the core modules) or Apps
//     Inspector (evm_signer_ui); the mini-app is the Basecamp app under test.
//   - The host's setup (what a person does once in Basecamp before using the mini-app) goes through the `logos` object
//     Basecamp gives the view: the signing roles (evm_signer_ui the only approver), eth_rpc_module pointed at the run's
//     anvil, the run's three Ethereum keys imported into keystore_module by evm_keystore_cli (read from files; never
//     logged), the module's session (`wallet open`, `lez`, `eth` with the relayer), ferrata_relayer_module started.
//   - Every user step is a click in the mini-app (deposit, claim, burn, release; the admin's vault freeze and lift and the
//     LEZ SetCap); every Ethereum send waits in evm_signer_ui and is approved there by clicks: the request opened from the
//     queue, its three sections read and recorded, the keystore password set into its field, Approve clicked after the
//     dwell. The relayer's own sends (the checkpoint's submitCandidate and finalizeAttested, the release) are approved the
//     same way. The LEZ role's message is approved at the role's wallet (its stand-in: ops.sh approve-lez).
//   - After every step both chains are read directly (ops.sh chain: cast on anvil, seqnet-txs and the sequencer's RPC) and
//     checked against what the view shows; a picture of Basecamp's window is taken at every state.
// Environment: BC041_OPS, BC041_LEZ_PARAMS, BC041_RELAYER_ARGS, BC041_RELAYER_CFG, BC041_KEYFILES, BC041_PASSWORD_FILE,
// BASECAMP_CORE, BASECAMP_APPS, BC041_WAIT_MS (a job's longest wait), BC041_CHECKPOINT_WAIT_MS.
import { execFileSync } from "node:child_process";
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fw, OUT, log, idOf, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep } from "../../modules/ferrata_bridge_ui/basecamp/lib.mjs";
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
const PASSWORD = readFileSync(process.env.BC041_PASSWORD_FILE, "utf8").replace(/\n$/, "");
const SECRETS = [PASSWORD, ...KEYFILES.map((f) => readFileSync(f, "utf8").trim())].filter((s) => s.length >= 8);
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
// The relayer's own send after a release: it withdraws what the vault credited it (relayerd.rs, a round's part 3,
// `claimOwed`). It waits in the Signer app like any send and stands in front of the next request, so it is approved here
// as the relayer's (bc041-11, resume 2: left unapproved, it held the relayer's inbox and was the request the Signer
// app showed when the revocation's would come).
async function approveRelayerFees(app, timeout) {
  const t0 = Date.now();
  for (;;) {
    await relayerLines(app);
    let s = null;
    try { s = await signerState(app); } catch (e) { s = null; }
    const q = s && s.ready ? (s.queue || []).find((e) => has(String(e.purpose || ""), "claimOwed")) : null;
    if (q) {
      check(has(String(q.purpose), "Ferrata relayer: claimOwed") && q.requester === "tx_sender_module", `the relayer's fee withdrawal in the Signer app: ${q.purpose}`);
      const a = await signerApprove(app, "relayer-claimOwed", { timeout: 60000, wantHandle: q.handle });
      st.feeApprovals = (st.feeApprovals || []).concat([a]);
      return a;
    }
    if (Date.now() - t0 > timeout) { log({ relayer_fees: `no claimOwed request in the Signer app within ${timeout} ms` }); return null; }
    await sleep(3000);
  }
}
async function relayerSend(app, name, timeout) {
  await waitFor(app, async () => { await relayerLines(app); if (!(await signerHasRequest(app))) throw new Error("no request yet"); }, timeout, `the relayer's ${name} in the Signer app`);
  return signerApprove(app, name, { timeout: 60000 });
}

// ---- the run ----------------------------------------------------------------------------------------------------------
step("Basecamp opens the mini-app", async (app) => {
  await waitFor(app, async () => { await app.expectTexts(["Ferrata Bridge"]); }, 120000, "the view");
  await sleep(1000);
  check((await get(app, "inLogos")) === true && (await get(app, "transport")) === "module", "inside Logos: the view's transport is the core module");
  await shot(app, "b01-basecamp-opens-the-mini-app");
});

step("every module of the run loaded in this Basecamp (Module Inspector, Apps Inspector)", async (app) => {
  const loaded = {};
  for (const m of CORE) { loaded[m] = await load(app, "Module Inspector", m, 180000); log({ loaded: m, ...loaded[m] }); }
  await sleep(1500);
  await shot(app, "b02-module-inspector-every-core-module-loaded");
  for (const a of APPS) { loaded[a] = await load(app, "Apps Inspector", a, 120000); log({ loaded_app: a, ...loaded[a] }); }
  await sleep(1500);
  await shot(app, "b03-apps-inspector-signer-loaded");
  // The Signer app's own state, read as the approvals will read it (its queue empty before the first send).
  await openApp(app, "evm_signer_ui");
  await waitFor(app, async () => { const s = await signerState(app); if (!s.ready) throw new Error(`not ready: ${s.status}`); }, 60000, "the Signer app ready");
  const s0 = await signerState(app);
  log({ signer_state: s0 });
  check(s0.ready && !s0.showing && s0.queue.length === 0, `the Signer app is ready, nothing waiting (${s0.status})`);
  await openApp(app, "ferrata_bridge_ui");
  const versions = {};
  for (const m of CORE.filter((x) => !["lez_core", "ferrata_bridge_module"].includes(x))) versions[m] = await callModule(app, m, "version", []);
  writeJson("loaded.json", { loaded, versions });
});

step("the host's setup: signing roles, the Ethereum endpoint, the keys in keystore_module", async (app) => {
  const setup = {};
  // evm_signer_ui is the only approver: signer_manager_module refuses an approval from any other module.
  setup.keystore = await callModule(app, "keystore_module", "configure", [JSON.stringify({ approvers: ["evm_signer_ui"], custodians: ["evm_keystore_ui", "evm_keystore_cli"], managers: ["signer_manager_module"] })]);
  setup.signer_manager = await callModule(app, "signer_manager_module", "configure", [JSON.stringify({ approvers: ["evm_signer_ui"], custodians: ["evm_keystore_ui"], signers: ["keystore_module"] })]);
  setup.init_defaults = await callModule(app, "eth_rpc_module", "init_defaults", []);
  setup.chain_config = await callModule(app, "eth_rpc_module", "set_chain_config", [ENV.chain_id, JSON.stringify({ endpoint: ENV.rpc })]);
  setup.chain_enabled = await callModule(app, "eth_rpc_module", "set_chain_enabled", [ENV.chain_id, true]);
  setup.verify_chain_id = await callModule(app, "eth_rpc_module", "verify_chain_id", [ENV.chain_id]);
  check(has(JSON.stringify(setup.verify_chain_id), String(ENV.chain_id)), `eth_rpc_module reaches chain ${ENV.chain_id} (the run's anvil): ${JSON.stringify(setup.verify_chain_id).slice(0, 200)}`);
  // The keys: anvil's published dev accounts 1 (the relayer), 2 (the depositor), 4 (the vault's freeze authority), from
  // files of mode 600; imported by Logos's custodian CLI module, with the run's random keystore password.
  setup.imports = [];
  for (const f of KEYFILES) {
    const key = readFileSync(f, "utf8").trim();
    let reply;
    try { reply = await callModule(app, "evm_keystore_cli", "import_private_key", [key, PASSWORD], { secret: true, quiet: true }); }
    catch (e) { reply = { error: scrub(e.message) }; }
    const text = scrub(JSON.stringify(reply));
    const addrs = [...new Set((text.match(/0x[0-9a-fA-F]{40}(?![0-9a-fA-F])/g) || []).map((a) => a.toLowerCase()))];
    setup.imports.push({ file: f.split("/").pop(), addresses: addrs, ok: !/error|fail/i.test(text) || addrs.length > 0 });
    log({ imported: f.split("/").pop(), addresses: addrs });
  }
  const want = [ENV.relayer, ENV.depositor, ENV.freeze_authority].map((a) => a.toLowerCase());
  await waitFor(app, async () => {
    setup.accounts = await callModule(app, "signer_manager_module", "accounts", [], { quiet: true });
    const have = JSON.stringify(setup.accounts).toLowerCase();
    const missing = want.filter((a) => !has(have, a));
    if (missing.length) throw new Error(`missing ${missing.join(", ")}`);
  }, 120000, "the three accounts in signer_manager_module");
  log({ accounts: JSON.stringify(setup.accounts).slice(0, 1500) });
  check(true, `signer_manager_module lists the relayer ${ENV.relayer}, the depositor ${ENV.depositor} and the freeze authority ${ENV.freeze_authority}`);
  writeFileSync(`${OUT}/host-setup.json`, scrub(JSON.stringify(setup, null, 2)) + "\n");
});

step("the session: the module at the chains, the relayer module started", async (app) => {
  const s = {};
  s.open = await wallet(app, "open", { chain: ENV.chain_url });
  check(s.open.ok === true, `wallet open: ${s.open.error ?? ""}`);
  s.lez = await wallet(app, "lez", JSON.parse(process.env.BC041_LEZ_PARAMS));
  check(s.lez.ok === true, `wallet lez (the user's LEZ wallet in lez_core): ${s.lez.error ?? ""}`);
  s.relayer_start = await callModule(app, "ferrata_relayer_module", "start", [process.env.BC041_RELAYER_ARGS]);
  await waitFor(app, async () => { const r = await relayerLines(app); if (r.running !== true) throw new Error(JSON.stringify(r).slice(0, 300)); }, 60000, "the relayer daemon running");
  s.relayer_status = await relayerLines(app);
  const relayer = JSON.parse(process.env.BC041_RELAYER_CFG);
  s.eth = await wallet(app, "eth", { via: "eth_rpc_module", chain_id: ENV.chain_id, from_block: ENV.from_block, user: ENV.depositor,
    relayer, admin: ENV.admin, freeze_authority: ENV.freeze_authority });
  check(s.eth.ok === true, `wallet eth (Ethereum through eth_rpc_module and tx_sender_module; the release handed to ${relayer.module}): ${s.eth.error ?? ""}`);
  writeJson("session.json", s);
});

step("connect: the account and both sides' balances", async (app) => {
  await shot(app, "b04-start");
  check((await evalIn(app, "deposit.review", "enabled")) === false, "no deposit before the wallet is connected");
  await click(app, "wallet.connect");
  await waitFor(app, async () => { if ((await get(app, "selecting")) !== true) throw new Error("not selecting"); }, 10000, "account selection");
  await idle(app);
  await picture(app, "b05-wallet-account-selection");
  await click(app, "wallet.account.0");
  await waitFor(app, async () => { if (!(await get(app, "connectedAccount"))) throw new Error("not connected"); }, 10000, "connected");
  await click(app, "header.refresh");
  await idle(app);
  const info = await getJson(app, "info");
  check(info.eth_relayer && hex(info.eth_relayer.address) === hex(ENV.relayer), `the view knows the person's relayer (${JSON.stringify(info.eth_relayer)})`);
  const j = chain("connected");
  check(hex(info.user.depositor) === hex(j.eth.user), "the account the view shows is the chain's depositor");
  check(String(info.user.eth_balance_wei) === String(j.eth.user_balance_wei), `the Ethereum balance the view shows equals anvil's (${j.eth.user_balance_wei} wei)`);
  await toTop(app);
  await picture(app, "b06-connected-account-and-balances");
});

// A resumed Basecamp's view opens with its defaults (it keeps the user's choices only in memory): the user's choice of the
// deposit screen is made again there, as in a view opened again: the gas drop off, and its acknowledgement (bc041-9's
// second resume: the claim asked a gas drop the run's network does not publish, 405).
async function choicesAgain(app) {
  if (!RESUME_FROM || GASDROP || (await get(app, "relayerOn")) !== true) return;
  await tab(app, "deposit");
  await click(app, "deposit.relayer");
  if ((await evalIn(app, "deposit.relayer.ack", "checked")) !== true) await click(app, "deposit.relayer.ack");
  check((await get(app, "relayerOn")) === false && (await evalIn(app, "deposit.relayer.ack", "checked")) === true, "in the view opened again the user turns the gas drop off and acknowledges, as at the deposit");
  st.choicesAgain = (st.choicesAgain || 0) + 1;
}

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

step("registry before the operator's first import", async (app) => {
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry through the module (lez_core's first sync of the zone may hold it)");
  check(has(await evalIn(app, "registry.token.0", "text"), "ETH  registered"), "ETH registered on the vault");
  check((await evalIn(app, "registry.lez.0", "visible")) === false, "no LEZ side before the operator's first import");
  await picture(app, "b07-registry-before-the-import");
});

step("deposit: private, approved in evm_signer_ui", async (app) => {
  await tab(app, "deposit");
  check((await get(app, "destKind")) === "private", "private destination pre-selected");
  if (GASDROP) {
    // The gas drop as the view opens: its box checked, the module's fee payer line naming the network's relayer (read
    // from the gateway by the chain service), the indicator (the privacy list's gas-drop item). Unchecked once, the
    // view asks for the acknowledgement that the user's own account would pay; checked again, it no longer does.
    const R = ENV.gasdrop.relayer;
    check((await get(app, "relayerOn")) === true && (await evalIn(app, "deposit.relayer", "checked")) === true, "the gas drop's box is checked as the view opens");
    await waitFor(app, async () => { if ((await get(app, "gasDrop !== null && !!gasDrop.fee_payer && !!gasDrop.published")) !== true) throw new Error(await get(app, "JSON.stringify(gasDrop)")); }, 120000, "the module's fee payer for this session");
    st.gasDropInfo = await getJson(app, "gasDrop");
    check(hex(st.gasDropInfo.published.relayer) === hex(R), `the module reads the network's relayer ${R} (its terms at ${st.gasDropInfo.terms_url})`);
    check(st.gasDropInfo.fee_payer.startsWith("fee payer: a fresh one-time private account, credited (sealed) by the network's gas-drop relayer ") && has(st.gasDropInfo.fee_payer.toLowerCase(), hex(R)), `the fee payer line names it: ${st.gasDropInfo.fee_payer}`);
    check((await get(app, "gasDropPays")) === true, "the view's indicator: a gas drop pays the LEZ fee");
    st.depositLeaksOn = await evalIn(app, "deposit.leaks.summary", "text");
    log({ deposit_fee_payer: st.gasDropInfo.fee_payer, deposit_leaks: st.depositLeaksOn });
    await picture(app, "b08-deposit-defaults-gas-drop-on");
    await click(app, "deposit.relayer");
    await waitFor(app, async () => { if ((await get(app, "gasDrop !== null && gasDrop.opted_out === true")) !== true) throw new Error(await get(app, "JSON.stringify(gasDrop)")); }, 60000, "the module's opt-out line");
    check((await get(app, "relayerOn")) === false && (await evalIn(app, "deposit.relayer.ack", "visible")) === true && (await evalIn(app, "deposit.relayer.ack", "checked")) === false, "unchecked: the view asks for the acknowledgement, not given");
    check((await get(app, "gasDropPays")) === false, "the indicator: no gas drop pays");
    st.gasDropOptOut = await getJson(app, "gasDrop");
    st.depositLeaksOff = await evalIn(app, "deposit.leaks.summary", "text");
    log({ opt_out_fee_payer: st.gasDropOptOut.fee_payer, deposit_leaks: st.depositLeaksOff, review_enabled: await evalIn(app, "deposit.review", "enabled") });
    await picture(app, "b08a-deposit-gas-drop-unchecked-asks-acknowledgement");
    await click(app, "deposit.relayer");
    await waitFor(app, async () => { if ((await get(app, "gasDrop !== null && !!gasDrop.published")) !== true) throw new Error(await get(app, "JSON.stringify(gasDrop)")); }, 60000, "the module's fee payer again");
    check((await get(app, "relayerOn")) === true && (await evalIn(app, "deposit.relayer.ack", "visible")) === false && (await get(app, "gasDropPays")) === true, "checked again: no acknowledgement asked; a gas drop pays");
    await picture(app, "b08b-deposit-gas-drop-checked-again");
  } else {
    // The gas drop (the network relayer's sealed credit for the LEZ fee) is not in this run: the user's own private
    // account pays the LEZ fee (funded by ops.sh fund), which the user acknowledges.
    if ((await get(app, "relayerOn")) === true) await click(app, "deposit.relayer");
    if ((await evalIn(app, "deposit.relayer.ack", "checked")) !== true) await click(app, "deposit.relayer.ack");
    check((await get(app, "relayerOn")) === false && (await evalIn(app, "deposit.relayer.ack", "checked")) === true, "gas drop off; the fee payer acknowledged");
  }
  const before = chain("before deposit");
  await picture(app, "b08-deposit-defaults");
  await click(app, "deposit.review");
  await approve(app, "Deposit", "b09-deposit-review");
  st.depositApproval = await viewSend(app, "deposit", "b10-deposit-waits-for-the-signer");
  await waitFor(app, async () => { if (!has(await get(app, "depositText"), "Deposited")) throw new Error(`${await get(app, "depositText")} ${await get(app, "lastError")}`); }, 300000, "the deposit sent");
  st.deposit = await get(app, "depositText");
  check(has(st.deposit, "private account"), `deposited to a private account: ${st.deposit}`);
  await click(app, "header.refresh");
  await idle(app);
  const j = chain("after deposit");
  const deps = j.eth.logs.Deposit;
  check(deps.length === before.eth.logs.Deposit.length + 1, `one Deposit log more on the vault (${deps.length})`);
  const d = deps[deps.length - 1];
  check(hex(d.topics[0]).endsWith(hex(j.eth.user)), "the Deposit log names the user's account as depositor");
  const inVault = BigInt(j.eth.vault_balance_wei) - BigInt(before.eth.vault_balance_wei), paid = BigInt(before.eth.user_balance_wei) - BigInt(j.eth.user_balance_wei);
  check(inVault >= word(d.data, 2) && paid > inVault, `the vault holds ${inVault} wei more (the Deposit log's ${word(d.data, 2)} and its fees); the user paid ${paid} wei with gas`);
  st.leaf = Number(word(d.data, 1));
  st.depositTx = d.tx;
  await picture(app, "b11-deposit-sent");
});

step("positions before the import (recovery from the seed)", async (app) => {
  await tab(app, "positions");
  await readPositions(app, async () => (await depositStates(app)) === "waiting for the root import" || await depositStates(app), "the deposit found from the seed");
  const p = await getJson(app, "positions");
  check(p.deposits.length === 1 && p.deposits[0].state === "waiting for the root import", `the deposit found from the seed, waiting for the import (${p.deposits.length})`);
  check(p.deposits[0].leaf_index === st.leaf, `the recovered deposit is the vault's leaf ${st.leaf}`);
  await picture(app, "b12-positions-before-the-import");
});

step(GASDROP ? "the operator's import; the user's own native LEZ read (not the user's steps)" : "the operator's import and the fee for the private account (not the user's steps)", async (app) => {
  const before = chain("before import");
  st.import = ops("import");
  if (GASDROP) {
    st.nativeBefore = ops("balances");
    check(st.nativeBefore.public_0 === "0" && st.nativeBefore.private_0 === "0", `the user's own native LEZ before the claim: public /0 ${st.nativeBefore.public_0}, private /0 ${st.nativeBefore.private_0} (nobody funds it)`);
  } else st.fund = ops("fund");
  const j = chain("after import");
  const fresh = j.lez.txs.filter((t) => !before.lez.txs.some((b) => b.tx === t.tx));
  check(fresh.length > 0 && fresh.every((t) => !t.reverted), `the import's and the fee's LEZ transactions applied, none reverted (${fresh.length})`);
  await tab(app, "registry");
  await click(app, "registry.refresh");
  await idle(app);
  check((await evalIn(app, "registry.lez.0", "visible")) === true, "the LEZ side of the token is shown (token(cid, ETH), read by the module)");
  log({ registry_lez: await evalIn(app, "registry.lez.0", "text"), registry_eth: await evalIn(app, "registry.token.0", "text"), registry_vault: await evalIn(app, "registry.vault", "text") });
  writeJson("registry-after-import.json", await getJson(app, "registry"));
  await picture(app, "b13-registry-caps-and-utilisation-after-the-import");
});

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

step(GASDROP ? "the private claim through the network's gas drop, once its random delay has passed" : "the private claim, once its random delay has passed (proven by lez_core)", async (app) => {
  await choicesAgain(app);
  await tab(app, "positions");
  await readPositions(app, async () => (await depositStates(app)) === "claimable" || await depositStates(app), "the deposit claimable (the root imported)");
  await tab(app, "claim");
  await click(app, "claim.pick.0");
  check((await get(app, "claimMode")) === "private", "the private claim pre-selected");
  if ((await get(app, "heldUntil[0] !== undefined")) === true) {
    check((await evalIn(app, "claim.submit", "enabled")) === false, "held by the deposit's random delay");
    await picture(app, "b14-claim-held-by-its-delay");
    await userWaits(app, "heldUntil[0]");
    await waitFor(app, async () => { if ((await get(app, "held(0)")) !== false) throw new Error("held"); }, 10000, "the delay passed");
    check((await get(app, "skipDelay")) === false, "the delay was waited out, not overridden");
  } else {
    // The view keeps a deposit's random delay only in its memory (Main.qml: heldUntil, set when the deposit is sent): a
    // Basecamp opened after the deposit holds nothing for it. Only a resumed Basecamp may be in that case.
    check(!!RESUME_FROM, "the view holds no delay for the deposit only when this Basecamp opened after it (resumed)");
    st.claimDelayNotHeld = "this Basecamp opened after the deposit (resumed): the view keeps a deposit's random delay only in memory, so it held nothing here, and the delay was not waited out";
    log({ claim_delay: st.claimDelayNotHeld });
    check((await evalIn(app, "claim.submit", "enabled")) === true, "the claim button enabled (no hold in this view)");
    await picture(app, "b14-claim-not-held-in-a-resumed-view");
  }
  if (GASDROP) {
    const fp = await evalIn(app, "claim.feePayer", "text");
    st.claimFeePayerShown = fp;
    check(has(fp.toLowerCase(), hex(ENV.gasdrop.relayer)) && has(fp, "gas-drop relayer"), `the claim screen names the fee payer: ${fp}`);
    log({ claim_leaks: await evalIn(app, "claim.leaks.summary", "text") });
    await picture(app, "b14a-claim-fee-payer-the-network-relayer");
  }
  const before = chain("before claim");
  await click(app, "claim.submit");
  await approve(app, "Private claim", "b15-claim-review");
  const started = await jobOf(app, "claim");
  log({ job_started: "claim", id: started.id, state: started.state });
  await whileProving(app, "claim", "b16-claim-job-proving");
  st.claimJob = await jobDone(app, "claim");
  await waitFor(app, async () => { if (!has(await get(app, "claimText"), "Claimed privately")) throw new Error(await get(app, "claimText + ' ' + lastError")); }, 60000, "the claim's reply applied");
  st.claim = await getJson(app, "claimReply");
  check(st.claim.settled && st.claim.private, "settled as a private transaction on the sequencer");
  if (GASDROP) {
    log({ claim_fee_payer: st.claim.fee_payer, claim_gas_drop: st.claim.gas_drop, claim_lez: st.claim.lez, claim_phases: st.claimJob.phases.map((ph) => ph.state) });
    const g = st.claim.gas_drop || {};
    check(String(st.claim.fee_payer || "").startsWith("fee payer: a fresh one-time private account, credited (sealed) by the network's gas-drop relayer ") && has(String(st.claim.fee_payer).toLowerCase(), hex(ENV.gasdrop.relayer)), `the claim's fee payer line names the network's relayer: ${st.claim.fee_payer}`);
    check(hex(g.relayer) === hex(ENV.gasdrop.relayer) && g.sealed === true && /^0x[0-9a-f]{64}$/.test(String(g.one_time)), `the relayer credited the one-time account ${g.one_time} with ${g.credit} native LEZ, sealed (the receipt proven in ${g.receipt_prove_s} s, the drop awaited ${g.secs} s)`);
    check(st.claimJob.phases.some((ph) => ph.state === "gas drop"), "the claim's job went through the gas drop");
    log({ claim_sent_by: st.claim.lez || "lez_core not loaded", note: "a gas-dropped claim is proven and sent by the chain service (seqnet-chain), not lez_core" });
  }
  await click(app, "claim.refresh");
  await idle(app);
  const j = chain("after claim");
  const t = lezTx(j, st.claim.tx_hash);
  check(t && t.kind === "private" && !t.reverted, `the claim's transaction is in LEZ block ${t && t.block}, private, not reverted`);
  check(j.lez.txs.length > before.lez.txs.length, "the zone has the claim's transaction more");
  await click(app, "header.refresh");
  await idle(app);
  await picture(app, "b17-claim-settled-privately");
});

step(GASDROP ? "the private burn to a fresh address, paid by what the gas drop left" : "the private burn to a fresh address (proven by lez_core)", async (app) => {
  await choicesAgain(app);
  await tab(app, "redeem");
  await click(app, "burn.kind.private");
  await click(app, "burn.denom.0");
  check((await get(app, "burnKind")) === "private", "the private holder (the default)");
  st.fresh = await get(app, "recipient");
  check(hex(st.fresh) !== hex(ENV.depositor) && hex(st.fresh) !== hex(ENV.relayer), `a fresh recipient generated (${st.fresh})`);
  log({ burn_leaks: await evalIn(app, "burn.leaks.summary", "text") });
  await picture(app, "b18-burn-private-defaults");
  const delayMs = (await get(app, "releaseDelayHours")) * 3600 * 1000;
  await click(app, "burn.submit");
  await approve(app, "Burn", "b19-burn-review");
  const started = await jobOf(app, "burn");
  check(started.params.release_delay_ms === delayMs, `the burn's job carries the view's random release delay (${delayMs} ms)`);
  await whileProving(app, "burn", "b20-burn-job-proving");
  st.burnJob = await jobDone(app, "burn");
  await waitFor(app, async () => { if (!has(await get(app, "burnText"), "Burned privately")) throw new Error(await get(app, "burnText + ' ' + lastError")); }, 60000, "the burn's reply applied");
  st.burn = await getJson(app, "burnReply");
  check(st.burn.settled && st.burn.private && st.burn.balance === "0", "settled privately; the private holding is spent");
  check(hex(st.burn.recipient) === hex(st.fresh), "the note is for the fresh recipient");
  if (GASDROP) {
    log({ burn_fee_payer: st.burn.fee_payer, burn_gas_drop: st.burn.gas_drop, burn_lez: st.burn.lez, burn_phases: st.burnJob.phases.map((ph) => ph.state) });
    const g = st.burn.gas_drop || {};
    check(String(st.burn.fee_payer || "").startsWith("fee payer: the one-time account ") && hex(g.one_time) === hex((st.claim.gas_drop || {}).one_time) && st.burnJob.phases.some((ph) => ph.state === "gas drop"), `paid by what the drop left: ${g.left} native LEZ in the claim's one-time account ${g.one_time}`);
    st.nativeAfter = ops("balances");
    check(st.nativeAfter.public_0 === "0" && st.nativeAfter.private_0 === "0", `the user's own native LEZ after the burn: public /0 ${st.nativeAfter.public_0}, private /0 ${st.nativeAfter.private_0}`);
    st.gasDropLines = ops("gasdrop-lines");
    log({ gasdrop_relayer_lines: st.gasDropLines });
    check(st.gasDropLines.done >= 1, `the relayer's lines: ${st.gasDropLines.done} drop(s) done, ${st.gasDropLines.refused} refused`);
  }
  const j = chain("after burn");
  const t = lezTx(j, st.burn.tx_hash);
  check(t && t.kind === "private" && !t.reverted && has(t.visible, "Burn"), `the burn's transaction is in LEZ block ${t && t.block}, private, not reverted, its Burn call visible to the checkpoint`);
  await picture(app, "b21-burn-settled-privately");
});

step("the checkpoint's input and its real proof started (the operator's prover)", async (app) => {
  st.checkpoint = ops("checkpoint-prove");
  check(st.checkpoint.burnCount === 1, `the checkpoint covers the zone's ${st.checkpoint.zone_txs} transactions in ${st.checkpoint.zone_blocks} blocks, one burn, root ${st.checkpoint.burnRoot}`);
}, { roundTrip: true });

step("admin: the vault's freeze authority freezes ETH deposits and lifts it, each approved in evm_signer_ui", async (app) => {
  await tab(app, "admin");
  await click(app, "admin.refresh");
  await idle(app);
  await waitFor(app, async () => { if ((await get(app, "admin !== null && !!admin.vault_roles")) !== true) throw new Error("no roles"); }, 60000, "the vault's roles read through eth_rpc_module");
  const roles = await getJson(app, "admin.vault_roles");
  check(hex(roles.freeze_authority) === hex(ENV.freeze_authority), `the vault's freeze authority is the keystore's account ${ENV.freeze_authority}`);
  await picture(app, "b22-admin-view");
  await click(app, "admin.vault.freeze");
  await approve(app, "setTokenDepositsFrozen", "b23-admin-freeze-review");
  st.freezeApproval = await viewSend(app, "vault-freeze", "b24-admin-freeze-waits-for-the-signer");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 300000, "the freeze's job ended");
  check((await get(app, "ethJob.state")) === "settled", `the freeze settled: ${await get(app, "adminText")}`);
  await click(app, "admin.refresh");
  await idle(app);
  let j = chain("after vault freeze");
  check(j.eth.eth_deposits_frozen_until !== "0" && j.eth.logs.TokenDepositsFrozenSet.length === 1, `anvil: ETH deposits frozen until ${j.eth.eth_deposits_frozen_until}`);
  await picture(app, "b25-admin-eth-deposits-frozen");
  await click(app, "admin.vault.unfreeze");
  await approve(app, "setTokenDepositsFrozen(false)", "b26-admin-lift-review");
  st.liftApproval = await viewSend(app, "vault-lift", "");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 300000, "the lift's job ended");
  check((await get(app, "ethJob.state")) === "settled", `the lift settled: ${await get(app, "adminText")}`);
  await click(app, "admin.refresh");
  await idle(app);
  j = chain("after vault lift");
  check(j.eth.eth_deposits_frozen_until === "0" && j.eth.logs.TokenDepositsFrozenSet.length === 2, "anvil: ETH deposits no longer frozen");
  await picture(app, "b27-admin-freeze-lifted");
}, { roundTrip: true });

step("admin: LEZ SetCap from the admin view, approved at the LEZ admin role's wallet", async (app) => {
  await tab(app, "admin");
  await click(app, "admin.refresh");
  await idle(app);
  await setField(app, "admin.cap.capacity", "12000000000");
  await click(app, "admin.setcap");
  await approve(app, "SetCap", "b28-admin-lez-setcap-review");
  await waitFor(app, async () => { if (!has(await get(app, "approvalText"), "at the role's wallet")) throw new Error(await get(app, "approvalText + ' ' + lastError")); }, 300000, "the SetCap held at the role's wallet");
  await shot(app, "b29-admin-lez-setcap-waits-for-the-role-wallet");
  st.setcapRole = ops("approve-lez setcap");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 600000, "the LEZ SetCap's job ended");
  check(has(await get(app, "adminText"), "LEZ cap set"), `accepted by the bridge program: ${await get(app, "adminText")}`);
  st.setcap = await getJson(app, "ethJob.result");
  const j = chain("after LEZ SetCap");
  const t = st.setcap.tx_hash ? lezTx(j, st.setcap.tx_hash) : null;
  log({ lez_setcap_tx: t, signer: st.setcap.signer, fee_paid_by: st.setcap.fee_paid_by });
  await tab(app, "registry");
  await click(app, "registry.refresh");
  await idle(app);
  await waitFor(app, async () => { const c = await get(app, "registry && registry.tokens[0].lez ? registry.tokens[0].lez.mint_cap.capacity : ''"); if (c !== "12000000000") throw new Error(c); }, 60000, "the mint cap read back from token(cid, ETH)");
  await picture(app, "b30-registry-lez-cap-set");
}, { roundTrip: true });

// One LEZ admin message through the module (`admin.lez`), followed to its end: a role's message is held at the role's
// wallet until the person approves it there (ops approve-lez); anyone's (Tick) is sent at once.
async function lezAdmin(app, name, action, params, role) {
  const r = await wallet(app, "admin.lez", { action, params });
  const entry = { name, action, role, record_slot: params.record.record_slot, header_given: params.record.header !== null, started: r.ok === true, error: r.error ?? null };
  if (r.ok === true && r.result && r.result.job) {
    const id = r.result.job.id;
    let jr = null;
    for (let i = 0; i < 120; i++) {
      jr = await wallet(app, "job", { id });
      if (jr.ok && ["settled", "failed", "refused", "unconfirmed"].includes(jr.result.state)) break;
      if (!entry.approved && has(JSON.stringify(jr), "approval_id")) {
        try { entry.approved = ops(`approve-lez lez-${name}${entry.header_given ? "" : "-no-header"}`); } catch (e) { entry.approve_error = e.message; break; }
      }
      await sleep(5000);
    }
    const j = jr && jr.result ? jr.result : {};
    entry.job = { state: j.state ?? null, error: j.error ?? null, phases: (j.phases || []).map((ph) => ph.state), tx_hash: j.result ? j.result.tx_hash ?? null : null,
                  block: j.result ? j.result.block ?? null : null, settled: j.result ? j.result.settled ?? null : null, what: j.result ? j.result.what ?? null : null,
                  approved: j.result ? j.result.approved ?? null : null, signed_by: j.result ? j.result.signed_by ?? null : null };
  }
  return entry;
}

step("admin: LEZ Freeze and its lift, Pause and Tick through the module, each as its role (outcomes recorded)", async (app) => {
  // The view has no button for these: the operator sends them through the module (admin.lez). Each reads its time from
  // the attestation program's record the operator's import was made under (the registry's imported_root.record_slot)
  // and, for a record in the Gloas layout, that execution block's RLP header (the capture's: the stand-in committee's
  // block); without it when the record holds the payload's fields. Freeze and its lift are the freeze authority's
  // (held at the role's wallet until approved), Pause a watcher's (this configuration names none), Tick anyone's.
  await tab(app, "registry");
  await click(app, "registry.refresh");
  await idle(app);
  const reg0 = await getJson(app, "registry");
  const slot = reg0 && reg0.imported_root ? reg0.imported_root.record_slot : null;
  check(Number.isInteger(slot) && slot > 0, `the import's record slot, as the module reads the zone (${slot})`);
  const tr = ops("time-record");
  const untilMs = (tr.timestamp + 3600) * 1000;
  const eth = "0x" + "00".repeat(20);
  const tries = [], outcome = {};
  const lezOf = async () => { await click(app, "registry.refresh"); await idle(app); const g = await getJson(app, "registry"); return g && g.tokens && g.tokens[0] ? g.tokens[0].lez : null; };
  for (const [name, action, params, role] of [
    ["freeze", "lez_freeze", { token: eth, mints: true, burns: false, until_ms: untilMs }, "freeze_authority"],
    ["lift", "lez_freeze", { token: eth, mints: true, burns: false, until_ms: 0 }, "freeze_authority"],
    ["pause", "lez_pause", { token: eth, mints: true, burns: false }, "watcher"],
    ["tick", "lez_tick", { token: eth }, "anyone"]]) {
    for (const header of [tr.header, null]) {
      const entry = await lezAdmin(app, name, action, { ...params, record: { record_slot: slot, header } }, role);
      tries.push(entry);
      log({ lez_admin_try: entry });
      outcome[name] = entry;
      if (entry.job && entry.job.state === "settled") break;
      // Without the header only when the program (or its simulation) refused the record, not when the module refused
      // before sending (no watcher) or the person did not approve.
      if (!/IMPORT_MISMATCH|SimulatedRevert|revert|refused by the bridge program|execution rules/i.test(JSON.stringify(entry))) break;
    }
    const e = outcome[name];
    if (e.job && e.job.state === "settled") {
      const j = chain(`after LEZ ${name}`);
      const t = e.job.tx_hash ? lezTx(j, e.job.tx_hash) : null;
      e.zone = t ? { block: t.block, kind: t.kind, reverted: t.reverted, variant: t.variant } : null;
      e.token_gate_after = await lezOf();
      log({ lez_admin_outcome: { name, zone: e.zone, token_gate_after: e.token_gate_after } });
      await tab(app, "registry");
      await picture(app, `b31-registry-after-lez-${name}`);
    }
  }
  writeJson("lez-admin-tries.json", { record_slot: slot, time_record: { block: tr.block, timestamp_s: tr.timestamp, header_bytes: tr.header ? (tr.header.length - 2) / 2 : 0 }, freeze_until_ms: untilMs, outcome, tries });
  st.lezAdmin = { record_slot: slot, freeze_until_ms: untilMs, outcome };
  chain("after the LEZ admin messages");
  await tab(app, "admin");
  await click(app, "admin.refresh");
  await idle(app);
  await picture(app, "b31-admin-after-the-lez-messages");
  // Freeze, its lift and Tick must settle, and the token's gate must read the freeze back (a failure here keeps the run:
  // the zone stays, and this step can run again). Pause is expected to be refused before sending: no watcher.
  const settled = (n) => outcome[n] && outcome[n].job && outcome[n].job.state === "settled";
  const notSettled = ["freeze", "lift", "tick"].filter((n) => !settled(n));
  log({ lez_pause: { error: outcome.pause && outcome.pause.error, job: outcome.pause && outcome.pause.job } });
  check(notSettled.length === 0, `LEZ Freeze, its lift and Tick settled (not settled: ${notSettled.join(", ") || "none"})`);
  const fz = outcome.freeze.token_gate_after || {}, lf = outcome.lift.token_gate_after || {};
  check(String(fz.mints_frozen_until_ms) === String(untilMs), `after the Freeze the token's mints are frozen until ${fz.mints_frozen_until_ms} ms (asked ${untilMs})`);
  check(Number(lf.mints_frozen_until_ms) < untilMs, `after the lift: mints frozen until ${lf.mints_frozen_until_ms} ms`);
}, { roundTrip: true });

step("the checkpoint: its real proof, then the relayer's submitCandidate and finalizeAttested, each approved in evm_signer_ui", async (app) => {
  let last = 0;
  await waitFor(app, async () => {
    const s = ops("checkpoint-status");
    if (Date.now() - last > 600000) { last = Date.now(); log({ checkpoint_proof: s.steps.slice(-2) }); await relayerLines(app); }
    if (!s.done) throw new Error(`proving: ${s.steps.slice(-1)[0] || "started"}`);
    if (s.rc !== 0) throw new Error(`the checkpoint's proof failed (rc ${s.rc}): ${s.steps.slice(-2).join(" | ")}`);
  }, CP_WAIT, "the checkpoint's proof");
  st.checkpointProof = ops("checkpoint-status");
  log({ checkpoint_proof_done: st.checkpointProof.steps });
  check(st.checkpointProof.rc === 0, `the checkpoint proven for real: ${st.checkpointProof.steps.filter((l) => /^(exec|prove|p254|wrap|groth16|verify|made)/.test(l)).join(" | ").slice(0, 600)}`);
  const before = chain("before checkpoint");
  st.checkpointJob = ops("checkpoint-job");
  st.submitApproval = await relayerSend(app, "relayer-submitCandidate", 1800000);
  await waitFor(app, async () => { await relayerLines(app); const j = ops(`chain ${st.fresh}`); if (j.eth.logs.CandidateSubmitted.length <= before.eth.logs.CandidateSubmitted.length) throw new Error("no CandidateSubmitted yet"); }, 600000, "the candidate on the vault");
  let j = chain("after submitCandidate");
  check(j.eth.final_state.toLowerCase() === ENV.genesis_state.toLowerCase(), "the candidate is not final before its wait (finalState is still the genesis state)");
  ops("pass-time 3601 the candidate's wait (Delta 3600 s)");
  st.finalizeApproval = await relayerSend(app, "relayer-finalizeAttested", 1800000);
  await waitFor(app, async () => { await relayerLines(app); const k = ops(`chain ${st.fresh}`); if (k.eth.logs.CheckpointFinalized.length <= before.eth.logs.CheckpointFinalized.length) throw new Error("no CheckpointFinalized yet"); }, 600000, "the checkpoint finalized on the vault");
  j = chain("after finalizeAttested");
  check(j.eth.final_state.toLowerCase() === String(st.checkpoint.newState).toLowerCase(), `the vault's final state is the checkpoint's (${j.eth.final_state})`);
  await relayerLines(app);
}, { roundTrip: true });

step("the release: proven here, handed to ferrata_relayer_module, its send approved in evm_signer_ui", async (app) => {
  await tab(app, "redeem");
  // Read again until the module answers: in a resumed Basecamp lez_core first syncs the blocks made since, and the view's
  // first scan can be cut at 20 s (bc041-10, resume 2: "positions is null").
  await readPositions(app, async () => (await get(app, "positions && positions.burns ? positions.burns.length : -1")) === 1 || `burns: ${await get(app, "positions && positions.burns ? positions.burns.length : 'none'")}`,
    "the private burn (release)", 900000, "redeem.refresh");
  check((await get(app, "positions.burns.length")) === 1, "the private burn found from the seed");
  await click(app, "release.pick.0");
  const heldUntil = await get(app, "releaseHeldUntil[0]");   // null when the view holds nothing for it (get gives undefined as null)
  const heldNow = (await evalIn(app, "release.submit", "enabled")) === false;
  if (heldUntil != null && !heldNow && RESUME_FROM) {
    // A Basecamp opened after the burn takes the hold from the burn's job again (Main.qml: burnFinished): in bc041-11's
    // resume 1 that hold was already over on the view's clock, so the button was enabled at once. Recorded, not waited.
    const nowMs = await get(app, "now()");
    st.releaseDelayNotHeld = `this Basecamp opened after the burn (resumed): the view took the burn's hold again as until ${heldUntil} ms (${new Date(Number(heldUntil)).toISOString()}), already past on its clock (${nowMs} ms), so the delay was not waited out here`;
    log({ release_delay: st.releaseDelayNotHeld, held_until_ms: heldUntil, view_now_ms: nowMs });
    await picture(app, "b32-release-hold-over-in-a-resumed-view");
  } else if (heldUntil != null) {
    check(heldNow, "the release is held by its random delay");
    await picture(app, "b32-release-held-by-its-delay");
    await userWaits(app, "releaseHeldUntil[0]");
  } else {
    // The view keeps the release's random delay only in its memory (Main.qml: releaseHeldUntil, drawn at the burn): a
    // Basecamp opened after the burn holds nothing for it (bc041-10, resume 3). Only a resumed Basecamp may be in that case.
    check(!!RESUME_FROM, "the view holds no delay for the burn only when this Basecamp opened after it (resumed)");
    st.releaseDelayNotHeld = "this Basecamp opened after the burn (resumed): the view keeps a burn's random delay only in memory, so it held nothing here, and the delay was not waited out";
    log({ release_delay: st.releaseDelayNotHeld });
    await picture(app, "b32-release-not-held-in-a-resumed-view");
  }
  ops("pass-time 121 the vault release delay after finalizeAttested");
  await waitFor(app, async () => { if ((await get(app, "releaseHeld(0)")) !== false) throw new Error("held"); }, 10000, "the delay passed");
  check((await get(app, "releaseSkipDelay")) === false, "the delay was waited out, not overridden");
  check(has(await evalIn(app, "release.submit", "text"), "relayer"), `the button names the relayer: ${await evalIn(app, "release.submit", "text")}`);
  await click(app, "release.submit");
  await approve(app, "Release", "b33-release-review");
  await waitFor(app, async () => { if (!has(await get(app, "approvalText"), "Proving the release") && !has(await get(app, "approvalText"), "relayer")) throw new Error(await get(app, "approvalText + ' ' + lastError")); }, 300000, "the release proving");
  await picture(app, "b34-release-proving-on-this-machine");
  // The proof, the hand-over, the relayer's wrap: the relayer's send then waits in the Signer app.
  await waitFor(app, async () => {
    await relayerLines(app);
    // "Not released" ends the wait (a throw here would only be retried until WAIT): the step then fails on it below.
    if (has(await get(app, "releaseText"), "Not released")) return;
    if (!(await signerHasRequest(app))) throw new Error(`waiting: ${(await get(app, "approvalText")).slice(0, 120)}`);
  }, WAIT, "the relayer's release send in the Signer app");
  if (has(await get(app, "releaseText"), "Not released")) throw new Error(await get(app, "releaseText"));
  await shot(app, "b35-release-handed-to-the-relayer");
  st.releaseApproval = await signerApprove(app, "relayer-release", { timeout: 60000 });
  await waitFor(app, async () => { await relayerLines(app); if (!has(await get(app, "releaseText"), "Released:")) throw new Error(await get(app, "releaseText + ' ' + lastError")); }, 1800000, "the release");
  const text = await get(app, "releaseText");
  check(has(text.toLowerCase(), hex(st.fresh)) && has(text, "sent by"), `paid to the burn's fresh recipient: ${text}`);
  st.releaseJob = await getJson(app, "ethJob");
  const res = st.releaseJob.result;
  check(res.relayer && res.relayer.job && res.proof && res.proof.dev_mode !== true, `handed to ${res.relayer && res.relayer.module} as ${res.relayer && res.relayer.job}; proven by ${res.proof && res.proof.by} in ${res.proof && res.proof.prove_ms} ms`);
  const j = chain("after release");
  check(BigInt(j.eth.fresh.balance_wei) > 0n, `the fresh address holds ${j.eth.fresh.balance_wei} wei on anvil`);
  const rel = j.eth.logs.Release;
  check(rel.length === 1 && hex(rel[0].topics[2]).endsWith(hex(st.fresh)) && hex(rel[0].tx) === hex(res.tx_hash), "one Release log on the vault, to the fresh address, in the job's transaction");
  const amount = word(rel[0].data, 0), relayerAddr = "0x" + hex(rel[0].data).slice(64 + 24, 128), relayFee = word(rel[0].data, 2);
  check(hex(relayerAddr) === hex(ENV.relayer), `the Release log names the relayer ${relayerAddr} (relay fee ${relayFee} wei)`);
  check(BigInt(j.eth.fresh.balance_wei) <= amount - relayFee, `the fresh address got ${j.eth.fresh.balance_wei} of the Release log's ${amount} wei`);
  st.replay = ops(`replay ${res.tx_hash}`);
  check(st.replay.reverted && st.replay.nullifier_already_used, `the same release again reverts with NullifierAlreadyUsed() (${st.replay.selector})`);
  await approveRelayerFees(app, 180000);
  await openApp(app, "ferrata_bridge_ui");
  await click(app, "header.refresh");
  await idle(app);
  await toTop(app);
  await picture(app, "b36-released-to-the-fresh-address");
}, { roundTrip: true });

step("positions, registry and privacy after the round trip", async (app) => {
  await tab(app, "positions");
  await readPositions(app, async () => { const t = await evalIn(app, "positions.summary", "text"); return (has(t, "0 not released") && has(t, "0 not claimed")) || t; }, "the positions after the round trip");
  const s = await evalIn(app, "positions.summary", "text");
  check(has(s, "0 not released") && has(s, "0 not claimed"), `recovery from the seed: ${s}`);
  await picture(app, "b37-positions-after-the-round-trip");
  await tab(app, "registry");
  await readRegistry(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0", "the registry after the round trip");
  writeJson("registry-after-the-round-trip.json", await getJson(app, "registry"));
  log({ registry_lez: await evalIn(app, "registry.lez.0", "text"), registry_eth: await evalIn(app, "registry.token.0", "text"), registry_vault: await evalIn(app, "registry.vault", "text") });
  await picture(app, "b38-registry-caps-and-utilisation-after-the-round-trip");
  await tab(app, "privacy");
  await picture(app, "b39-privacy");
}, { roundTrip: true });

step("admin: the freeze authority revokes the finalized checkpoint from the admin view, approved in evm_signer_ui", async (app) => {
  // Reject-only (the vault's revokeFrom): the checkpoint stops counting and finalState returns to the state it was built
  // on; the release already paid stays paid (its nullifier stays used). Within the vault's revokeWindow (1 day here).
  await approveRelayerFees(app, RESUME_FROM ? 120000 : 3000);   // one still waiting (a resumed relayer asks again) goes first
  await openApp(app, "ferrata_bridge_ui");
  const before = chain("before the revocation");
  const fin = before.eth.logs.CheckpointFinalized || [];
  check(fin.length === 1, `one finalized checkpoint on the vault (${fin.length})`);
  const index = Number(BigInt(fin[0].topics[0]));
  await tab(app, "admin");
  await waitFor(app, async () => {   // clicked again until the module answers (a cut read leaves admin null)
    await click(app, "admin.refresh");
    await idle(app);
    if ((await get(app, "admin !== null && !!admin.vault_roles")) !== true) throw new Error(`no roles (${await get(app, "lastError")})`);
  }, 600000, "the vault's roles read again");
  const actions = await getJson(app, "vaultAction.model");
  const k = actions.indexOf("revoke_from");
  check(k >= 0, `the admin view offers revoke_from among ${actions.length} vault actions`);
  const r = await app.inspector.send("setProperty", { objectId: await idOf(app, "admin.any.action"), property: "currentIndex", value: k });
  if (r.error) throw new Error(`admin.any.action: ${r.error}`);
  log({ chose: "admin.any.action", value: "revoke_from" });
  await sleep(300);
  await setField(app, "admin.any.params", JSON.stringify({ index }));
  await picture(app, "b40-admin-revoke-from-chosen");
  await click(app, "admin.any.send");
  await approve(app, "revoke_from", "b41-admin-revoke-review");
  st.revokeApproval = await viewSend(app, "vault-revoke", "b42-admin-revoke-waits-for-the-signer");
  await waitFor(app, async () => { if ((await get(app, "!!ethJob && jobOver(ethJob)")) !== true) throw new Error(await get(app, "ethJob ? ethJob.state : ''")); }, 300000, "the revocation's job ended");
  check((await get(app, "ethJob.state")) === "settled", `the revocation settled: ${await get(app, "adminText")}`);
  const j = chain("after the revocation");
  const rv = j.eth.logs.CheckpointsRevoked || [];
  check(rv.length === 1 && Number(BigInt(rv[0].topics[0])) === index, `anvil: CheckpointsRevoked from checkpoint ${index} (transaction ${rv[0] && rv[0].tx})`);
  check(hex(j.eth.final_state) === hex(ENV.genesis_state), `anvil: finalState is back at the state the checkpoint was built on (${j.eth.final_state})`);
  check(j.eth.logs.Release.length === 1, "the release already paid stays paid (one Release log)");
  st.revocation = { index, tx: rv[0].tx, block: rv[0].block, final_state: j.eth.final_state };
  await click(app, "admin.refresh");
  await idle(app);
  await picture(app, "b43-admin-checkpoint-revoked");
}, { roundTrip: true });

step("records: the view's calls, the module's reports, the relayer's lines, the sender's live sends", async (app) => {
  const calls = await getJson(app, "callLog");
  writeJson("view-calls.json", calls);
  const longest = calls.reduce((m, c) => Math.max(m, c.ms), 0);
  // A call the host cut (Basecamp's 20 s: lez_core's sync of the zone held some reads past it) is recorded, not hidden; each
  // must have been made again and answered by a later call of the same method.
  const cut = calls.filter((c) => /Logos host|timed out/i.test(c.error) || c.ms >= HOST_CAP_MS);
  const unanswered = cut.filter((c) => !calls.some((d) => d.method === c.method && d.ok && calls.indexOf(d) > calls.indexOf(c)));
  st.cutCalls = cut.map((c) => ({ method: c.method, ms: c.ms, error: c.error }));
  log({ view_calls_cut_by_the_host: st.cutCalls });
  check(unanswered.length === 0, `every call of the view the host cut was made again and answered (${calls.length} calls; ${cut.length} cut: ${[...new Set(cut.map((c) => c.method))].join(", ") || "none"}; the longest ${longest} ms)`);
  const jobs = await wallet(app, "jobs", {});
  writeJson("jobs.json", jobs.result ?? jobs);
  for (const m of ["lez_report", "eth_report"]) { const r = await wallet(app, m, {}); writeJson(`${m.replace("_", "-")}.json`, r.result ?? r); }
  await relayerLines(app);
  writeJson("relayer-status.json", await callModule(app, "ferrata_relayer_module", "status", [JSON.stringify({ since: 0 })], { quiet: true }));
  writeJson("tx-sender-live-sends.json", await callModule(app, "tx_sender_module", "live_sends", [], { quiet: true }));
  writeJson("approvals.json", st.approvals);
  ops("records");
  writeJson("summary.json", { deposit: st.deposit, leaf: st.leaf, deposit_tx: st.depositTx, claim: st.claim, burn: st.burn, fresh: st.fresh,
    claim_job: st.claimJob, burn_job: st.burnJob, checkpoint: st.checkpoint, checkpoint_job: st.checkpointJob, release_job: st.releaseJob,
    replay: st.replay, setcap: st.setcap, revocation: st.revocation, approvals: st.approvals, resumed_from: RESUME_FROM || null,
    claim_delay_not_held: st.claimDelayNotHeld || null, release_delay_not_held: st.releaseDelayNotHeld || null, lez_admin: st.lezAdmin || null, view_calls_cut: st.cutCalls || [], choices_again: st.choicesAgain || 0,
    gas_drop: GASDROP ? { info: st.gasDropInfo, opt_out: st.gasDropOptOut, deposit_leaks_on: st.depositLeaksOn, deposit_leaks_off: st.depositLeaksOff,
      claim_fee_payer_shown: st.claimFeePayerShown, native_before: st.nativeBefore, native_after: st.nativeAfter, relayer_lines: st.gasDropLines } : null });
  await callModule(app, "ferrata_relayer_module", "stop", [JSON.stringify({ reason: "the run's end" })]);
}, { last: true });

run();
