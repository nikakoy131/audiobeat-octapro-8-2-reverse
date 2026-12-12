#!/usr/bin/env bash
# assert_untracked.sh — fail if anything under app/vm/out/ is tracked or staged
# (original-app screenshots are proprietary and must never be committed).
set -euo pipefail
cd "$(dirname "$0")/../.."
bad=$( { git ls-files app/vm/out; git diff --cached --name-only -- app/vm/out; } | sort -u)
if [ -n "$bad" ]; then
  echo "FAIL: tracked or staged files under app/vm/out/:" >&2
  echo "$bad" >&2
  exit 1
fi
echo "assert_untracked: ok"
