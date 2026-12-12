#!/usr/bin/env bash
# target: cli
# The CLI over the Linux HID layer against the emulated amp: info, read channel 1, an EQ write
# and a mute write with --commit; a screenshot after each.
set -u
CTL=$OCTAPRO_HOME/app/vm/octaproctl-guest.sh
show() { # title, command line (bash), screenshot name
  "$TERMWIN" "$1" -- bash -c "$2 2>&1 | head -n 52" || return 1
  "$ACT" "$1" "$3" || return 1
}
show "info" "$CTL --transport hid info" info || exit 1
show "read channel 1" "$CTL --transport hid read channel 1" read-ch1 || exit 1
show "eq write ch1 band12 +3 dB" \
  "$CTL --transport hid write eq --channel 1 --band 12 --db 3 --commit" eq-write || exit 1
show "mute ch3" "$CTL --transport hid write mute --channel 3 --on --commit" mute-ch3 || exit 1
