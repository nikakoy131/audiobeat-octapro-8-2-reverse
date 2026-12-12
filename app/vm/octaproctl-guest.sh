#!/usr/bin/env bash
# octaproctl inside the guest: our source tree + host-built pure-Python dependencies
# (see guest-site.sh). The guest has no pip, venv or toolchain.
export PYTHONPATH=$HOME/octapro/src:$HOME/octapro/.guest-site
exec python3 -c "from octapro.cli import app; app()" "$@"
