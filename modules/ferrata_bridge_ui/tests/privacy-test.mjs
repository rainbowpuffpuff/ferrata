// The view's leak indicator (qml/js/privacy.js) under Node, as QML's JavaScript engine runs it (a `.pragma library` file),
// and the defaults Main.qml gives it (RFP-022 U.05, Priv.7): a private claim's and burn's LEZ fee paid by the network's
// gas-drop relayer by default, as the `ferrata` tool does (row 258), in the tool's words about what the relayer learns
// (cli/src/flow.rs); the opt-out (the tool's --no-gas-drop, the module's no_gas_drop) behind an acknowledgement, the
// indicator then saying who pays (the user's own private account, "Elevated"), never "Minimal".
//   node modules/ferrata_bridge_ui/tests/privacy-test.mjs
import { readFileSync } from "node:fs";
import vm from "node:vm";

const src = readFileSync(new URL("../qml/js/privacy.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const P = vm.createContext({});
vm.runInContext(src, P);
const qml = readFileSync(new URL("../qml/Main.qml", import.meta.url), "utf8");
const flow = readFileSync(new URL("../../../cli/src/flow.rs", import.meta.url), "utf8");
let failed = 0;
function ok(name, cond, detail) {
  if (cond) console.log(`ok   ${name}`);
  else { failed++; console.log(`FAIL ${name}${detail ? ": " + detail : ""}`); }
}
const defaults = { kind: "private", delay: true, delayHours: 3, account: 0, denominationText: "0.001 ETH" };

// The deposit screen on the view's defaults: the fee payer is the user's own private account (level 1).
const dep = P.leaks({ ...defaults, relayer: false });
const fee = dep.find((l) => /pays the claim's LEZ fee/.test(l.text));
ok("deposit: the fee-payer line names the user's own account (private for a private claim, public for a plaintext one)",
  fee && fee.level === 1 && /Your own account/.test(fee.text) && /private account that proves/.test(fee.text) && /plaintext claim's public account/.test(fee.text), JSON.stringify(fee));
ok("deposit: no line says a relayer pays", !dep.some((l) => /relayer submits and pays/.test(l.text)));
ok("deposit: the indicator reads Elevated, not Minimal", /^Elevated/.test(P.exposure(dep)), P.exposure(dep));
// With a relayer that pays (a path that has one), the same choices read Minimal.
const depR = P.leaks({ ...defaults, relayer: true });
ok("deposit with a paying relayer: Minimal", /^Minimal/.test(P.exposure(depR)), P.exposure(depR));

// The claim screen: a private claim, held by its delay, no relayer: the fee-payer line is there too.
const claim = P.claimLeaks({ mode: "private", kind: "private", held: true, skipDelay: false, relayer: false });
ok("claim: the fee-payer line is shown", claim.some((l) => l.level === 1 && /Your own account pays the claim's LEZ fee/.test(l.text)), JSON.stringify(claim));
ok("claim: Elevated", /^Elevated/.test(P.exposure(claim)), P.exposure(claim));
const claimR = P.claimLeaks({ mode: "private", kind: "private", held: true, skipDelay: false, relayer: true });
ok("claim with a paying relayer: Minimal", /^Minimal/.test(P.exposure(claimR)), P.exposure(claimR));

// The gas drop's words are the tool's: what the relayer learns (flow.rs's claim line), and the burn's (its burn line).
const LEARNS = "the relayer learns a time, that account and the address you post from, never which deposit";
const claimG = P.claimLeaks({ mode: "private", kind: "private", held: true, skipDelay: false, relayer: true });
const g = claimG.find((l) => /Gas drop/.test(l.text));
ok("claim with the gas drop: its line says what the relayer learns in the tool's words (cli/src/flow.rs)",
  g && g.level === 0 && g.text.includes(LEARNS) && flow.includes(LEARNS), JSON.stringify(g));
ok("claim with the gas drop: the relay fee paid to the relayer the claim names, as the tool says",
  g && /the claim names that relayer/.test(g.text) && flow.includes("the claim names that relayer"), JSON.stringify(g));
const plainG = P.claimLeaks({ mode: "plain", kind: "public", held: false, skipDelay: false, relayer: true });
ok("a plaintext claim: its public account pays, gas drop or not (the tool's: no gas drop for --plaintext)",
  plainG.some((l) => /Your own account pays/.test(l.text)) && !plainG.some((l) => /Gas drop/.test(l.text)), JSON.stringify(plainG));
const BURN = "nothing is asked of any relayer, and on the zone the burn shows no link to that account or that claim";
const burnG = P.burnLeaks({ kind: "private", freshRecipient: true, relayer: true, delay: true, delayHours: 2, lezFeeDrop: true });
ok("burn with the gas drop: paid from what the drop left, in the tool's words", burnG.some((l) => l.level === 0 && l.text.includes(BURN)) && flow.includes(BURN), JSON.stringify(burnG));
const burnO = P.burnLeaks({ kind: "private", freshRecipient: true, relayer: true, delay: true, delayHours: 2, lezFeeDrop: false });
ok("burn opted out: your own private account pays, Elevated", burnO.some((l) => l.level === 1 && /Your own private account pays the burn's LEZ fee/.test(l.text)) && /^Elevated/.test(P.exposure(burnO)), P.exposure(burnO));

// Main.qml: the gas drop on by default; its box enabled outside the network session; unchecking it shows an
// acknowledgement that the claim and the burn wait for; both pass the opt-out to the module; the approval shows the
// module's fee payer line.
ok("Main.qml: relayerOn true by default", /property bool relayerOn: true/.test(qml));
const box = qml.split("\n").find((l) => l.includes('objectName: "deposit.relayer"')) || "";
ok("Main.qml: the gas-drop box enabled outside the network session, unchecking it resets the acknowledgement",
  /enabled: !netOpen/.test(box) && /relayerOn = checked; feeAcknowledged = false/.test(box) && /Gas drop \(recommended\)/.test(box), box.trim());
ok("Main.qml: the acknowledgement shown when the box is unchecked", qml.split("\n").some((l) => l.includes('objectName: "deposit.relayer.ack"') && /visible: !relayerOn/.test(l) && /onClicked: feeAcknowledged = checked/.test(l)));
const gate = "(relayerOn || feeAcknowledged || claimMode !== \"private\" || netOpen)";
ok("Main.qml: a private claim waits for the gas drop or the acknowledgement", qml.includes(gate));
ok("Main.qml: a private burn waits for the gas drop or the acknowledgement", qml.includes("(relayerOn || feeAcknowledged || burnKind !== \"private\" || netOpen)"));
ok("Main.qml: the claim and the burn pass the opt-out (no_gas_drop) to the module", (qml.match(/no_gas_drop: !relayerOn/g) || []).length >= 3);
ok("Main.qml: the claim's approval shows the fee payer (the module's line)", qml.includes('["Fee payer", feePayerText()]') && qml.includes("gasDrop.fee_payer"));
ok("Main.qml: the defaults note lists the gas drop among the defaults, in the tool's words", /and a gas drop: the network's gas-drop relayer pays/.test(qml) && qml.includes("it learns a time, that account and the address you post from, never which deposit"));

console.log(failed ? `${failed} FAILED` : "all passed");
process.exit(failed ? 1 : 0);
