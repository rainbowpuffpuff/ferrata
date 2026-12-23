// Helpers of the network-session runs (e2e/basecamp041/own/README.md), copied from e2e/basecamp041/roundtrip.mjs and
// smoke.mjs (those files stay as they are): steps, checks, a module loaded by a click on its Load button, a click on a
// named item of the mini-app, its review prompt, a call to a module through the view's `logos`.
import { fw, OUT, log, idOf, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep } from "../../../modules/ferrata_bridge_ui/basecamp/lib.mjs";
export { fw, OUT, log, idOf, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep };

export const V = "ferrata.root";
export const WAIT = parseInt(process.env.BC041_WAIT_MS || "10800000", 10);

// Never in a record: a recovery phrase's words, a key, a password (the run's words are never read by this driver; any
// 12-or-more-word run of lowercase words is cut out of what is logged, as a second guard).
export function scrub(s) {
  return String(s).replace(/\b([a-z]{3,8} ){11,23}[a-z]{3,8}\b/g, "<words>");
}
let failed = "";
// `always`: run even after a failed step (the records of the run: what the module called, what the view showed).
export function step(name, fn, { always = false } = {}) {
  fw.test(name, async (app) => {
    if (failed && !always) throw new Error(`not run: "${failed}" failed`);
    const t0 = Date.now();
    try { await fn(app); log({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { failed = failed || name; log({ step: name, ok: false, ms: Date.now() - t0, error: scrub(e.message) }); throw e; }
  });
}
export function check(cond, what) { if (!cond) throw new Error(`check failed: ${what}`); log({ check: what }); }
export const has = (s, part) => String(s).indexOf(part) >= 0;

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
export async function load(app, inspector, name, timeout) {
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
export async function openApp(app, name) { await clickName(app, `sidebar.app.${name}`); await sleep(900); }

export const get = (app, expr) => evalIn(app, V, expr);
export const getJson = async (app, expr) => JSON.parse(await get(app, `JSON.stringify(${expr})`));
export async function idle(app, ms = WAIT) {
  await waitFor(app, async () => { const b = await get(app, "busy"); if (b !== 0) throw new Error(`busy ${b}`); }, ms, "the view's calls to finish");
}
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
export async function click(app, name) {
  await sleep(100);
  const vis = await evalIn(app, name, "visible && enabled");
  if (vis !== true) throw new Error(`${name} is not visible and enabled`);
  await reveal(app, name);
  await clickName(app, name);
  log({ click: name });
}
export async function tab(app, name) { await click(app, `tab.${name}`); await sleep(250); }
export async function setField(app, name, value) {   // a typed value that is not secret
  const r = await app.inspector.send("setProperty", { objectId: await idOf(app, name), property: "text", value });
  if (r.error) throw new Error(`${name}: ${r.error}`);
  log({ typed: name, value });
}
// The view's own review prompt: its title and rows recorded, then Approve clicked.
export async function approve(app, titlePart, shotName) {
  await waitFor(app, async () => { if ((await get(app, "approval !== null")) !== true) throw new Error("no prompt"); }, 120000, "the view's review prompt");
  const prompt = await getJson(app, "approval");
  log({ review_prompt: scrub(JSON.stringify(prompt)).slice(0, 6000) });
  check(has(prompt.title, titlePart), `the view's review prompt is for "${titlePart}" (${prompt.title})`);
  if (shotName) await shot(app, shotName);
  await click(app, "approval.approve");
  return prompt;
}
export async function picture(app, name) { await idle(app); await sleep(300); await shot(app, name); }
// A module call through the view's `logos` (Basecamp's bridge), synchronous; `secret` calls are never logged as sent.
export async function callModule(app, module, method, args, { secret = false, quiet = false } = {}) {
  const expr = `JSON.stringify(logos.callModule(${JSON.stringify(module)}, ${JSON.stringify(method)}, ${JSON.stringify(args)}))`;
  const r = await app.inspector.send("evaluate", { objectId: await idOf(app, V), expression: expr });
  if (r.error) throw new Error(`${module}.${method}: ${scrub(r.error)}`);
  let v = r.result; for (let i = 0; i < 4 && typeof v === "string"; i++) { try { v = JSON.parse(v); } catch (e) { break; } }
  if (!quiet) log({ host_call: `${module}.${method}`, args: secret ? "<secret>" : scrub(JSON.stringify(args)).slice(0, 600), reply: scrub(JSON.stringify(v)).slice(0, 2000) });
  return v;
}
// The module's `wallet` method called by the host (set-up and records, never a user's step).
export async function wallet(app, method, params) {
  const r = await callModule(app, "ferrata_bridge_module", "wallet", [JSON.stringify({ method, params })], { quiet: true });
  log({ host_call: `wallet ${method}`, params: scrub(JSON.stringify(params)).slice(0, 400), reply: scrub(JSON.stringify(r)).slice(0, 3000) });
  return r;
}
export async function waitView(app, expr, timeout, what) {
  await waitFor(app, async () => { if ((await get(app, expr)) !== true) throw new Error(`not yet: ${what}`); }, timeout, what);
}
