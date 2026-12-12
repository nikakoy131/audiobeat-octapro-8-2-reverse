#!/usr/bin/env bash
# target: proto-slint
# requires: app/target/release/proto-slint
# Metrics of prototype B: start_to_ready x5, idle 10 s, drag loop 10 s.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/metrics-common.sh"
run_metrics proto-slint env OCTAPRO_TRANSPORT=hid OCTAPRO_ENGINE="$ENGINE" \
  SLINT_BACKEND=winit-software "$OCTAPRO_HOME/app/bin/octapro-slint"
