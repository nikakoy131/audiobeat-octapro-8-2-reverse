#!/usr/bin/env bash
# doctor.sh [--install] — report what the guest has. The guest runs only the uhid shim, wine
# with the original app, and our already-built binaries: NO toolchains are installed there
# (everything is built on the host). --install adds only RUNTIME libraries the built binaries
# need. Never touches wine, the shim or the original app. Exit 3 = needs owner (no network).
set -uo pipefail
. "$(dirname "$0")/common.sh"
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
