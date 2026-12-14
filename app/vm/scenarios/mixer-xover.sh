#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US4: HPF and LPF panels of CH1 (seed: HPF 4000 Hz LR 24 dB, LPF OFF Bessel 24 dB).
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 filters" open || exit 1
click "HPF type next (Bessel)" hpf-type hpf_type_next || exit 1
pick "HPF slope 36 dB" hpf-slope hpf_slope 5 || exit 1
read -r x0 y0 < <(xy xslider --kind hpf --hz 4000)
read -r x1 y1 < <(xy xslider --kind hpf --hz 500)
drag "HPF slider drag to 500 Hz" hpf-slider "$x0" "$y0" "$x1" "$y1" || exit 1
type_into "HPF box 80" hpf-box hpf_freq_box "80" || exit 1
read -r lx0 ly0 < <(xy xslider --kind lpf --hz 20600)
read -r lm lym < <(xy xslider --kind lpf --hz 10000)
read -r lx1 ly1 < <(xy xslider --kind lpf --hz 20600)
drag "LPF slider grab the OFF handle and move to 10 kHz" lpf-mid "$lx0" "$ly0" "$lm" "$lym" || exit 1
drag "LPF slider back to the right end (OFF)" lpf-slider "$lm" "$lym" "$((lx1 + 6))" "$ly1" || exit 1
click "LPF type previous (Link)" lpf-type lpf_type_prev || exit 1
type_into "LPF box 3000" lpf-3000 lpf_freq_box "3000" || exit 1
type_into "HPF box 5000 (stops at the LPF, which is re-sent)" hpf-clamp hpf_freq_box "5000" || exit 1
type_into "HPF box off (19.6 Hz)" hpf-off hpf_freq_box "off" || exit 1
snap_dump final
close_app
