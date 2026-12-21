#!/usr/bin/env bash
# The run's own gas-drop relayer (RFP-022 U.5, Priv.7) for the public LEZ testnet, which publishes none (its
# /relayer/gas-drop answers 405, "POST is required": the `ferrata` tool's default then stops a private claim until it
# is given --no-gas-drop or a relayer). `ferrata-relayer --gas-drops-only` runs on this PC; the user's claim hands it
# the job through a directory (`--gas-drop-inbox DIR --relayer ACCOUNT`), so no gateway is needed. The relayer has
# no Ethereum key and sends nothing to Ethereum: it reads the vault's deposits, and on LEZ it sends one private
# transfer per deposit, a sealed credit to the claim's one-time account, from its private account /0.
#
#   gasdrop.sh init            a fresh LEZ seed for the relayer under $GASDROP_KEYS (700; seed.txt and lez.pass 600,
#                              never printed); prints its public account /0 and its typed initial key (public values,
#                              also written to $GASDROP_HOME/relayer.json)
#   gasdrop.sh fund AMOUNT     after native LEZ reached that public account /0 (ferrata-day1 transfer --to-pk ...):
#                              AMOUNT of it to the drop account, private /0, proven here (seqnet-fund --private-only)
#   gasdrop.sh run             the relayer, in the foreground (start it in tmux); its JSON lines on stdout
#   gasdrop.sh status          its public /0 and private /0 balances, the inbox, the drop book
#   gasdrop.sh user-flags      the flags a private claim passes to use it (a burn or a transfer after the claim needs
#                              none: they pay from what the drop left)
#
# Settings (environment):
#   FERRATA_SEQUENCER          the LEZ sequencer (default the public testnet, https://testnet.lez.logos.co); one not
#                              on this machine needs FERRATA_TESTNET_SEND=yes for `fund` (the only command that sends)
#   FERRATA_ETH_RPC, FERRATA_VAULT, FERRATA_FROM_BLOCK, FERRATA_BRIDGE_ACCOUNT    as the `ferrata` tool takes them
#   GASDROP_KEYS               default ~/ferrata-testnet041/keys/gasdrop
#   GASDROP_HOME               default ~/ferrata-testnet041/gasdrop (inbox/, state/, lez/: its LEZ wallet)
#   GASDROP_BIN                the directory holding ferrata, ferrata-relayer and seqnet-fund (LEZ v0.4.1 builds)
#   GASDROP_GUEST              the gas-drop guest, gasdrop_31 (image id 0xce3ad533...8125, which `ferrata` pins;
#                              docs/image-ids.md); default ~/ferrata-v041/stage041/art/gasdrop.bin
#   GASDROP_AMOUNT             native LEZ per drop (default 50000000: a claim's, a transfer's and a burn's fees at
#                              the testnet's fee reserve of up to 10.4 M each, with room)
#   GASDROP_DROP_WAIT          seconds a credit may stay unapplied before it is sent again (default 2400: the testnet
#                              makes about one block a minute, with gaps of up to about 30 min; each resend is a new
#                              proof, and LEZ applies at most one credit per drop)
#   GASDROP_POLL               seconds between the relayer's rounds (default 60: each round with a job reads the
#                              zone's whole history, about one request per 100 blocks)
set -euo pipefail
: "${FERRATA_HOME:=$(getent passwd "$(id -un)" | cut -d: -f6)}"   # the real home (env.sh points HOME elsewhere)
W=$FERRATA_HOME/ferrata-testnet041
KEYS="${GASDROP_KEYS:-$W/keys/gasdrop}"
HOME_D="${GASDROP_HOME:-$W/gasdrop}"
BIN="${GASDROP_BIN:?GASDROP_BIN: the directory holding ferrata, ferrata-relayer and seqnet-fund}"
GUEST="${GASDROP_GUEST:-$FERRATA_HOME/ferrata-v041/stage041/art/gasdrop.bin}"
SEQ="${FERRATA_SEQUENCER:-https://testnet.lez.logos.co}"
AMOUNT_PER_DROP="${GASDROP_AMOUNT:-50000000}"
GUEST_ID=0xce3ad533d2c72b38c9779f1c692dd784e3fd754612808696e1362da49c7f8125
GUEST_SHA=b0a7dab9e24547e3e234e700c64335cb217810e34cbb08d930914b2f72c84395
die() { echo "gasdrop.sh: $*" >&2; exit 1; }
local_seq() { case "$SEQ" in http://127.0.0.1:*|http://localhost:*|http://\[::1\]:*) return 0 ;; *) return 1 ;; esac; }
guest_ok() {
  [ "$(sha256sum "$GUEST" | cut -d' ' -f1)" = "$GUEST_SHA" ] || die "$GUEST is not gasdrop_31 (sha256 $GUEST_SHA, docs/image-ids.md)"
}
# The relayer's public account /0 as `ferrata keys` prints it: "  /0  <id>  initial key <66 hex>" (v0.4.0 and later).
relayer_line() { "$BIN/ferrata" --seed "$KEYS/seed.txt" keys --accounts 1 2>/dev/null | awk 'f == 0 && /public accounts/ {getline; print; f = 1}'; }
relayer_public() {
  local rl; rl="$(relayer_line | awk '{print $2}')"
  [[ "$rl" =~ ^0x[0-9a-f]{64}$ ]] || die "the relayer's public account could not be read (ferrata keys gave '${rl:-nothing}')"
  printf '%s\n' "$rl"
}

case "${1:-}" in
init)
  [ ! -e "$KEYS/seed.txt" ] || die "$KEYS/seed.txt exists: refusing to replace the relayer's seed"
  command -v cast > /dev/null || die "no cast (Foundry) on PATH"
  ( umask 077; mkdir -p "$KEYS"; chmod 700 "$KEYS"
    # awk reads to the end (one that exits early could make cast write into a closed pipe, which pipefail fails)
    cast wallet new-mnemonic --words 12 | awk 'f == 0 && /^Phrase:/ {getline; print; f = 1}' > "$KEYS/seed.txt"
    head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$KEYS/lez.pass" )
  [ "$(wc -w < "$KEYS/seed.txt")" = 12 ] || { rm -f "$KEYS/seed.txt" "$KEYS/lez.pass"; die "no mnemonic from cast"; }
  chmod 600 "$KEYS/seed.txt" "$KEYS/lez.pass"
  mkdir -p "$HOME_D/inbox" "$HOME_D/state" "$HOME_D/lez"; chmod 700 "$HOME_D" "$HOME_D/state" "$HOME_D/lez"
  RL="$(relayer_public)"
  RLK="$(relayer_line | awk '$3 == "initial" && $4 == "key" {print $5}')"
  [[ "$RLK" =~ ^00[0-9a-f]{64}$ ]] || die "the relayer's typed initial key could not be read"
  printf '{"relayer_public_0": "%s", "initial_key": "%s", "guest": "%s", "amount_per_drop": "%s"}\n' \
    "$RL" "$RLK" "$GUEST_ID" "$AMOUNT_PER_DROP" > "$HOME_D/relayer.json"
  echo "relayer LEZ public account /0: $RL"
  echo "its typed initial key: $RLK (a first transfer to it names it: ferrata-day1 transfer --to-pk)"
  ;;
fund)
  AMOUNT="${2:?usage: $0 fund AMOUNT}"
  local_seq || [ "${FERRATA_TESTNET_SEND:-}" = yes ] || die "$SEQ is not on this machine: set FERRATA_TESTNET_SEND=yes to send to it"
  "$BIN/seqnet-fund" --private-only --sequencer "$SEQ" --seed "$KEYS/seed.txt" --lez-wallet "$HOME_D/lez" \
    --lez-password-file "$KEYS/lez.pass" --private-amount "$AMOUNT" | tee -a "$HOME_D/fund.jsonl"
  ;;
