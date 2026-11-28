#!/bin/bash
# Proves that deploy/compose.local.yaml works: builds the image, starts the dashboard and `checky watch` on an org
# of the two example repositories of the tests (shop, and storefront which uses it), and checks that the org file
# links them and that a new commit reaches the repo page and the org page. CI runs it.
# From the repository root: deploy/smoke.sh
set -euo pipefail

data="$(mktemp -d)"
# CHECKY_WATCH is split into words by compose, so it can name an org instead of repos
export CHECKY_DATA="$data" CHECKY_WATCH="--org /data/acme.yaml" CHECKY_LLM_MODE=fake CHECKY_INTERVAL=2 CHECKY_PORT=3917
compose=(docker compose -f deploy/compose.local.yaml)
trap '"${compose[@]}" logs --tail 40 watch || true; "${compose[@]}" down --volumes >/dev/null 2>&1 || true; rm -rf "$data" 2>/dev/null || true' EXIT

uv run python - "$data" <<'PY'
import sys
from pathlib import Path

import yaml

sys.path.insert(0, "tests")
from fixtures.build_fixture import build_fixture, build_storefront, fixture_config_dict, storefront_config_dict

data = Path(sys.argv[1])
build_fixture(data / "repos")
build_storefront(data / "repos")
config = fixture_config_dict(Path("/data/repos/shop"), Path("/data/repos/github-cache"))
(data / "shop.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
config = storefront_config_dict(Path("/data/repos/storefront"), Path("/data/repos/storefront-cache"))
(data / "storefront.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
org = {"name": "acme", "display_name": "Acme", "repos": ["/data/shop.yaml", "/data/storefront.yaml"]}
(data / "acme.yaml").write_text(yaml.safe_dump(org), encoding="utf-8")
PY
chmod -R a+rwX "$data"  # the container runs as another user

stamp() { curl -fsS "http://127.0.0.1:$CHECKY_PORT/api/$1/stamp" | sed 's/.*"generated_at":"\{0,1\}\([^"}]*\).*/\1/'; }
wait_for() {  # wait_for <seconds> <what> <command...>
  local left="$1" what="$2"; shift 2
  until "$@"; do
    left=$((left - 2)); [ "$left" -gt 0 ] || { echo "FAILED: $what"; exit 1; }
    sleep 2
  done
  echo "ok: $what"
}

"${compose[@]}" up --build --detach --wait app
"${compose[@]}" up --detach watch
wait_for 120 "the watcher wrote the export" test -f "$data/results/shop/manifest.json"
wait_for 60 "the dashboard serves the repository" curl -fsS -o /dev/null "http://127.0.0.1:$CHECKY_PORT/shop"
first="$(stamp shop)"
[ -n "$first" ] && [ "$first" != null ] || { echo "FAILED: no stamp"; exit 1; }
org_file="$data/results/_orgs/acme.json"
linked() { grep -q '"src": "storefront"' "$org_file" 2>/dev/null; }
wait_for 120 "the org file links storefront to shop" linked
wait_for 60 "the dashboard serves the org" curl -fsS -o /dev/null "http://127.0.0.1:$CHECKY_PORT/org/acme"
org_first="$(stamp org/acme)"
[ -n "$org_first" ] && [ "$org_first" != null ] || { echo "FAILED: no org stamp"; exit 1; }

file="$(find "$data/repos/shop" -name OrderService.java | head -1)"
echo "// one more line" >> "$file"
git -C "$data/repos/shop" -c user.name=smoke -c user.email=smoke@example.org commit -qam "Touch the order service"
changed() { [ "$(stamp shop)" != "$first" ]; }
wait_for 120 "a new commit gave a new export" changed
org_changed() { [ "$(stamp org/acme)" != "$org_first" ]; }
wait_for 60 "a new commit gave a new org file" org_changed
