// RFP-022 U.1/U.2, acceptance C (e2e/basecamp041/README.md): recovery from the seed in a SECOND Logos Basecamp whose user
// directory and HOME are new and empty (hook.sh starts it after the round trip's Basecamp has exited). The modules are
// loaded by clicks in the Module Inspector; the host points eth_rpc_module at the run's anvil and opens the module's
// session from the seed (the chain service's `module.session`: the stand-in that still holds it) with a fresh copy of the
// LEZ wallet made from that seed; the person connects and recovers. Everything the round trip did must be found again:
// the deposit claimed, the burn released; the registry with its caps and utilisation. Records in $BASECAMP_OUT.
import { execFileSync } from "node:child_process";
import { appendFileSync } from "node:fs";
import { fw, OUT, log, idOf, idsOf, evalIn, clickName, shot, waitFor, sidebarSection, writeJson, sleep } from "../../modules/ferrata_bridge_ui/basecamp/lib.mjs";
const { test, run } = fw;

const V = "ferrata.root";
const CORE = (process.env.BASECAMP_CORE || "eth_rpc_module lez_core ferrata_bridge_module").split(/\s+/).filter(Boolean);
let failed = "";
function step(name, fn) {
  test(name, async (app) => {
    if (failed) throw new Error(`not run: "${failed}" failed`);
    const t0 = Date.now();
    try { await fn(app); log({ step: name, ok: true, ms: Date.now() - t0 }); }
    catch (e) { failed = name; log({ step: name, ok: false, ms: Date.now() - t0, error: e.message }); throw e; }
  });
}
function check(cond, what) { if (!cond) throw new Error(`check failed: ${what}`); log({ check: what }); }
const has = (text, part) => String(text).indexOf(part) >= 0;
const hex = (h) => String(h || "").toLowerCase().replace(/^0x/, "");
function ops(args) {
  // No shell: each word of `args` is one argument of ops.sh.
  const [cmd, ...pre] = process.env.BC041_OPS.trim().split(/\s+/);
  const out = execFileSync(cmd, [...pre, ...String(args).trim().split(/\s+/)], { encoding: "utf8", maxBuffer: 64 << 20, stdio: ["ignore", "pipe", "pipe"] });
  log({ ops: args, out: out.slice(-1500) });
  return JSON.parse(out.trim().split("\n").pop());
}
const ENV = ops("env");
async function shownToggle(app, name) {
  for (const id of await idsOf(app, "objectName", `moduleRow.loadToggle.${name}`)) {
    const r = await app.inspector.send("evaluate", { objectId: id, expression: "visible ? text : ''" });
    if (!r.error && r.result) return { id, text: r.result };
  }
  return null;
}
async function clickText(app, text) {
  const r = await app.findByProperty("text", text);
  for (const m of r.matches ?? []) {
    const v = await app.inspector.send("evaluate", { objectId: m.id, expression: "visible && width > 0 && height > 0" });
    if (v.result !== true) continue;
    const c = await app.inspector.send("click", { objectId: m.id });
    if (c.error) throw new Error(`click ${text}: ${c.error}`);
    await sleep(300);
    return;
  }
  throw new Error(`no visible item with the text ${text}`);
}
async function load(app, name) {
  await clickName(app, await sidebarSection(app, "Settings"));
  await sleep(500);
  await clickText(app, "Module Inspector");
  await sleep(800);
  await waitFor(app, async () => { if (!(await shownToggle(app, name))) throw new Error("no row"); }, 30000, `${name} in the Module Inspector`);
  const t = await shownToggle(app, name);
  if (t.text === "Load") { const r = await app.inspector.send("click", { objectId: t.id }); if (r.error) throw new Error(`click Load ${name}: ${r.error}`); }
  await waitFor(app, async () => { const u = await shownToggle(app, name); if (!u || u.text !== "Unload") throw new Error(u ? u.text : "no row"); }, 180000, `${name} loaded`);
  log({ loaded: name, was: t.text });
}
const get = (app, expr) => evalIn(app, V, expr);
const getJson = async (app, expr) => JSON.parse(await get(app, `JSON.stringify(${expr})`));
async function idle(app) { await waitFor(app, async () => { const b = await get(app, "busy"); if (b !== 0) throw new Error(`busy ${b}`); }, 1800000, "the view's calls to finish"); }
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
async function click(app, name) { await sleep(100); if ((await evalIn(app, name, "visible && enabled")) !== true) throw new Error(`${name} is not visible and enabled`); await reveal(app, name); await clickName(app, name); }
async function tab(app, name) { await click(app, `tab.${name}`); await sleep(250); }
async function picture(app, name) { await idle(app); await sleep(300); await shot(app, name); }
async function callModule(app, module, method, args) {
  const raw = await get(app, `JSON.stringify(logos.callModule(${JSON.stringify(module)}, ${JSON.stringify(method)}, ${JSON.stringify(args)}))`);
  let v = raw; for (let i = 0; i < 4 && typeof v === "string"; i++) { try { v = JSON.parse(v); } catch (e) { break; } }
  log({ host_call: `${module}.${method}`, args: JSON.stringify(args).slice(0, 400), reply: JSON.stringify(v).slice(0, 1500) });
  return v;
}
const wallet = (app, method, params) => callModule(app, "ferrata_bridge_module", "wallet", [JSON.stringify({ method, params })]);

step("a second Basecamp, empty: the mini-app opens", async (app) => {
  await waitFor(app, async () => { await app.expectTexts(["Ferrata Bridge"]); }, 120000, "the view");
  await sleep(1000);
  await shot(app, "c01-second-basecamp-opens-the-mini-app");
});

