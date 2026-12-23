// RFP-022 U.1/U.2, acceptance A (e2e/basecamp041/README.md): every module of the run loaded in ONE Logos Basecamp through
// Basecamp's own inspectors (a click on each Load), each core module asked for its version through the view's `logos`
// (Basecamp's bridge), the Signer app (evm_signer_ui) and the mini-app (ferrata_bridge_ui) opened; a picture of each state.
// Records in $BASECAMP_OUT (events.jsonl, shots/, smoke.json).
//   BASECAMP_CORE  the core modules, in load order (space-separated)
//   BASECAMP_APPS  the ui modules installed beside the mini-app (Basecamp's Apps Inspector)
import { fw, log, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep } from "../../modules/ferrata_bridge_ui/basecamp/lib.mjs";
const { test, run } = fw;

const V = "ferrata.root";
const CORE = (process.env.BASECAMP_CORE || "").split(/\s+/).filter(Boolean);
const APPS = (process.env.BASECAMP_APPS || "").split(/\s+/).filter(Boolean);
const out = { core: {}, apps: {}, versions: {} };
let failed = "";
function step(name, fn) {
  test(name, async (app) => {
    if (failed) throw new Error(`not run: "${failed}" failed`);
    const t0 = Date.now();
    try { await fn(app); log({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { failed = name; log({ step: name, ok: false, ms: Date.now() - t0, error: e.message }); throw e; }
  });
}
// The toggle of a module's row that is on screen (an inspector page not shown may still hold rows).
async function shownToggle(app, name) {
  for (const id of await idsOf(app, "objectName", `moduleRow.loadToggle.${name}`)) {
    const r = await app.inspector.send("evaluate", { objectId: id, expression: "visible ? text : ''" });
    if (!r.error && r.result) return { id, text: r.result };
  }
  return null;
}
// A visible item whose text is exactly `text`, clicked by id: the framework's findAndClick matches a substring, and the
// mini-app's own hint ("Settings → Module Inspector → ...") would take the click.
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
  // A ui module, once loaded, is opened by Basecamp (its sidebar entry), and the inspector's row goes off screen.
  await waitFor(app, async () => {
    if (inspector === "Apps Inspector" && (await idsOf(app, "objectName", `sidebar.app.${name}`)).length > 0) return;
    const u = await shownToggle(app, name);
    if (!u || u.text !== "Unload") throw new Error(u ? u.text : "no row");
  }, timeout, `${name} loaded`);
  return Date.now() - t0;
}
const get = (app, expr) => evalIn(app, V, expr);
async function callFromView(app, module, method, args) {
  const raw = await get(app, `JSON.stringify(logos.callModule(${JSON.stringify(module)}, ${JSON.stringify(method)}, ${JSON.stringify(args)}))`);
  let r = raw; for (let i = 0; i < 3 && typeof r === "string"; i++) { try { r = JSON.parse(r); } catch (e) { break; } }
  return r;
}

step("Basecamp opens the mini-app", async (app) => {
  await waitFor(app, async () => { await app.expectTexts(["Ferrata Bridge"]); }, 120000, "the view");
  await sleep(1000);
  await shot(app, "a01-basecamp-opens-the-mini-app");
});

step("the core modules loaded by Basecamp's Module Inspector", async (app) => {
  for (const m of CORE) { out.core[m] = { load_ms: await load(app, "Module Inspector", m, 180000) }; log({ loaded: m, ...out.core[m] }); }
  await sleep(1500);
  await shot(app, "a02-module-inspector-all-core-modules-loaded");
});

step("the Signer app loaded by Basecamp's Apps Inspector", async (app) => {
  for (const a of APPS) { out.apps[a] = { load_ms: await load(app, "Apps Inspector", a, 120000) }; log({ loaded_app: a, ...out.apps[a] }); }
  await sleep(1500);
  await shot(app, "a03-apps-inspector-signer-loaded");
});

step("each core module answers from inside this Basecamp", async (app) => {
  await clickName(app, "sidebar.app.ferrata_bridge_ui");
  await sleep(1000);
  for (const m of CORE) {
    const method = m === "ferrata_bridge_module" ? "wallet" : m === "lez_core" ? "get_sequencer_addr" : "version";
    const args = m === "ferrata_bridge_module" ? [JSON.stringify({ method: "jobs", params: {} })] : [];
    try { out.versions[m] = { method, reply: await callFromView(app, m, method, args) }; }
    catch (e) { out.versions[m] = { method, error: e.message }; }
    log({ asked: m, method, reply: JSON.stringify(out.versions[m]).slice(0, 600) });
  }
  writeJson("smoke.json", out);
});

step("the Signer app and the mini-app side by side in the sidebar", async (app) => {
  for (const a of APPS) {
    const ids = await idsOf(app, "objectName", `sidebar.app.${a}`);
    log({ sidebar: a, entries: ids.length });
    if (ids.length) { await clickName(app, `sidebar.app.${a}`); await sleep(2000); await shot(app, `a04-${a}-open`); }
  }
  await clickName(app, "sidebar.app.ferrata_bridge_ui");
  await sleep(1000);
  await shot(app, "a05-the-mini-app-again");
});

run();
