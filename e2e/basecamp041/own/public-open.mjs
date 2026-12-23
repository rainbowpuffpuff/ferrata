// Acceptance D (e2e/basecamp041/own/README.md): the mini-app opens a network session at the public LEZ testnet's bare
// RPC address with a fresh throwaway phrase (made by the module: New phrase), the module finds the deployment it knows
// by the zone's id and checks it (program image, configuration paired with the vault and chain, the vault holding that
// configuration), and the registry is read. Read only: nothing is signed or sent to LEZ or Sepolia; the module paces
// the testnet's RPC at two requests a second. The new phrase's words are hidden at once and never read by this driver.
// Records in $BASECAMP_OUT (events.jsonl, shots/, public-open.json).
//   BC041_LEZ_RPC  the LEZ RPC address (https://testnet.lez.logos.co)
//   BC041_SEPOLIA_RPC  the Sepolia RPC typed into the view (scripts/pubnet-endpoints.json's second,
//                  https://rpc.sepolia.ethpandaops.io: the view's default, publicnode, answers the vault's older logs
//                  with "pruned history unavailable", and the registry reads every TokenRegistered log)
import { fw, log, shot, sleep, writeJson, evalIn, step, check, has, load, openApp, get, getJson, idle, click, tab, setField, wallet, waitView, scrub } from "./bc.mjs";

const RPC = process.env.BC041_LEZ_RPC || "https://testnet.lez.logos.co";
const SEPOLIA = process.env.BC041_SEPOLIA_RPC || "https://rpc.sepolia.ethpandaops.io";
const out = {};

step("Basecamp opens the mini-app", async (app) => {
  await waitView(app, "true", 120000, "the view");
  await sleep(1000);
  await shot(app, "d01-basecamp-opens-the-mini-app");
});

step("ferrata_bridge_module loaded by Basecamp's Module Inspector", async (app) => {
  out.load = await load(app, "Module Inspector", "ferrata_bridge_module", 180000);
  await openApp(app, "ferrata_bridge_ui");
  out.calls_before = await wallet(app, "calls", { reset: true });
});

step("open at the testnet's bare LEZ RPC address with a new phrase", async (app) => {
  await setField(app, "net.address", RPC);
  await setField(app, "net.eth", SEPOLIA);
  await click(app, "net.bare");
  check((await get(app, "fNetBare.checked")) === true, "the address is taken as a bare LEZ RPC address");
  check((await get(app, "fNetEthLogos.checked")) === false, "Ethereum read over HTTPS (read only)");
  await shot(app, "d02-bare-lez-rpc-address");
  await click(app, "net.generate");
  await waitView(app, "!netOpening", 600000, "the module's answer to open_network");
  await idle(app, 600000);
  // The words are hidden before anything is pictured or read: the driver never reads netWordsText.
  if ((await get(app, "netWordsText !== ''")) === true) await click(app, "net.wordsDone");
  const status = await get(app, "netStatus");
  log({ net_status: scrub(status) });
  check((await get(app, "netOpen")) === true, `the session opened (${scrub(status).slice(0, 400)})`);
  const s = await getJson(app, "netSession");
  delete s.words_sealed;
  out.session = s;
  check(s.deployment_source && has(s.deployment_source, "compiled into"), `the deployment is the one compiled into the module (${s.deployment_source})`);
  for (const c of s.checks) log({ open_check: c });
  check(s.checks.some((c) => has(c, "zone")), "the zone's id was checked");
  await shot(app, "d03-open-every-check-passes");
});

step("the registry read through the module", async (app) => {
  await tab(app, "registry");
  // Read again until the module answers: Basecamp cuts a view's call at 20 s; the module finishes the read and gives
  // it to the next call within a minute.
  let tries = 0;
  for (;;) {
    tries++;
    await click(app, "registry.refresh");
    await idle(app, 120000);
    if ((await get(app, "registry !== null && !!registry.tokens && registry.tokens.length > 0")) === true) break;
    const why = await get(app, "lastError");
    log({ registry_try: tries, last_error: scrub(why) });
    if (tries >= 6) throw new Error(`the registry not read after ${tries} tries: ${why}`);
    await sleep(5000);
  }
  log({ registry_read_after_tries: tries });
  out.registry = await getJson(app, "registry");
  out.registry_text = {};
  for (const n of ["registry.token.0", "registry.lez.0", "registry.vault"]) {
    try { out.registry_text[n] = { visible: await evalIn(app, n, "visible"), text: await evalIn(app, n, "text") }; }
    catch (e) { out.registry_text[n] = { error: e.message }; }
    log({ registry_shown: n, ...out.registry_text[n] });
  }
  writeJson("registry.json", out.registry);
  await shot(app, "d04-registry");
});

step("the module's calls counted, then the session closed", async (app) => {
  out.view_error = scrub(await get(app, "lastError"));
  // With the session open only its view may call the module (each call under the session's key): the view's own read of
  // the count (info.calls) is recorded, then the session is closed in the view and the host reads the count itself.
  if ((await get(app, "netOpen")) === true) {
    await get(app, "(function () { refreshInfo(); return true; })()");   // the view's own info call (its header's Refresh)
    await idle(app, 120000);
    out.calls_seen_by_the_view = await getJson(app, "info && info.calls ? info.calls : null");
    await click(app, "net.close");
    await waitView(app, "netOpen === false", 120000, "the session closed in the view");
  }
  const calls = await wallet(app, "calls", {});
  check(calls.ok === true, `wallet calls: ${calls.error ?? ""}`);
  out.calls = calls.result;
  log({ module_calls: JSON.stringify(out.calls) });
  writeJson("public-open.json", JSON.parse(scrub(JSON.stringify(out))));
  const targets = Object.keys(out.calls.targets || {});
  check(targets.every((t) => t === "LEZ JSON-RPC" || t === "Ethereum JSON-RPC (direct)"), `the module called only the LEZ RPC and the Sepolia RPC (${targets.join(", ")})`);
  check(!targets.includes("chain service (seqnet-chain)") && !targets.includes("tx_sender_module"), "no chain service, nothing sent through tx_sender_module");
  const sent = Object.keys((out.calls.targets || {})["LEZ JSON-RPC"]?.methods || {}).filter((m) => /send|submit/i.test(m));
  check(sent.length === 0, `no LEZ send method called (${sent.join(", ") || "none"})`);
  writeJson("public-open.json", JSON.parse(scrub(JSON.stringify(out))));
}, { always: true });

fw.run();
