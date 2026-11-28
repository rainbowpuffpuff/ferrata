# The run's environment

- started 2026-11-28T18:05:37Z, finished 2026-11-28T18:07:48Z (UTC); exit status of the phases: 0
- phases: hook
- LEZ: v0.4.0, commit a255b42c0fc80d1cb219454a3a1f5ec3b5d92115, source tree unmodified
- sequencer: sequencer_service_standalone, sha256 8dce25a8ad4d1ba9a442d6435981c6c332ca061dedde0aa78f1aecbbf729ef3c, built with 
- Bedrock: none; the sequencer's mock Bedrock actor (LEZ's `standalone` feature)
- sequencer configuration: LEZ's lez/sequencer/service/networks/local.json with the changes of config/sequencer_config.diff
- RISC0_* variables in the sequencer's environment: RISC0_HOME=<risc0-home> RISC0_SERVER_PATH=~/.cargo/bin/r0vm 
- head rewinds in the sequencer's log: 0; inscriptions it gave up on: 0
- driver: live-driver, built from lez/live/driver at ba98d4eef722c2e76da5a9c8eafa502f9454edbe (uncommitted paths: 86)
- r0vm: risc0-r0vm 3.1.0
- guest binaries: program sha256 66466e83abdfecfca097690b05c5e45eb8ed50bb4f9f5536ca8a02bd9550e761, scripted sha256 acf5aad4ea41d112a8025dcdbe4ddfd5aabc00e3b98141c2e843e5de935c35e1
- machine: 8 CPUs visible, AMD Ryzen 9 7940HS w/ Radeon 780M Graphics, 55 GiB, Linux 7.3.4-300.fc45.x86_64
- ports: sequencer RPC 127.0.0.1:3040, metrics 127.0.0.1:9000, Bedrock API 127.0.0.1:18080
- last block: 43; blocks the sequencer published to Bedrock: 0; its last channel update: 