step("the modules loaded by the Module Inspector; the session is empty", async (app) => {
  for (const m of CORE) await load(app, m);
  await sleep(1000);
  await shot(app, "c02-second-basecamp-modules-loaded");
  await clickName(app, "sidebar.app.ferrata_bridge_ui");
  await sleep(800);
  const jobs = await wallet(app, "jobs", {});
  const info = await wallet(app, "info", {});
  writeJson("empty-session.json", { jobs, info });
  check(!(jobs.result && jobs.result.jobs && jobs.result.jobs.length), "no job in this Basecamp's module (a new process, nothing carried over)");
  log({ before_the_seed: { info_ok: info.ok === true, error: String(info.error ?? "").slice(0, 200) } });
});

step("the host's setup and the session from the seed", async (app) => {
  await callModule(app, "eth_rpc_module", "init_defaults", []);
  await callModule(app, "eth_rpc_module", "set_chain_config", [ENV.chain_id, JSON.stringify({ endpoint: ENV.rpc })]);
  await callModule(app, "eth_rpc_module", "set_chain_enabled", [ENV.chain_id, true]);
  await callModule(app, "eth_rpc_module", "verify_chain_id", [ENV.chain_id]);
  const open = await wallet(app, "open", { chain: ENV.chain_url });
  check(open.ok === true, `wallet open (the seed from the chain service): ${open.error ?? ""}`);
  const lez = await wallet(app, "lez", JSON.parse(process.env.BC041_LEZ_PARAMS));
  check(lez.ok === true, `wallet lez (a fresh copy of the LEZ wallet made from the seed): ${lez.error ?? ""}`);
  const eth = await wallet(app, "eth", { via: "eth_rpc_module", chain_id: ENV.chain_id, from_block: ENV.from_block, user: ENV.depositor,
    relayer: JSON.parse(process.env.BC041_RELAYER_CFG), admin: ENV.admin, freeze_authority: ENV.freeze_authority });
  check(eth.ok === true, `wallet eth (reads through eth_rpc_module): ${eth.error ?? ""}`);
  writeJson("session.json", { open, lez, eth });
});

step("connect and recover from the seed: the deposit claimed, the burn released", async (app) => {
  await click(app, "wallet.connect");
  await waitFor(app, async () => { if ((await get(app, "selecting")) !== true) throw new Error("not selecting"); }, 10000, "account selection");
  await idle(app);
  await click(app, "wallet.account.0");
  await waitFor(app, async () => { if (!(await get(app, "connectedAccount"))) throw new Error("not connected"); }, 10000, "connected");
  await tab(app, "positions");
  // Read again until the module has answered with the claimed deposit: the view's call is cut at 20 s, and this Basecamp's
  // lez_core first syncs the whole zone (its wallet a copy made at the run's start).
  let tries = 0;
  await waitFor(app, async () => {
    tries++;
    await click(app, "positions.recover");
    await idle(app);
    const d = await get(app, "positions && positions.deposits ? positions.deposits.map(function (x) { return x.state; }).join(', ') : 'none'");
    if (d !== "claimed") throw new Error(`not yet, try ${tries}: ${d} (${await get(app, "lastError")})`);
  }, 1800000, "the deposit recovered from the seed, claimed");
  log({ positions_read_tries: tries });
  const p = await getJson(app, "positions");
  writeJson("positions.json", p);
  const s = await evalIn(app, "positions.summary", "text");
  log({ positions_summary: s, deposits: p.deposits.map((d) => d.state), burns: (p.burns || []).map((b) => b.state || b.released) });
  check(p.deposits.length === 1 && p.deposits[0].state === "claimed", `the deposit found from the seed, claimed (${p.deposits.map((d) => d.state).join(", ")})`);
  check((p.burns || []).length === 1, `the burn found from the seed (${(p.burns || []).length})`);
  check(has(s, "0 not released") && has(s, "0 not claimed"), `nothing left to claim or release: ${s}`);
  const j = ops("chain");
  appendFileSync(`${OUT}/chain-checks.jsonl`, JSON.stringify({ t: new Date().toISOString(), label: "recovered", ...j }) + "\n");
  check(j.eth.logs.Deposit.length === 1 && j.eth.logs.Release.length === 1, "anvil: one Deposit and one Release on the vault, as recovered");
  await picture(app, "c03-recovered-from-the-seed-positions");
});

step("the registry: caps and utilisation, read again in the second Basecamp", async (app) => {
  await tab(app, "registry");
  // Read again until the module has answered (the view's call is cut at 20 s; lez_core's first sync can hold it).
  let tries = 0;
  await waitFor(app, async () => {
    tries++;
    await click(app, "registry.refresh");
    await idle(app);
    if ((await get(app, "registry !== null && !!registry.tokens && !!registry.tokens[0] && !!registry.tokens[0].lez")) !== true) throw new Error(`not read yet, try ${tries} (${await get(app, "lastError")})`);
  }, 600000, "the registry with its LEZ side, through the module");
  log({ registry_read_tries: tries });
  const r = await getJson(app, "registry");
  writeJson("registry.json", r);
  log({ registry_lez: await evalIn(app, "registry.lez.0", "text"), registry_eth: await evalIn(app, "registry.token.0", "text"), registry_vault: await evalIn(app, "registry.vault", "text") });
  check(r.tokens[0].lez && r.tokens[0].lez.mint_cap.capacity === "12000000000", "the LEZ mint cap the admin set is read back");
  await picture(app, "c04-registry-caps-and-utilisation");
  await click(app, "header.refresh");
  await idle(app);
  await picture(app, "c05-balances-after-recovery");
});

run();