run)
  guest_ok
  : "${FERRATA_ETH_RPC:?}" "${FERRATA_VAULT:?}" "${FERRATA_FROM_BLOCK:?}" "${FERRATA_BRIDGE_ACCOUNT:?}"
  [ -z "${RISC0_DEV_MODE:-}" ] || die "RISC0_DEV_MODE is set: a fake receipt would be paid a real drop"
  RL="$(relayer_public)"
  exec "$BIN/ferrata-relayer" --gas-drops-only --eth-rpc "$FERRATA_ETH_RPC" --vault "$FERRATA_VAULT" --chain-id 11155111 \
    --from-block "$FERRATA_FROM_BLOCK" --state "$HOME_D/state" --sequencer "$SEQ" --seed "$KEYS/seed.txt" \
    --lez-wallet "$HOME_D/lez" --lez-password-file "$KEYS/lez.pass" --lez-account "$RL" \
    --bridge-account "$FERRATA_BRIDGE_ACCOUNT" --gasdrop-image-id "$GUEST_ID" --drop-amount "$AMOUNT_PER_DROP" \
    --drop-wait "${GASDROP_DROP_WAIT:-2400}" run --inbox "$HOME_D/inbox" --poll-secs "${GASDROP_POLL:-60}"
  ;;
status)
  "$BIN/seqnet-fund" --balances --sequencer "$SEQ" --seed "$KEYS/seed.txt" --lez-wallet "$HOME_D/lez" \
    --lez-password-file "$KEYS/lez.pass" | grep '^{' | tail -n 1
  ls -la "$HOME_D/inbox"; cat "$HOME_D/state/drops.json" 2>/dev/null || echo "(no drop book yet)"
  ;;
user-flags)
  guest_ok
  echo "--gas-drop-inbox $HOME_D/inbox --relayer $(relayer_public) --gas-drop-elf $GUEST --gas-drop-wait 3600"
  ;;
*) sed -n '2,40p' "$0"; exit 2 ;;
esac
