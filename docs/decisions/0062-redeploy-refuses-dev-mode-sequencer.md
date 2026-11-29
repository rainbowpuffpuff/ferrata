# ADR 0062: Refuse a dev-mode sequencer in the v0.4.0 redeploy

- **Date:** 28 November 2026
- **Status:** accepted; launcher and runbook guards written; the v0.4.0 redeploy has not run
- **Requirements:** RFP-021 S.1; RFP-022 Sec.2, Sec.6, S.1

## Context

This record was written on 28 and 29 November 2026 from the commits, after the fact. Commit `4f9d4def` added the
runbook's refusal, `e5508499` made it stop the command, and `51807e7e` made it read the `sequencer_service` process's
own environment and the unit's `Environment=` lines.

RISC Zero's verifier accepts fake receipts in dev mode. LEZ v0.4.0 does not compile the `disable-dev-mode` feature, so
a sequencer started with `RISC0_DEV_MODE` can accept a private transaction nobody proved. Ferrata's unit and launcher
already remove that variable, but configuration inspection alone does not verify the environment of the actual child
process after deployment. The public redeploy needed a refusal at that point, not only good defaults.

## Options considered

1. Permit a dev-mode sequencer on the public test network. *Reconstructed for contrast*. It would match convenient CI
   fixtures but invalidate the receipt-verification premise of private bridge transactions.
2. Rely only on the unit's environment cleanup and its launch wrapper. *Recorded:*
   deploy/testnet/host/systemd/ferrata-sequencer.service unsets the variable (`UnsetEnvironment`), and
   deploy/testnet/host/bin/ferrata-sequencer-run removes it from the child's inherited environment (`launch`). These
   are useful guards, but do not independently inspect the running process or all unit, drop-in and env-file settings.
3. Keep those guards and make the redeploy inspect both persistent configuration and the running sequencer's own
   environment right after installation, refusing to continue on any dev-mode setting.

## Decision

The third. After installation, the runbook finds the `sequencer_service` process, not just its Python parent, reads
`/proc/$P/environ`, and rejects any `RISC0_DEV_MODE` entry there. It also rejects an `Environment=` setting in the
sequencer unit or its drop-ins and an assignment in the Ferrata env files. The unit's `UnsetEnvironment` directive
remains, and the launch wrapper continues to remove the variable explicitly.

This check belongs to the post-install start-up gate. The operator must not continue on failure; the step after it
stops caddy and the gateway again, and final public ingress waits for the later completion checks. The prohibition is
on a sequencer that verifies receipts in dev mode, not on dev-mode CI and test runs.

## Rationale and trade-offs

Checking the live child's environment tests what LEZ actually inherited, while checking persistent settings catches a
misconfiguration that could recur on restart. Retaining defense in the unit and launcher reduces the chance of reaching
that failure. Refusing deployment is stronger than documenting that the operator should remember to unset a variable,
and it comes before the programs are deployed (§3.6): an operator who stops there never deploys a Ferrata program
on such a sequencer.

The check does not come before ingress: `run install` has already started caddy and the gateway with its faucet when it
runs, and the runbook's next command, which stops them, is not part of the check, so a failing check leaves them
running until the operator stops them. This is an operational control, not a change to LEZ's verifier. It is a point-in-time shell check
in an owner runbook, not a continuously enforced monitor, and later host edits require renewed inspection. Most
importantly, the v0.4.0 redeploy and this runbook have not been executed, so the repository records a required
refusal and its static guards, not evidence that a public host currently satisfies them.

## Sources

- Commits `4f9d4def`, `e5508499` and `51807e7e`; docs/privacy/v0.4.0-review.md, "Security (what the privacy argument
  rests on)" (the fake-receipt risk, the missing compile-time guard and the deployment mitigation)
- deploy/testnet/host/systemd/ferrata-sequencer.service, `UnsetEnvironment` (the unit's environment guard and the
  Python launcher)
- deploy/testnet/host/bin/ferrata-sequencer-run, `launch` (dev mode removed from the actual child's environment)
- deploy/testnet/V040-REDEPLOY.md §3.5 (what `run install` starts, the process, unit, drop-in and env-file refusal,
  and the step that stops caddy and the gateway), §3.6 (the programs, deployed after it), §3.9 (the later ingress and
  public verification checks) and §6 (the unexecuted redeploy and the remaining rehearsal boundary)
