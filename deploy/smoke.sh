#!/bin/bash
# Proves that deploy/compose.local.yaml works: builds the image, starts the dashboard and `checky watch` on the
# example repository of the tests, and checks that a new commit reaches the dashboard. CI runs it.
# From the repository root: deploy/smoke.sh
set -euo pipefail

data="$(mktemp -d)"
export CHECKY_DATA="$data" CHECKY_WATCH=/data/shop.yaml CHECKY_LLM_MODE=fake CHECKY_INTERVAL=2 CHECKY_PORT=3917
compose=(docker compose -f deploy/compose.local.yaml)
trap '"${compose[@]}" logs --tail 40 watch || true; "${compose[@]}" down --volumes >/dev/null 2>&1 || true; rm -rf "$data" 2>/dev/null || true' EXIT

uv run python - "$data" <<'PY'
import sys
from pathlib import Path

import yaml

sys.path.insert(0, "tests")
from fixtures.build_fixture import build_fixture, fixture_config_dict

data = Path(sys.argv[1])
build_fixture(data / "repos")
config = fixture_config_dict(Path("/data/repos/shop"), Path("/data/repos/github-cache"))
(data / "shop.yaml").write_text(yaml.safe_dump(config), encoding="utf-8")
PY
chmod -R a+rwX "$data"  # the container runs as another user

stamp() { curl -fsS "http://127.0.0.1:$CHECKY_PORT/api/shop/stamp" | sed 's/.*"generated_at":"\{0,1\}\([^"}]*\).*/\1/'; }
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
first="$(stamp)"
[ -n "$first" ] && [ "$first" != null ] || { echo "FAILED: no stamp"; exit 1; }

file="$(find "$data/repos/shop" -name OrderService.java | head -1)"
echo "// one more line" >> "$file"
git -C "$data/repos/shop" -c user.name=smoke -c user.email=smoke@example.org commit -qam "Touch the order service"
changed() { [ "$(stamp)" != "$first" ]; }
wait_for 120 "a new commit gave a new export" changed
