# The run's environment

- started 2026-12-23T13:05:48Z, finished 2026-12-23T14:03:06Z (UTC); exit status of the phases: 0
- phases: hook
- LEZ: v0.4.1, commit 347821138182b9daf09b5a8472ef003d959f51b2, source tree unmodified
- sequencer: sequencer_service_standalone, sha256 6342050f7afe284abc5c6195b900a1e12732e7bc70e3bf7d9465432897d59343, built with 
- Bedrock: none; the sequencer's mock Bedrock actor (LEZ's `standalone` feature)
- sequencer configuration: LEZ's lez/sequencer/service/networks/local.json with the changes of config/sequencer_config.diff
- RISC0_* variables in the sequencer's environment: RISC0_HOME=<risc0-home> RISC0_SERVER_PATH=<risc0-home>/extensions/v3.1.0-cargo-risczero-x86_64-unknown-linux-gnu/r0vm 
- head rewinds in the sequencer's log: 0; inscriptions it gave up on: 0
- driver: live-driver, built from lez/live/driver at b19eff3f219e3070d36f3aaafdbc6fa3cf812262 (uncommitted paths: 1)
- r0vm: risc0-r0vm 3.1.0
- guest binaries: program sha256 40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4, scripted sha256 23e910c6d450daed22b23559fcc2cd404837a8b39da85ed1556e181995ae5679
- machine: 20 CPUs visible, Intel(R) Core(TM) Ultra 7 265KF, 126 GiB, Linux 7.3.4-300.fc45.x86_64
- ports: sequencer RPC 127.0.0.1:13440, metrics 127.0.0.1:13490, Bedrock API 127.0.0.1:13480
- last block: 1145; blocks the sequencer published to Bedrock: 0; its last channel update: 
