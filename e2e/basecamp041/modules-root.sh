#!/usr/bin/env bash
# The --modules-dir root of the RFP-022 U.1/U.2 run (e2e/basecamp041/README.md): every .lgx of the LGX_DIRs installed by
# Basecamp's own package manager, lgpm from logos-basecamp-dev's closure, as Basecamp's dev command installs a
# --dep-package (modules/ferrata_bridge_ui/scripts/basecamp-build.sh step 3).
#
#   e2e/basecamp041/modules-root.sh BASECAMP_DEV OUT LGX_DIR...
#
# BASECAMP_DEV: `nix build github:logos-co/logos-basecamp/<rev>#dev`'s output. OUT/modules, OUT/plugins: the root;
# OUT/VERSIONS: lgpm's path, each package's SHA-256, what was installed.
set -euo pipefail
BC="$(readlink -f "${1:?usage: modules-root.sh BASECAMP_DEV OUT LGX_DIR...}")"; OUT="${2:?OUT}"; shift 2
LGPM=""
for p in $(nix-store -qR "$BC"); do if [ -x "$p/bin/lgpm" ]; then LGPM="$p/bin/lgpm"; fi; done
[ -n "$LGPM" ] || { echo "no lgpm in $BC's closure" >&2; exit 1; }
rm -rf "$OUT"; mkdir -p "$OUT/modules" "$OUT/plugins"
for d in "$@"; do
  for f in "$d"/*.lgx; do
    echo "+ lgpm install $(basename "$f")"
    "$LGPM" --modules-dir "$OUT/modules" --ui-plugins-dir "$OUT/plugins" install --file "$f"
  done
done
{
  echo "lgpm: $LGPM"
  for d in "$@"; do sha256sum "$d"/*.lgx; done
  echo "modules: $(ls "$OUT/modules" | tr '\n' ' ')"
  echo "plugins: $(ls "$OUT/plugins" | tr '\n' ' ')"
} > "$OUT/VERSIONS"
cat "$OUT/VERSIONS"
