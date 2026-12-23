# `beacon_api_module.verify_checkpoint` inside a headless Logos Core, live (22 December 2026)

RFP-021 F.9. Logos's own `beacon_api_module` at upstream's newest commit (`5914fdbb`, 0.2.1) with our patch, built by the
module's own flake into its `.lgx`, installed and loaded in a headless Logos Core and called with `logosctl`. Made by
[`in-logos-core.sh`](../../in-logos-core.sh) on 22 December, 21:46Z. Reads only. The root is the checkpoint our instance on
LEZ's public testnet was initialised from (EVIDENCE row 334).

| Call | Verdict | What the providers said |
|---|---|---|
| the instance's checkpoint, four providers | `ok`, 3 counted of 3 needed | Lodestar, publicnode and ethPandaOps (https) agree at slot 11,824,448; Nimbus (plain http) agrees and is not counted |
| the same with the module's two built-in providers | `failed`, 1 of 3 | the module alone cannot reach the quorum: a caller adds providers first (`add_provider`) |
| the root with its last digit changed | `failed`, 0 of 3 | all four disagree: no such block |
| the root under mainnet's `genesis_validators_root` | `failed`, 0 of 3 | all four disagree: another chain |

`ok: true` in a reply says that the call was answered, as in the module's other replies; only `verdict` says whether the
checkpoint passed.

Files: `calls.jsonl` (every call with its arguments and whole reply), `summary.json` (the four checks), `log.txt` (the
commits, the patch's and the `.lgx`'s SHA-256), `modules-loaded.json`, `patch-stat.txt`.

Not shown: the method in a release of Logos's own (the pull request is not opened).
