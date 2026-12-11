#!/usr/bin/env bash
# target: cli
# The stateful emulated amp: octaproctl --transport hid writes (EQ band, HPF, fader, delay, mute,
# speaker type, routing, preset save/recall, master volume), reads back, and the scenario fails
# unless every read-back shows the written value. One terminal screenshot per step.
set -u
CTL=$OCTAPRO_HOME/app/vm/octaproctl-guest.sh
export COLUMNS=110
fail=0
write() { # title, shot, ctl args...
  local title=$1 shot=$2; shift 2
  "$TERMWIN" "$title" -- bash -c "$CTL --transport hid $* --commit 2>&1 | head -n 40" || return 1
  "$ACT" "$title" "$shot" || return 1
}
readback() { # title, shot, expected-regex, ctl args...  (fails the scenario on mismatch)
  local title=$1 shot=$2 re=$3; shift 3
  local out=$RUN/readback-$shot.txt
  "$TERMWIN" "$title" -- bash -c "$CTL --transport hid $* 2>&1 | tee $out | head -n 48" || return 1
  "$ACT" "$title" "$shot" || return 1
  if grep -Eq -- "$re" "$out"; then echo "ok: $title"; else echo "FAIL: $title (expected /$re/)"; fail=1; fi
}
readback "initial ch1" init-ch1 'Gain +│ -7.0 dB' read channel 1 || exit 1
write "eq ch1 band12 +4.5 dB 400 Hz Q 2" eq-w write eq --channel 1 --band 12 --db 4.5 --freq 400 --q 2 || exit 1
readback "read ch1 after eq" eq-r '12 +│ +400 .*\+4.5' read channel 1 || exit 1
write "hpf ch1 90 Hz 12 dB butterworth" hpf-w write hpf --channel 1 --freq 90 --slope-db 12 --type butterworth || exit 1
readback "read ch1 after hpf" hpf-r 'HPF freq +│ 90.0 Hz' read channel 1 || exit 1
write "fader ch1 -12.5 dB" gain-w write gain --channel 1 --db -12.5 || exit 1
readback "read ch1 after fader" gain-r 'Gain +│ -12.5 dB' read channel 1 || exit 1
write "delay ch1 2.5 ms" delay-w write delay --channel 1 --ms 2.5 || exit 1
readback "read ch1 after delay" delay-r 'Delay +│ 2.50 ms' read channel 1 || exit 1
write "speaker type ch1 lf" spk-w write speaker-type --channel 1 --type lf || exit 1
readback "read ch1 after speaker type" spk-r 'Speaker type +│ LF' read channel 1 || exit 1
write "phase invert ch1" phase-w write phase --channel 1 --invert || exit 1
readback "read ch1 after phase" phase-r 'Phase +│ 180' read channel 1 || exit 1
write "mute ch1" mute-w write mute --channel 1 --on || exit 1
readback "raw ch1 after mute (offset 29 = 01)" mute-r '^ *16( +[0-9a-f]{2}){13} +01 ' dump 1 || exit 1
write "routing out3 LL-3=40" route-w write routing -o 3 --set LL-3=40 || exit 1
readback "routing out3 now" route-r 'LL-3 +│ +40% +│ +40%' write routing -o 3 --set LL-3=40 || exit 1
write "master -20 dB" master-w write master --db -20 || exit 1
readback "read master" master-r 'Master volume +│ -20.00 dB' read master || exit 1
readback "knob volume" knob-r '\-20' read knob-vol || exit 1
write "preset save M3" save-w preset save --slot 3 || exit 1
write "gain ch1 -30 dB after save" gain2-w write gain --channel 1 --db -30 || exit 1
readback "ch1 changed after save" gain2-r 'Gain +│ -30.0 dB' read channel 1 || exit 1
write "preset recall M3" recall-w preset recall --slot 3 || exit 1
readback "ch1 restored by recall" recall-r 'Gain +│ -12.5 dB' read channel 1 || exit 1
readback "master after recall" recall-m 'Active preset slot +│ M3' read master || exit 1
exit $fail
