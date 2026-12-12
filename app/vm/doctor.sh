#!/usr/bin/env bash
# doctor.sh [--install] — report what the guest has. The guest runs only the uhid shim, wine
# with the original app, and our already-built binaries: NO toolchains are installed there
# (everything is built on the host). --install adds only RUNTIME libraries the built binaries
# need. Never touches wine, the shim or the original app. Exit 3 = needs owner (no network).
set -uo pipefail
. "$(dirname "$0")/common.sh"
# Reference screenshots of the original app (local-only, proprietary): $OCTAPRO_UI_REF or the
# newest app/vm/out/ui-reference/<run_id>/ that holds the two baselines.
ref_dir=${OCTAPRO_UI_REF:-}
if [ -z "$ref_dir" ]; then
  for d in $(ls -dt "$OCTAPRO_VM_OUT"/ui-reference/*/ 2>/dev/null); do
    [ -f "$d/15-eq-band-selected.png" ] && { ref_dir=$d; break; }
  done
fi
if [ -n "$ref_dir" ] && [ -f "$ref_dir/15-eq-band-selected.png" ] && [ -f "$ref_dir/01-launch.png" ]; then
  echo "reference screenshots: ok ($ref_dir)"
else
  echo "reference screenshots: MISSING (set OCTAPRO_UI_REF, or: app/vm/vm.sh start && app/vm/run-scenario.sh ref-original)"
fi
# Dialog baselines (feature 003, research.md A6): the same directory must also hold these.
if [ -n "$ref_dir" ]; then
  miss=""
  for f in 42-routing-matrix 46-option-menu 49-option-language 56-dialog-sensitivity \
           59-dialog-noise-gate 62-dialog-firmware-version 65-dialog-software-version \
           67-dialog-bridge 69-dialog-save 71-dialog-load; do
    [ -f "$ref_dir/$f.png" ] || miss="$miss $f.png"
  done
  if [ -z "$miss" ]; then echo "dialog baselines: ok ($ref_dir)"
  else echo "dialog baselines: MISSING$miss (re-create with: app/vm/run-scenario.sh ref-original)"; fi
fi
vm_require
install=0; [ "${1:-}" = "--install" ] && install=1

report() { # label, remote test command
  if vm_ssh "$2" >/dev/null 2>&1; then printf '  %-34s ok\n' "$1"; return 0
  else printf '  %-34s MISSING\n' "$1"; return 1; fi
}

echo "guest at $OCTAPRO_VM_HOST:"
lab='${OCTAPRO_VM_LAB:-$HOME/lab}'
report "python3" "command -v python3"
report "Xvfb" "command -v Xvfb"
report "xdotool" "command -v xdotool"
report "import (ImageMagick)" "command -v import"
report "display/convert (text windows)" "command -v display && command -v convert"
report "wine" "command -v wine"
report "shim stub scapy/all.py" "test -f $lab/scapy/all.py"
report "shim script + replay table" "test -f $lab/uhid_shim.py || test -f ~/octapro/scripts/uhid_shim.py"
report "original app" "ls $lab/*.exe"
report "guest site-packages" "test -d ~/octapro/.guest-site/typer"
missing=()
for pkg in libwebkit2gtk-4.1-0:amd64 libgtk-3-0t64:amd64 librsvg2-2:amd64 libxkbcommon-x11-0:amd64; do
  report "runtime lib $pkg" "dpkg -s $pkg" || missing+=("$pkg")
done
if [ "$install" = 1 ] && [ ${#missing[@]} -gt 0 ]; then
  echo "installing runtime libs: ${missing[*]}"
  if ! vm_ssh "sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ${missing[*]}" ; then
    echo "needs owner: VM has no network (or apt failed) for: ${missing[*]}" >&2
    exit 3
  fi
fi
if [ "$install" = 1 ] && ! vm_ssh "test -d ~/octapro/.guest-site/typer"; then
  "$(dirname "$0")/guest-site.sh" || { echo "needs owner: guest-site build failed" >&2; exit 3; }
fi
exit 0
