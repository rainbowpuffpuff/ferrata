# freezes2: shared settings, sourced by the scripts in bin/. No key material here: key files are named by path only.
W=${W:?W: the workspace}; O="$W/out/freezes2"; RAW="$O/raw"; RUN="$O/run"
export TMPDIR="$W/tmp/freezes2"
WT=$V/wt-freezes2
LEZ_RPC=https://testnet.lez.logos.co
RPC=https://ethereum-sepolia-rpc.publicnode.com
RPC2=https://rpc.sepolia.ethpandaops.io
VA=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112; VAULT_BLOCK=12365517
BRIDGE_HEX=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531   # 4673TYrr.. (run-022's bridge program)
ZONE_ID=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb
BRIDGE_BIN=$W/out/builder/programs/ferrata_bridge.bin
RPUB0=0x475363e317ed98cd0190d29ca5f02168fbd3dc9803ca30d070e54f21196b0280     # the recipient's public /0
RPUB0_B58=5oRhSXNLqEZsdH61LHHrWdV5H4fQrcfGkqa8jgXANbno
BURN2=0xF85F6B96b760c214d09977D0d88DCBd1d8df2e75                               # run-022's burn2 (B2's recipient)
now() { date -u +%FT%TZ; }
