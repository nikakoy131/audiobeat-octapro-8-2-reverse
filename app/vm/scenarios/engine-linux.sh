#!/usr/bin/env bash
# target: engine-linux
# requires: app/engine/dist/octapro-engine/octapro-engine
# The frozen Linux engine (no Python needed) over the Linux HID layer against the emulated amp:
# the stdlib smoke client runs hello, connect, channel.read 1, an EQ write, a mute write and
# shutdown; the window shows one line per step. The client's own python is the guest's system
# python; the engine is started with an environment that has no python on PATH.
set -u
ENGINE=$OCTAPRO_HOME/app/engine/dist/octapro-engine/octapro-engine
CLIENT=$OCTAPRO_HOME/app/engine/smoke_client.py
"$TERMWIN" "engine-linux smoke" -- env -i PATH=/nonexistent \
  /usr/bin/python3 "$CLIENT" --transport hid --json-out "$RUN/smoke.json" --engine "$ENGINE" \
  || true
"$ACT" "frozen engine smoke run" smoke || exit 1
python3 - "$RUN/smoke.json" <<'PY' || exit 1
import json, sys
d = json.load(open(sys.argv[1]))
assert d["ok"], d
assert [s["step"] for s in d["steps"]][:3] == ["hello", "connect", "channel.read"], d
by = {s["step"]: s["detail"] for s in d["steps"]}
assert by["connect"].startswith("connected firmware=A239-A-DP603"), by["connect"]
assert "band12 250.0 Hz" in by["channel.read"], by["channel.read"]
PY
