#!/usr/bin/env bash
# vm.sh start|stop|status — thin control of the EXISTING local VM (never creates or edits it).
set -euo pipefail
. "$(dirname "$0")/common.sh"
PIDFILE=$OCTAPRO_VM_DIR/qemu-app.pid
IMAGE=$OCTAPRO_VM_DIR/fwlab.qcow2

case "${1:-}" in
  status)
    if vm_up; then echo "vm: up"; else echo "vm: down"; exit 1; fi ;;
  start)
    if vm_up; then echo "vm: already up"; exit 0; fi
    [ -f "$IMAGE" ] || { echo "no VM image at $IMAGE" >&2; exit 2; }
    port=$(ssh -F "$OCTAPRO_VM_SSH_CONFIG" -G "$OCTAPRO_VM_HOST" | awk '/^port /{print $2}')
    qemu-system-x86_64 -enable-kvm -cpu host -m "$OCTAPRO_VM_RAM" -smp "$OCTAPRO_VM_CPUS" \
      -drive "file=$IMAGE,format=qcow2,if=virtio" \
      -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:${port}-:22" \
      -display none -daemonize -pidfile "$PIDFILE"
    for _ in $(seq 1 90); do
      if vm_up; then echo "vm: up"; exit 0; fi
      sleep 2
    done
    echo "vm: ssh did not answer within 180 s" >&2; exit 1 ;;
  stop)
    [ -f "$PIDFILE" ] || { echo "vm: no own pidfile, nothing to stop"; exit 0; }
    pid=$(cat "$PIDFILE")
    kill "$pid" 2>/dev/null || true
    rm -f "$PIDFILE"
    echo "vm: stopped pid $pid" ;;
  *) echo "usage: vm.sh start|stop|status" >&2; exit 2 ;;
esac
