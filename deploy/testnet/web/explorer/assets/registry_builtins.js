// The registry's built-in table, separated from the page shell so its version gate can run under node:test.

import { el, table, panel, accountLink } from "./ui.js";
import { builtinPrograms } from "./lez040.js";

export function builtinPanel(rpc) {
  // rc3's gateway cannot answer the version probe: show its old table immediately, not after the 403 round trip.
  const note = el("p", { class: "muted small" }, "Programs every LEZ v0.4 zone carries; their account ids are fixed by name (SHA-256 of a prefix and the name).");
  const box = panel(el("h2", {}, "Built into LEZ"), note);
  const list = el("div");
  const draw = (version) => {
    note.textContent = version === "v0.4.0" || version === "v0.4.1"
      ? "Programs every LEZ v0.4.0 zone carries: the system programs are accounts of system_upgrader, derived from each name (LEZ #946); v0.4.0 has no cross-zone programs (LEZ #1147; v0.4.1 keeps this table)."
      : "Programs every LEZ v0.4 zone carries; their account ids are fixed by name (SHA-256 of a prefix and the name).";
    list.replaceChildren(table(["Program", "Account", "What it does"], builtinPrograms(version)
      .map(([name, id, what]) => [el("strong", {}, name), accountLink(id), el("span", { class: "wrap small" }, what)])));
  };
  draw("v0.4.0-rc3");
  box.append(list);
  rpc.lezVersion().catch(() => "v0.4.0-rc3").then((version) => {
    if (version === "v0.4.0" || version === "v0.4.1") draw(version); // v0.4.1's table is v0.4.0's
  });
  const circuit = el("p", { class: "small muted" }, "privacy-preserving circuit: …");
  box.append(circuit);
  rpc.programIds().then((ids) => {
    const c = ids.privacy_preserving_circuit;
    circuit.replaceChildren("Privacy-preserving circuit image id (getProgramIds): ", el("span", { class: "mono" }, c ? `0x${c}` : "not reported"));
  }).catch(() => circuit.replaceChildren("getProgramIds did not answer"));
  return box;
}
