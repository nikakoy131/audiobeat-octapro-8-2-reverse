#!/usr/bin/env bash
# Autoflow progress log, shared by the root agent and sub-agents, one line per event.
#   progress.sh <feature> <state> <message...>   append an event
#   progress.sh --show                           last event of every feature
#   progress.sh --tail <feature> [n]             last n events of one feature (default 10)
# States: started | task-done | blocked | needs-owner | done | failed
# Message: "<ref>: <what happened, in plain words a non-developer understands>", e.g.
#   "T012 (be): the builds list now pages 50 at a time; tests green (a1b2c3d)"
# The log lives in the MAIN checkout (.specify/progress/, untracked), also when called from a
# git worktree, so the root agent reads one place. Never write secrets into a message.
set -euo pipefail
common=$(git rev-parse --path-format=absolute --git-common-dir)
dir="$(dirname "$common")/.specify/progress"
mkdir -p "$dir"
case "${1:-}" in
  --show)
    for f in "$dir"/*.log; do
      [ -e "$f" ] || continue
      printf '%-34s %s\n' "$(basename "$f" .log)" "$(tail -n 1 "$f")"
    done
    exit 0 ;;
  --tail)
    [ -n "${2:-}" ] || { echo "usage: progress.sh --tail <feature> [n]" >&2; exit 2; }
    tail -n "${3:-10}" "$dir/$2.log"
    exit 0 ;;
esac
[ $# -ge 3 ] || { echo "usage: progress.sh <feature> <state> <message...>" >&2; exit 2; }
feature=$1 state=$2; shift 2
case "$state" in started|task-done|blocked|needs-owner|done|failed) ;; *) echo "bad state: $state" >&2; exit 2;; esac
msg="$*"
[ ${#msg} -ge 12 ] || { echo "message too short: say what happened in plain words" >&2; exit 2; }
printf '%s | %-11s | %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$state" "$msg" >> "$dir/$feature.log"
