#!/usr/bin/env bash
# check.sh — app gate (equivalent of the proposed constitution addendum), run on the HOST:
# cargo fmt --check, clippy -D warnings, cargo test (app/), npm ci + typecheck + test (app/tauri).
# Steps whose project does not exist yet are skipped. Non-zero on any failure.
set -euo pipefail
. "$(dirname "$0")/common.sh"
cd "$OCTAPRO_REPO_ROOT/app"
if [ -f Cargo.toml ]; then
  cargo fmt --check
  cargo clippy --workspace -- -D warnings
  cargo test --workspace
else
  echo "check: no Cargo workspace yet, skipped"
fi
if [ -f tauri/package.json ]; then
  (cd tauri && npm ci && npm run typecheck && npm test)
else
  echo "check: no tauri project yet, skipped"
fi
echo "check: ok"
