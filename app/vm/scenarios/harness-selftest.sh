#!/usr/bin/env bash
# target: none
# Self-test of the harness: Xvfb + shim are up, a text window shows `uname -a`, one screenshot.
set -u
"$TERMWIN" "harness-selftest" -- uname -a || exit 1
"$ACT" "uname window" selftest || exit 1
ls "$RUN"/*-selftest.png >/dev/null
