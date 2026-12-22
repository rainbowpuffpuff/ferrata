#!/usr/bin/env bash
# relprep-early2.sh: bin/relprep-early.sh again for the releases it could not prepare, with more patient retries:
# Sepolia's public RPCs (ethpandaops, onfinality) answered HTTP 429 on 22 Dec, so `ferrata release` gets 8 tries 60 s
# apart instead of 4 tries 30 s apart, and the step is run up to 3 times. Nothing is sent. Releases already prepared
# are skipped (their calldata exists), as are their early probes.
set -uo pipefail
H=$W/out/return2
export DRIVER_LIB=1
. "$H/run/driver-20261222T171525Z.sh" "$H/run/public.conf"
CUR=release-prep
rel_cli() { # as the driver's, with 8 tries 60 s apart
  local n=$1 what=$2 i d=$RUN/release ctr wal; shift 2
  ctr=$(burn_counter "$n") || { say "$n: no burn counter (RUN/recover/)"; return 1; }
  wal=$(bf "$n" lezWallet); wallet_free "$wal" || { say "$n: the wallet $wal stays busy"; return 1; }
  proxy_up || say "the LEZ read proxy is not answering; the CLI reads the RPC itself"
  for i in 1 2 3 4 5 6 7 8; do
    FERRATA_RELEASE_ROOT="$BURNROOT:$BURNCOUNT" ferrata $(w_args "$n") --json release --burn "$ctr" --relayer "$REL" "$@" \
      > "$d/$n.$what.json" 2> "$d/$n.$what.err" && return 0
    say "ferrata release ($n, $what), try $i of 8: $(head -c 170 "$d/$n.$what.json" | tr '\n' ' ')"
    [ $i = 4 ] && [ -n "${LEZ_READ:-}" ] && { say "$n: once more straight to the RPC (not through the proxy)"; local LEZ_READ=; }
    sleep 60
  done
  return 1
}
missing() { local n c=0; for n in $(burn_names); do [ -s "$RUN/release/$n.calldata" ] || c=$((c + 1)); done; echo $c; }
for pass in 1 2 3; do
  m=$(missing); [ "$m" = 0 ] && break
  say "early pass $pass (bin/relprep-early2.sh): $m releases not prepared yet; nothing is sent"
  s_release_prep
done
say "the early runs finished: $(missing) releases not prepared"
