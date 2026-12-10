# Contract: VM verification harness (`app/vm/`)

Host-side entry points (bash, run from the repo root). All exit non-zero on failure and print a
one-line summary. Configuration by environment only (defaults in brackets):

- `OCTAPRO_VM_DIR` [`vendor/vm`] — local-only VM folder (image, ssh key, ssh config). Never
  committed.
- `OCTAPRO_VM_SSH_CONFIG` [`$OCTAPRO_VM_DIR/ssh_config`], `OCTAPRO_VM_HOST` [`fwlab`] — the alias
  defined in that ssh config.
- `OCTAPRO_VM_CPUS` [2], `OCTAPRO_VM_RAM` [4096] (MiB).
- `OCTAPRO_VM_OUT` [`app/vm/out`] — git-ignored output root.

| script | does | must |
|---|---|---|
| `app/vm/vm.sh start\|stop\|status` | starts the QEMU VM from `$OCTAPRO_VM_DIR/fwlab.qcow2` (KVM, user-mode net with ssh port forward on 127.0.0.1 only, `-daemonize`, own pidfile `$OCTAPRO_VM_DIR/qemu-app.pid`), waits for ssh; stops only the process in its own pidfile | never touch other QEMU processes; if ssh is already reachable, `start` is a no-op |
| `app/vm/sync.sh` | rsyncs the working tree into `~/octapro` in the VM (excludes `.git`, `.venv`, `vendor`, `app/**/target`, `node_modules`, `app/vm/out`) | idempotent |
| `app/vm/provision.sh` | installs the packages from research.md C12 in the VM; checks network first | exits 3 with "needs owner: VM has no network" when it cannot download; idempotent (re-runs skip done steps) |
| `app/vm/build.sh <engine-linux\|engine-windows\|tauri\|slint\|all>` | builds inside the VM (one heavy job at a time) and copies artefacts to `$OCTAPRO_VM_OUT/artefacts/` | release builds; prints artefact sizes |
| `app/vm/check.sh` | runs app checks in the VM: `cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace`, `npm ci && npm run typecheck && npm test` in `app/tauri` | non-zero on any failure |
| `app/vm/run-scenario.sh <name> [--keep]` | creates `run_id`, starts Xvfb `:99` 1600×1000×24, deletes stale shim log, starts `scripts/uhid_shim.py` as root with the project venv python and `--log <run>/shim.log --ms-timestamps`, waits for the hidraw node, `chmod 666 /dev/hidraw*`, runs `app/vm/scenarios/<name>.sh` in the VM, stops everything, copies `<run>` back to `$OCTAPRO_VM_OUT/<run_id>/<name>/`, runs `check_packets.py` on the host | refuses to run if `OCTAPRO_VM_HOST` resolves to the host itself or the VM is down (exit 2, message tells to run `vm.sh start`) |
| `app/vm/run-all.sh` | runs every scenario in order and writes `$OCTAPRO_VM_OUT/<run_id>/summary.md` (table of scenario → pass/fail → screenshot list) | |
| `app/vm/measure.sh <proto-web\|proto-slint\|engine>` | runs the metrics scenario 5× and writes `metrics/<target>.json` | |
| `app/vm/report.py` | renders the metrics tables of `decision-report.md` from the metrics JSON | pure function of its inputs (offline-tested) |

## In-VM helpers

- `app/vm/act.sh "<label>" <shot|-> -- <xdotool args…>`: appends `### <label>` to the shim log
  (via a FIFO-safe append helper run with sudo), runs xdotool on `:99`, waits `${WAIT:-1.0}` s,
  screenshots the root window to `<run>/NN-<shot>.png` (ImageMagick `import -window root`),
  records the step in `steps.jsonl`.
- `app/vm/geom.py`: computes pixel coordinates from `app/shared/layout.json` (band point position
  from freq/gain, channel button centre, badge centre, readout fields) — used by scenarios so no
  coordinate is hard-coded.
- `app/vm/pixel.py`: samples a pixel colour from a screenshot (badge green/red checks).
- `app/vm/procstat.py`: samples CPU and RSS of a process tree from `/proc` at 10 Hz for N seconds.

## Scenarios (`app/vm/scenarios/`)

| name | target | steps (each with a screenshot) | expectations |
|---|---|---|---|
| `smoke-cli` | CLI | xterm shows `octaproctl --transport hid info`, `read channel 1`, `write eq … --commit` | all packets MATCH; last EQ packet = expected bytes |
| `engine-linux` | frozen Linux engine | `app/engine/smoke_client.py` sends hello/connect(hid)/channel.read/eq.set_band/set_mute/shutdown; output shown in xterm | replies valid; packets MATCH; expected EQ + mute packets present |
| `engine-wine` | Windows engine under wine | same client, engine started via `wine octapro-engine.exe` in prefix `~/.wine-engine` | same as above; proves the hid.dll path under wine |
| `shell-connect` | Tauri shell | start → badge green; kill shim → badge red; restart shim → reconnect; kill engine → restarted once, badge green; close window → no engine process | badge pixel colours; process list; summary notes |
| `eq-web` / `eq-slint` | prototype A / B | open (CH1 drawn) → select band 12 → drag up 3 dB → drag band 20 right 1/3 octave → wheel ×3 on band 5 → type gain −4.5 into readout → switch CH5 → drag band 8 down 6 dB | final packet per edited band within tolerance (gain ±0.5 dB, freq ±5 %, Q ±0.2); all write packets MATCH; no packet for CH0; CH5 packet uses addr `0x05b7` |
| `metrics-web` / `metrics-slint` | prototype A / B | launch 5× (start_to_ready), idle 10 s, scripted drag loop 10 s | metrics JSON written |

## Output layout (git-ignored)

```text
app/vm/out/<run_id>/
├── summary.md
├── artefacts/                 # built binaries/bundles (sizes measured here)
└── <scenario>/
    ├── NN-<step>.png
    ├── steps.jsonl
    ├── shim.log
    ├── packets.txt            # diff_app_capture.py -v output
    ├── metrics.jsonl          # prototype OCTAPRO_METRICS_FILE output (if any)
    └── summary.json           # ScenarioRun (data-model.md)
```
