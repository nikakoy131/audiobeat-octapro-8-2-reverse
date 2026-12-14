#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# Feature 004 FR-009: a speaker-type change shows the original's table frequencies (HPF/LPF
# boxes), keeps the filters' slope and type, sends only the speaker-type packet, and the next
# filter edit sends the table frequency (research.md section 8). CH1 seed: HPF 4000 LR 24, LPF OFF Bessel 24.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"

launch_app || exit 1
"$ACT" "open: CH1 selected" open || exit 1
pick "CH1 speaker MF (HPF 300, LPF 2200)" spk-mf spk_1 1 || exit 1
snap_dump mf
click "HPF type next (sends the table frequency 300)" hpf-type-mf hpf_type_next || exit 1
pick "CH1 speaker LF (HPF OFF, LPF 300)" spk-lf spk_1 2 || exit 1
snap_dump lf
click "LPF type next (sends 300)" lpf-type-lf lpf_type_next || exit 1
pick "CH1 speaker FF (HPF OFF, LPF OFF)" spk-ff spk_1 5 || exit 1
snap_dump ff
click "HPF type previous (sends 19.6, Link)" hpf-type-ff hpf_type_prev || exit 1
pick "CH1 speaker HF (HPF 2200, LPF OFF)" spk-hf spk_1 0 || exit 1
snap_dump hf
close_app
note "speaker scenario finished"
