#!/usr/bin/env bash
# guest-site.sh — build the CLI's Python dependencies on the HOST for the guest's Python and
# ship them to ~/octapro/.guest-site (the guest has no pip/venv and gets no toolchains).
# Use in the guest: PYTHONPATH=~/octapro/src:~/octapro/.guest-site python3 -m octapro.cli ...
set -euo pipefail
. "$(dirname "$0")/common.sh"
vm_require
gpy=$(vm_ssh 'python3 -c "import sys;print(\"%d.%d\" % sys.version_info[:2])"')
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
(cd "$OCTAPRO_REPO_ROOT" && uv pip install --quiet --target "$tmp/site" \
  --python-version "$gpy" --python-platform x86_64-manylinux_2_28 --only-binary :all: \
  "typer>=0.12" "rich>=13" "pyusb>=1.2" "pefile>=2024.8.26" "scapy>=2.7.0" "capstone>=5.0.7")
tar -C "$tmp/site" -cf - . | vm_ssh 'rm -rf octapro/.guest-site && mkdir -p octapro/.guest-site && tar -xf - -C octapro/.guest-site'
echo "guest-site: done (python $gpy)"
