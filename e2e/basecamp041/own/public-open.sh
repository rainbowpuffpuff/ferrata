#!/usr/bin/env bash
# Acceptance D (README.md here): one headless Logos Basecamp with ferrata_bridge_module and the mini-app only, opened
# at the public LEZ testnet's bare RPC address with a new throwaway phrase; read only (public-open.mjs).
#
#   e2e/basecamp041/own/public-open.sh BASECAMP_DEV UI_INSTALL MODULE_LGX_DIR OUT
#
# BASECAMP_DEV: logos-basecamp-dev (its #dev package); UI_INSTALL: modules/ferrata_bridge_ui's `nix build .#install`;
# MODULE_LGX_DIR: the module's package (e2e/lezcore041/build-module.sh). OUT: records (events.jsonl, shots/, JSON).
# At the end the view's registry is compared with the tokens' LEZ accounts, read and decoded by other code
# (registry-check.py; OUT/registry-check.json).
#   BC041_LEZ_RPC (https://testnet.lez.logos.co), BC041_INSPECTOR_PORT (37712), BC041_SOCKETS (a short directory)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BC="$(realpath -e "${1:?BASECAMP_DEV}")"; UI="$(realpath -e "${2:?UI_INSTALL}")"; LGX="$(realpath -e "${3:?MODULE_LGX_DIR}")"
OUT="$(realpath -m "${4:?OUT}")"
PORT="${BC041_INSPECTOR_PORT:-37712}"; LT="${BC041_SOCKETS:?a short directory for the sockets of Basecamp}"
! ss -ltn | awk '{print $4}' | grep -q -E "[:.]$PORT\$" || { echo "public-open: port $PORT is in use" >&2; exit 1; }
mkdir -p "$OUT" "$LT"
ROOT="$OUT/modules-root"
bash "$HERE/../modules-root.sh" "$BC" "$ROOT" "$LGX" > "$OUT/modules-root.log" 2>&1
HOME_D="$OUT/home"
echo "[public-open $(date -u +%T)] Basecamp against ${BC041_LEZ_RPC:-https://testnet.lez.logos.co} (inspector port $PORT)"
# The test framework waits 15 s for Basecamp to open its inspector; a busy machine may need more: started again then.
for try in 1 2 3 4 5 6; do
rc=0; rm -rf "$HOME_D"; mkdir -p "$HOME_D"
( cd "$HERE" && env -u RISC0_DEV_MODE -u FERRATA_DEPLOYMENT TMPDIR="$LT" HOME="$HOME_D" QML_INSPECTOR_PORT="$PORT" \
    LOGOS_TEST_TIMEOUT="${BC041_TEST_TIMEOUT:-3600}" BASECAMP_OUT="$OUT" BC041_LEZ_RPC="${BC041_LEZ_RPC:-https://testnet.lez.logos.co}" \
    "$BC/bin/logos-basecamp-dev" --module "$UI" --modules-dir "$ROOT" --width 1440 --height 1300 --test "$HERE/public-open.mjs" ) \
  > "$OUT/basecamp-run.log" 2>&1 || rc=$?
grep -q '^Inspector not available' "$OUT/basecamp-run.log" || break
echo "[public-open $(date -u +%T)] Basecamp was not up within the test framework's 15 s (start $try)"; sleep 5
done
echo "[public-open $(date -u +%T)] exit $rc: $(grep -E '[0-9]+ passed, [0-9]+ failed' "$OUT/basecamp-run.log" | tr '\n' ' ')"
[ "$rc" -eq 0 ] || exit "$rc"
python3 -I "$HERE/registry-check.py" "$OUT/registry.json" "$OUT/registry-check.json" --lez "${BC041_LEZ_RPC:-https://testnet.lez.logos.co}"
