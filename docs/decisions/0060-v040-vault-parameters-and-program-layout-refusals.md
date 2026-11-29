# ADR 0060: Pin a v0.4.0 vault to its own checkpoint pair and refuse crossed program layouts

- **Date:** 28 November 2026
- **Status:** accepted; template and refusals built and tested offline; the deployment step rehearsed with the v0.4.0 programs on a Sepolia fork without the refusals; owner redeploy not run
- **Requirements:** RFP-022 F.7, F.15, S.1

## Context

This record was written on 28 and 29 November 2026 from the commits, after the fact. Commit `79f46f64` added the
v0.4.0 template and refused a v0.4.0 program beside a release candidate's, `3c28ffec` gave each block layout its own
rule (A) and rule (B) pair, `224e5cac` required the bridge build and the checkpoint program to be one LEZ version's,
and `457d0000` handed Forge the validated program triple.

The v0.4.0 LEZ block layout requires new rule (A) and rule (B) checkpoint guests. Their RISC Zero 3.1 image ids differ
from both release-candidate pairs, while the RISC Zero 3.1 release guest is unchanged. A vault deployment needs all
three program ids and the new zone's configuration. Merely checking that each id is a recognized 3.1 program would
allow a rule (A) and rule (B) pair from different block layouts, or a v0.4.0 checkpoint beside a release candidate's
bridge configuration, that no zone can satisfy.

## Options considered

1. Accept any recognized RISC Zero 3.1 checkpoint and release ids independently. *Reconstructed for contrast*. This
   avoids a layout registry, but permits a syntactically valid vault whose programs cannot read one another's chain.
2. Supply a v0.4.0 template but leave pairing to the operator's manual review. *Reconstructed for contrast*. The
   defaults help, yet a later edit can cross two valid layouts without making the deployment tool reject it.
3. Also map each release candidate's bridge build to the block layout its zone runs. *Recorded:* declined in commit
   `f908c0e9`; vault/script/deploy_core.py, the comment on `LEZ040_BRIDGES`: the rc1-built bridge ran on rc3 zones, so
   among the release candidates the bridge build does not tell the layout.
4. Add a v0.4.0 parameter template, define each layout's rule (A)/(B) pair, and validate both that pair and the bridge
   configuration's LEZ version before any transaction is sent.

## Decision

The fourth. The template pins rule (B) `checkpoint_b_lez040` to
`0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f`, rule (A) `checkpoint_lez040` to
`0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53`, and unchanged `release_31` to
`0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd`. Rule (A) is recorded although unused under
rule (B).

The operator fills `lezConfig`, its `lezConfigId`, `genesisState`, `nMin` and `tMin` from the v0.4.0 zone. The deployer
recomputes the configuration id and requires Sepolia's chain id and the predicted vault address in it. It accepts only
one layout's rule (A)/(B) pair with the exact release id, requires a v0.4.0 bridge image exactly when rule (B) is the
v0.4.0 guest (and a recorded bridge build at all), and gives Forge a frozen copy of the whole parameter set it validated, refusing a later change to it. All six crossed pairs of the
three recognized layouts are rejected in tests before a send.

## Rationale and trade-offs

The checks fail before funding a vault that no corresponding zone could finalize. They bind the immutable proof
programs to the chain layout and to the reciprocal bridge configuration, while keeping the unchanged release guest
rather than manufacturing a new id. The template supplies exact values, and the validated-triple handoff closes the
gap between checking the programs and deploying them.

A new checkpoint layout now requires an explicit registry and template update; the allowlist does not infer
compatibility from a RISC Zero version alone. Among release candidates, the bridge image cannot distinguish rc1 from
rc3, so the operator must still match their rule (B) program to the zone's node. A v0.4.0 zone also needs a new vault
and configuration, not reuse of rc3's state. The refusals are tested offline and on a local anvil with Sepolia's chain
id; the Sepolia fork rehearsal of the deployment step with the v0.4.0 programs ran `deploy.sh` without them (its
parameters carry no `lezConfig`), and the owner's Sepolia redeploy remains unexecuted.

## Sources

- Commits `79f46f64`, `3c28ffec`, `224e5cac`, `f908c0e9` and `457d0000`; docs/port-v0.4.0.md, row C19, "a v0.4.0
  bridge needs a new vault" (why the v0.4.0 checkpoint parser requires new
  checkpoint programs and a new vault, and its recorded proof path)
- vault/script/params/sepolia-v040.template.json (the three ids and the zone-derived deployment parameters)
- vault/script/deploy_core.py, `IDS_31`, `LAYOUTS_31` and `LEZ040_BRIDGES` (the exact ids, the layout registry and the
  release candidates' limit), `programs`, `validate_programs` and `forge_params` (the pair validation and the validated
  triple handed to Forge), and `check` (configuration id, vault, chain and bridge-version refusals before deployment)
- scripts/test_deploy_sepolia.py, `ProgramPairsTest` and the refusals "LEZ v0.4.0's programs go together" and "are not
  the same LEZ version's" (all crossed layouts and mixed LEZ versions refused)
- vault/results/fork-rehearsal-v040/README.md, "those checks did not run here" (the deployment step rehearsed on a fork)
- deploy/testnet/V040-REDEPLOY.md §3.7 (the owner procedure, the unchanged release id and the unexecuted redeploy)
