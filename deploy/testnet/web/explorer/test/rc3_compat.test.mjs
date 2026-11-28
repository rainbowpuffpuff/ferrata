// rc3 keeps the activity, registry and dead-letter behaviour of 996510e5; only blocks with v0.4.0 receipts take the
// new rules. page wiring is checked where the page modules themselves need a browser shell.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { activityOf } from "../assets/activity.js";
import { deadLetters } from "../assets/lez040.js";
import { builtinPanel } from "../assets/registry_builtins.js";
import { BUILTINS, LEZ_BRIDGE_IDL, builtinProgramId } from "../assets/lez.js";
import { concat, hex, u64le } from "../assets/util.js";

class FakeNode {
  constructor(tag = null, text = undefined) { this.tag = tag; this.kids = []; this.text = text; this.attributes = {}; }
  append(...children) { this.text = undefined; this.kids.push(...children); }
  replaceChildren(...children) { this.text = undefined; this.kids = children; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener() {}
  get textContent() { return this.text !== undefined ? this.text : this.kids.map((k) => k.textContent).join(""); }
  set textContent(value) { this.text = String(value); this.kids = []; }
}

function fakeDom(t) {
  const saved = { document: globalThis.document, Node: globalThis.Node };
  globalThis.Node = FakeNode;
  globalThis.document = { createElement: (tag) => new FakeNode(tag), createTextNode: (s) => new FakeNode(null, String(s)) };
  t.after(() => { globalThis.document = saved.document; globalThis.Node = saved.Node; });
}

const textOf = (part) => Array.isArray(part) ? part.map(textOf).join("") : typeof part === "string" ? part : part.textContent;
const text = (activity) => activity.parts.map(textOf).join("");

test("activity: rc3's built-in bridge keeps 996510e5's deposit and withdraw sentences; v0.4.0 takes the new ones", async (t) => {
  fakeDom(t);
  const id = builtinProgramId("bridge"), recipient = new Uint8Array(32).fill(0x44), amount = 10_000_000_000_000n;
  const messages = {
    deposit: concat(Uint8Array.of(0), new Uint8Array(32), recipient, u64le(amount)),
    withdraw: concat(Uint8Array.of(1), u64le(amount), new Uint8Array(32)),
  };
  const programs = { decodeMessage: async (_id, message) => ({
    info: { ...BUILTINS.get(hex(id)), kind: "builtin" }, decoded: LEZ_BRIDGE_IDL.decodeInstruction(message),
  }) };
  const say = async (message, receipts) => {
    const tx = { kind: "Public", witnesses: [], nonces: [],
      execution: { root: { to: { account_id: recipient, program_account_id: id }, message } } };
    const block = receipts ? { reverted: [], receipts: [] } : { reverted: [] };
    return text(await activityOf(tx, block, 0, programs, { native: { symbol: "LGO", decimals: 9 } }));
  };
  // These expected strings were printed by running `git show 996510e5:.../activity.js` on these same two messages
  // (in a fake-DOM harness), rather than inferred from the current source.
  assert.equal(await say(messages.deposit), "someone called the Ferrata bridge: deposit");
  assert.equal(await say(messages.withdraw), "someone called the Ferrata bridge: withdraw");
  const currentDeposit = await say(messages.deposit, true);
  assert.match(currentDeposit, /^LEZ bridge credited 10,000 LGO to .+ \(a Logos Blockchain deposit; genesis allocations come this way\)$/);
  assert.doesNotMatch(currentDeposit, /Ferrata/);
  assert.equal(await say(messages.withdraw, true), "someone called bridge withdraw");
});

const descendants = (node, tag, out = []) => {
  if (node.tag === tag) out.push(node);
  for (const child of node.kids || []) descendants(child, tag, out);
  return out;
};
const programFacts = (box) => descendants(box, "tr")
  .filter((row) => row.kids.some((cell) => cell.tag === "td"))
  .map((row) => [row.kids[0].textContent, row.kids[2].textContent]);
const settle = () => new Promise((resolve) => setImmediate(resolve));
const pending = () => new Promise(() => {});

test("registry: rc3's table and note render before the version probe and change only for v0.4.0", async (t) => {
  fakeDom(t);
  let nameVersion;
  const probe = new Promise((resolve) => { nameVersion = resolve; });
  const box = builtinPanel({ lezVersion: () => probe, programIds: pending });
  // A probe that never settles must not hide anything rc3 drew at 996510e5.
  assert.deepEqual(programFacts(box), [
    ["native token", "balances and transfers of the zone's native token"],
    ["program loader", "deploys programs: segments of RISC Zero bytecode and a header naming the image"],
    ["clock", "the block id and time, ticked by the sequencer as each block's last transaction"],
    ["fee", "the fee market: base fees, the block's distribution to the producer"],
    ["bridge", "LEZ's native bridge from Logos Blockchain deposits (withdrawals disabled in this version)"],
    ["bridge lock", "locks for LEZ's native bridge"],
    ["sequencer stake", "the sequencers' stake"],
    ["cross-zone inbox", "messages arriving from other zones"],
    ["cross-zone outbox", "messages leaving for other zones"],
    ["wrapped token", "LEZ's wrapped-token program"],
  ]);
  const note = descendants(box, "p")[0];
  assert.equal(note.textContent, "Programs every LEZ v0.4 zone carries; their account ids are fixed by name (SHA-256 of a prefix and the name).");
  const rc3Table = descendants(box, "table")[0];
  nameVersion("v0.4.0");
  await settle();
  assert.notEqual(descendants(box, "table")[0], rc3Table);
  assert.deepEqual(programFacts(box).map(([name]) => name),
    ["native token", "program loader", "system upgrader", "clock", "fee", "bridge", "sequencer stake", "signature"]);
  assert.match(note.textContent, /system_upgrader.*no cross-zone programs/);

  const old = builtinPanel({ lezVersion: async () => "v0.4.0-rc3", programIds: pending });
  const oldTable = descendants(old, "table")[0];
  await settle();
  assert.equal(descendants(old, "table")[0], oldTable, "an rc3 answer leaves the old table alone");
  // The browser page cannot avoid the behavioral checks above by reverting to its old private, delayed panel.
  const source = readFileSync(new URL("../assets/registry.js", import.meta.url), "utf8");
  assert.match(source, /import \{ builtinPanel \} from "\.\/registry_builtins\.js"/);
  assert.match(source, /builtinPanel\(rpc\)/);
  assert.doesNotMatch(source, /rpc\.lezVersion\(\)/);
});

test("home and features dead-letter reads: v0.4.0 makes no removed RPC; rc3 makes 996510e5's exact call", async () => {
  const read = async (version) => {
    const calls = [];
    const value = { total_retired: 2, retained: [1] };
    const rpc = { lezVersion: async () => version, call: async (...args) => { calls.push(args); return value; } };
    return { result: await deadLetters(rpc), calls };
  };
  // The chooser both pages call (home and features).
  const current = await read("v0.4.0");
  assert.equal(current.result, null);
  assert.deepEqual(current.calls, []);
  const old = await read("v0.4.0-rc3");
  assert.deepEqual(old.result, { total_retired: 2, retained: [1] });
  assert.deepEqual(old.calls, [["getCrossZoneDeadLetters"]]);
  // Both real callers use this tested chooser; replacing either with the unguarded pre-port call cannot escape the test.
  const source = readFileSync(new URL("../assets/explorer.js", import.meta.url), "utf8");
  assert.equal([...source.matchAll(/deadLetters\(rpc\)/g)].length, 2);
  assert.doesNotMatch(source, /rpc\.call\("getCrossZoneDeadLetters"\)/);
});
