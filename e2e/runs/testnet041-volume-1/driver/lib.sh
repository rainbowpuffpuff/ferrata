# volume (wave 6): 18 more round trips on the public LEZ testnet (v0.4.1) and Sepolia. Sourced by every script: the
# paths, the environment, `step NAME CMD...` (appends the command and everything it prints to raw/steps/NAME.log and
# one line to raw/steps.tsv), `rstep` (a step made again only on an endpoint's transient refusal before anything was
# sent) and `slot` (at most two proving commands at a time, 6 threads each: the lane's 12 cores; one proof alone
# keeps only about 6 cores busy on average, so two at once use the cap better).
# No secret is ever an argument: keys are named by file only. Copied from out/run022/bin/lib.sh and changed.
. $V/env.sh                  # foundry, RISC0_SERVER_PATH (r0vm 3.1.0)
export RISC0_SERVER_PATH=$W/tmp/r0vm-auto/r0vm   # 16:06Z: the GPU launcher (READ-gpu-for-claims-and-burns.md): the CUDA r0vm 3.1.0 when the GPU is free, else the CPU r0vm
W=$W
V=$V
WT=$V/wt-testnet041-volume
O=$W/out/volume
S=$O/state
P=$W/out/run022/params                          # run022's vault and bridge parameters (read only)
BIN=$W/tmp/volume/bin                           # copies of run022's binaries: ferrata at 1f59cb56 (raw/bin.sha256)
BRIDGE_BIN=$W/out/builder/programs/ferrata_bridge.bin
URL=https://testnet.lez.logos.co
# Sepolia: publicnode now answers eth_getLogs over the vault's range with 4444 "pruned history unavailable" (22 Dec
# 11:16Z), so ethpandaops and onfinality (both in scripts/fetch-sepolia-gloas.py's EXECUTION list) serve the reads;
# rstep alternates between them on a transient refusal (ethpandaops answers bursts with 429).
ETH_RPCS=(https://rpc.sepolia.ethpandaops.io https://eth-sepolia.api.onfinality.io/public)
SEPOLIA_RPC=${ETH_RPCS[0]}
K=$W/keys/sepolia
LK=$W/keys/rfp022
VAULT=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112
TUSD=0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F
ZONE=52a0e23142834d7fd34215a14622015982d3c0b2e5c0252a74addf9bb6671bcb
BRIDGE_HEX=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531
VAULT_BLOCK=12365517
export TMPDIR=$W/tmp/volume
export CARGO_BUILD_JOBS=6 RAYON_NUM_THREADS=6 NIX_CONFIG="cores = 6"   # two proving slots x 6 threads = the lane's 12 cores
export FERRATA_SEQUENCER_REMOTE=$URL
export FERRATA_DAY1_MAX_FEE_CAP=100000000     # the stop rule: no LEZ transaction above 100,000,000
export FERRATA_RPC_PACE_MS=${FERRATA_RPC_PACE_MS:-1000}   # 1 call a second a process; at most 2 such processes at once
export FERRATA_ETH_RPC=$SEPOLIA_RPC FERRATA_CHAIN_ID=11155111 FERRATA_VAULT=$VAULT FERRATA_FROM_BLOCK=$VAULT_BLOCK \
  FERRATA_SEQUENCER=$URL FERRATA_BRIDGE_ACCOUNT=$BRIDGE_HEX FERRATA_ZONE_ID=$ZONE
unset RISC0_DEV_MODE
mkdir -p "$O/raw/steps" "$S" "$TMPDIR"

# The wallets (the owner's test accounts; the 18 deposits of out/trips name their private /0 accounts):
#   U = lane A: run022's user; private /0 holds the earlier claims' ETH and TUSD, and 9 new deposits (5 ETH, 4 TUSD).
#   R = lane B: run022's recipient; public /0 holds 0.001 ETH and native LEZ; 9 new deposits (4 ETH, 5 TUSD).
U=$W/keys/run022-user; R=$W/keys/run022-recipient
wflags() { local d; case "$1" in U) d=$U ;; R) d=$R ;; *) return 1 ;; esac
  echo "--seed $d/seed.txt --lez-wallet $d/lez-wallet --lez-password-file $d/lez.pass"; }
BK=$W/keys/volume-burn                           # 18 fresh Sepolia recipients, one per burn (keystores)
fer() { nice -n 5 "$BIN/ferrata" "$@"; }

