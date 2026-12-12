#!/usr/bin/env bash
# target: shell
# requires: app/target/release/octapro-tauri
# US6: export and import of a preset file through the system file dialog (GTK chooser driven by
# typing the absolute path). Contracts/vm-harness.md "dialog-files"; one screenshot per step.
set -u
. "$OCTAPRO_HOME/app/vm/scenarios/mixer-common.sh"
FILE=/tmp/octapro-export.dat
rm -f "${FILE%.dat}"*

launch_app || exit 1
"$ACT" "open: connected" open || exit 1
click "open Save" save-open save || exit 1
click "Export" export ps_export || exit 1
# the save dialog appends the .dat of its filter itself: type the name without it
chooser_path "Export" export-chooser "${FILE%.dat}" || exit 1
ms=$(PREFIX=1 wait_text ps_msg "Exported" 10) || { note "FAIL: no export result"; exit 1; }
"$ACT" "export result" export-result || exit 1
copy_back "$FILE" octapro-export.dat
click "close Save" save-close dlg_save_close || exit 1
type_into "CH1 gain box -30" ch1-gain gain_box_1 "-30" || exit 1
pick "CH2 speaker HF" ch2-speaker spk_2 0 || exit 1
click "open Call" call-open call || exit 1
click "Import" import ps_import || exit 1
t0=$(date +%s%N)
chooser_path "Import" import-chooser "$FILE" || exit 1
ms=$(PREFIX=1 wait_text ps_msg "Imported" 20) || { note "FAIL: no import result"; exit 1; }
record_time "import click to result line (incl. chooser)" $(( ($(date +%s%N) - t0) / 1000000 )) 10000 || exit 1
"$ACT" "import result" import-result || exit 1
snap_dump import
click "close Call" call-close dlg_load_close || exit 1
snap_dump final
close_app
note "files scenario finished"
