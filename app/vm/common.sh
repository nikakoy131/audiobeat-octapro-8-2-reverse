#!/usr/bin/env bash
# Shared settings for the app/vm scripts. Source this file; it sets no shell options.
# Configuration is by environment only (see specs/001-desktop-app-foundation/contracts/vm-harness.md).
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"  # user-space rustup toolchain (host builds)
OCTAPRO_REPO_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
# vendor/ is local-only and lives in the main checkout, also when this is a git worktree.
_common=$(git -C "$OCTAPRO_REPO_ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)
_main_root=${_common:+$(dirname "$_common")}
: "${OCTAPRO_VM_DIR:=${_main_root:-$OCTAPRO_REPO_ROOT}/vendor/vm}"
: "${OCTAPRO_VM_SSH_CONFIG:=$OCTAPRO_VM_DIR/ssh_config}"
: "${OCTAPRO_VM_HOST:=fwlab}"
: "${OCTAPRO_VM_CPUS:=2}"
: "${OCTAPRO_VM_RAM:=4096}"
: "${OCTAPRO_VM_OUT:=$OCTAPRO_REPO_ROOT/app/vm/out}"
export OCTAPRO_REPO_ROOT OCTAPRO_VM_DIR OCTAPRO_VM_SSH_CONFIG OCTAPRO_VM_HOST \
  OCTAPRO_VM_CPUS OCTAPRO_VM_RAM OCTAPRO_VM_OUT

vm_ssh() { ssh -F "$OCTAPRO_VM_SSH_CONFIG" -o BatchMode=yes -o ConnectTimeout=5 "$OCTAPRO_VM_HOST" "$@"; }
vm_up() { vm_ssh true >/dev/null 2>&1; }
vm_require() {
  vm_up || { echo "VM is down: run app/vm/vm.sh start" >&2; exit 2; }
}