step() { # step NAME CMD...
  local name="$1"; shift
  local log="$O/raw/steps/$name.log" t0 rc
  t0=$(date -u +%FT%TZ)
  { echo "## $t0 $name"; printf '$'; printf ' %q' "$@"; echo; } >> "$log"
  "$@" >> "$log" 2>&1
  rc=$?
  echo "## exit $rc at $(date -u +%FT%TZ)" >> "$log"
  printf '%s\t%s\t%s\t%s\n' "$t0" "$(date -u +%FT%TZ)" "$name" "$rc" >> "$O/raw/steps.tsv"
  return $rc
}

# An endpoint's transient refusals (run022): a rate limit; publicnode's backends a block apart; a reset connection.
TRANSIENT='pruned history|HTTP error 429|rate-limit|too many requests|beyond current head|header not found|unknown block|block not found|error sending request|connection reset|operation timed out|502 Bad Gateway|503 Service|504 Gateway'
rstep() { # rstep NAME CMD...: `step`, made again (up to 5 times, 30 s apart) only while it fails on a transient refusal
  #          before anything was sent (no "sent:", "approved:" or "transaction 0x... sent" line in that try)
  local name="$1" i n tail_ first=${ETH_FIRST:-0}; shift
  for i in 1 2 3 4 5; do
    n=$(cat "$O/raw/steps/$name.log" 2>/dev/null | wc -l)
    export FERRATA_ETH_RPC=${ETH_RPCS[$(( (first + i - 1) % 2 ))]}
    step "$name" "$@" && return 0
    tail_="$(tail -n +$((n + 1)) "$O/raw/steps/$name.log")"
    echo "$tail_" | grep -q -E '^(sent|gas drop|approved): |^transaction 0x[0-9a-f]{64} sent' && return 1
    echo "$tail_" | grep -q -i -E "$TRANSIENT" || return 1
    echo "$(date -u +%FT%TZ) $name: transient refusal before sending (attempt $i): $(echo "$tail_" | grep -i -m1 -E "$TRANSIENT" | cut -c1-160)" >> "$O/raw/retries.log"
    sleep 30
  done
  return 1
}

slot() { # slot CMD...: CMD while holding the lane's proving cores (flock on two slot files, 6 threads each): both
  # slots and 12 threads when both are free (the other wallet idle), else one slot and 6 threads; never more than 12
  local a b rc
  while :; do
    exec {a}> "$S/slot-1.lock"; exec {b}> "$S/slot-2.lock"
    if flock -n "$a"; then
      if flock -n "$b"; then
        echo "$(date -u +%FT%TZ) slot: both slots, 12 threads" >> "$O/raw/slots.log"
        RAYON_NUM_THREADS=12 CARGO_BUILD_JOBS=12 NIX_CONFIG="cores = 12" "$@"; rc=$?
      else
        echo "$(date -u +%FT%TZ) slot: slot 1, 6 threads" >> "$O/raw/slots.log"
        RAYON_NUM_THREADS=6 CARGO_BUILD_JOBS=6 NIX_CONFIG="cores = 6" "$@"; rc=$?
      fi
      flock -u "$a"; flock -u "$b" 2>/dev/null; exec {a}>&- {b}>&-
      return $rc
    elif flock -n "$b"; then
      echo "$(date -u +%FT%TZ) slot: slot 2, 6 threads" >> "$O/raw/slots.log"
      RAYON_NUM_THREADS=6 CARGO_BUILD_JOBS=6 NIX_CONFIG="cores = 6" "$@"; rc=$?
      flock -u "$b"; exec {a}>&- {b}>&-
      return $rc
    fi
    exec {a}>&- {b}>&-
    sleep 5
  done
}

rpcgate() { # rpcgate CMD...: CMD started while holding the lane's RPC lock for its first RPCGATE_S seconds (75): a
  # ferrata command's wallet sync and unpaced history read (~45 getBlockRange calls in ~50 s, ~1 request/s) never
  # overlap another's, so the lane stays at <= 2 requests/s with the queues' 20 s inclusion polls
  local fd pid rc i
  exec {fd}> "$S/rpc.lock"
  flock "$fd"
  "$@" & pid=$!
  for i in $(seq 1 "${RPCGATE_S:-75}"); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  flock -u "$fd"; exec {fd}>&-
  wait "$pid"; rc=$?
  return $rc
}

lezwait() { # lezwait NAME FROM-STEP: the hash after "sent: " in raw/steps/FROM-STEP.log, waited for (a read every 30 s)
  local h; h="$(grep -o -E 'sent: [0-9a-fA-Fx]+' "$O/raw/steps/$2.log" | tail -n 1 | awk '{print $2}')"
  [ -n "$h" ] || { echo "no 'sent:' line in raw/steps/$2.log"; return 1; }
  step "$1" python3 -I $O/bin/recheck.py wait $URL "$h" 3600
}
