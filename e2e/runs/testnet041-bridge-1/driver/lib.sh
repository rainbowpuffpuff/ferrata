# run022: the RFP-022 run on the public LEZ testnet and Sepolia. Sourced by every step: the paths, the environment,
# and `step NAME CMD...`, which appends the command and everything it prints to raw/steps/NAME.log and one line
# (start, end, name, exit code) to raw/steps.tsv. No secret is ever an argument: keys are named by file only.
. $V/env.sh                  # foundry, RISC0_SERVER_PATH (r0vm 3.1.0: the follower executes programs)
W=$W
V=$V
WT=$V/wt-testnet041-sepolia
O=$W/out/run022
S=$O/state
P=$O/params
BIN=$W/tmp/run022/bin
BRIDGE_BIN=$W/out/builder/programs/ferrata_bridge.bin
URL=https://testnet.lez.logos.co
SEPOLIA_RPC=https://rpc.sepolia.ethpandaops.io
K=$W/keys/sepolia
LK=$W/keys/rfp022
VAULT=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112
TUSD=0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F
ZONE=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb
export TMPDIR=$W/tmp/run022
export CARGO_BUILD_JOBS=10 RAYON_NUM_THREADS=10 NIX_CONFIG="cores = 10"
export FERRATA_SEQUENCER_REMOTE=$URL          # ferrata-day1 reaches the public sequencer only with this
export FERRATA_DAY1_MAX_FEE_CAP=100000000     # the brief's stop rule: no LEZ transaction above 100,000,000
export FERRATA_RPC_PACE_MS=600                 # at most about 2 requests a second to the shared RPC
mkdir -p "$O/raw/steps" "$TMPDIR"

step() { # step NAME CMD...
  local name="$1"; shift
  local log="$O/raw/steps/$name.log" t0 rc
  t0=$(date -u +%FT%TZ)
  { echo "## $t0 $name"; printf '$'; printf ' %q' "$@"; echo; } >> "$log"
  "$@" > >(tee -a "$log") 2>&1
  rc=$?
  sleep 0.2
  echo "## exit $rc at $(date -u +%FT%TZ)" >> "$log"
  printf '%s\t%s\t%s\t%s\n' "$t0" "$(date -u +%FT%TZ)" "$name" "$rc" >> "$O/raw/steps.tsv"
  return $rc
}

# The `ferrata` settings (RUN-ORDER "Settings for every ferrata command"): the vault deployed by S3 at Sepolia block
# 12365517 (its deployment transaction 0xa3daff33..), the bridge program's header account 4673TYrr.. as 32-byte hex.
BRIDGE_HEX=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531
VAULT_BLOCK=12365517
U=$W/keys/run022-user
RC=$W/keys/run022-recipient
export FERRATA_ETH_RPC=$SEPOLIA_RPC FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VAULT FERRATA_FROM_BLOCK=$VAULT_BLOCK \
  FERRATA_SEQUENCER=$URL FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE
# the user (deposits, claims, the transfer, the private burn); the recipient (the public burn): --seed etc. per call
FU=(--seed $U/seed.txt --lez-wallet $U/lez-wallet --lez-password-file $U/lez.pass)
FR=(--seed $RC/seed.txt --lez-wallet $RC/lez-wallet --lez-password-file $RC/lez.pass)
fer() { nice -n 5 "$BIN/ferrata" "$@"; }
