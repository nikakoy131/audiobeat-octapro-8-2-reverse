#!/usr/bin/env bash
# target: proto-web
# requires: app/target/release/octapro-tauri
# Metrics of prototype A: start_to_ready x5, idle 10 s, drag loop 10 s.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/metrics-common.sh"
run_metrics proto-web env OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" \
  WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1 "$OCTAPRO_HOME/app/bin/octapro-tauri"
