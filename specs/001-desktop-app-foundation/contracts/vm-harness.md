# Contract: VM verification harness (`app/vm/`)

> **Historical (superseded by features 002 and 003).** This document describes the foundation
> prototype. The Slint prototype and the crates and web files built only for it (`crates/eq-math`,
> `proto-slint`, `shell-connect`, `eq-web`, `metrics-web`, `src/eq-graph.ts`) were removed or
> replaced; the current window, engine methods and dialogs are specified in
> `specs/002-main-mixer-screen/` and `specs/003-app-dialogs/`. Read it as decision history.

A **thin wrapper over the existing local QEMU VM** (research.md C12). It never builds or
provisions a VM image and never installs wine or the shim — those already exist in the guest.
The VM has exactly two purposes: (a) run **our** app on Linux against the emulated amp with
screenshots; (b) run the **original** vendor app under wine against the emulated amp and capture
a local-only UI reference (research.md C16). All tests and scenarios are Linux-only; macOS and
Windows are only *built* by the CI build matrix (research.md C17), never tested here.

Host-side entry points (bash, run from the repo root). All exit non-zero on failure and print a
one-line summary. Configuration by environment only (defaults in brackets):

- `OCTAPRO_VM_DIR` [`vendor/vm`] — local-only VM folder (image, ssh key, ssh config). Never
  committed.
- `OCTAPRO_VM_SSH_CONFIG` [`$OCTAPRO_VM_DIR/ssh_config`], `OCTAPRO_VM_HOST` [`fwlab`] — the alias
  defined in that ssh config.
- `OCTAPRO_VM_CPUS` [2], `OCTAPRO_VM_RAM` [4096] (MiB) — only used when `vm.sh` has to start the VM.
- In the guest: `OCTAPRO_VM_LAB` [`~/lab`] (existing shim stub `scapy/all.py`, original app),
  `OCTAPRO_VM_VENDOR_APP` [first `*.exe` in `$OCTAPRO_VM_LAB`], `OCTAPRO_VM_WINEPREFIX` [`~/.wine`].
- `OCTAPRO_VM_OUT` [`app/vm/out`] — git-ignored output root.

| script | does | must |
|---|---|---|
| `app/vm/vm.sh start\|stop\|status` | `status`: ssh reachable?; `start`: if ssh already answers → no-op; else boot the existing `$OCTAPRO_VM_DIR/fwlab.qcow2` (KVM, user-mode net with ssh forward on 127.0.0.1 only, `-daemonize`, own pidfile `$OCTAPRO_VM_DIR/qemu-app.pid`) and wait for ssh; `stop`: only the PID in its own pidfile | never create/modify the image; never touch other QEMU processes |
| `app/vm/sync.sh` | rsyncs the working tree into `~/octapro` in the guest (excludes `.git`, `.venv`, `vendor`, `app/target`, `app/**/target`, `node_modules`, `app/vm/out`) | idempotent |
| `app/vm/doctor.sh [--install]` | reports what the guest has (python3+venv/pip, Xvfb, xdotool, `import`, xterm, wine, shim stub, original app, Rust, Node, WebKitGTK dev, Slint libs, guest venv); with `--install` installs only the items **missing for our own app** (research.md C12) | exit 3 with "needs owner: VM has no network" when a needed download fails; never installs/changes wine, the shim or the original app |
| `app/vm/build.sh <engine\|tauri\|slint\|all>` | Linux builds inside the guest (one heavy job at a time), copies artefacts to `$OCTAPRO_VM_OUT/<run_id>/artefacts/`, records build times | Linux only |
| `app/vm/check.sh` | app checks in the guest: `cargo fmt --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace`, `npm ci && npm run typecheck && npm test` in `app/tauri` | non-zero on any failure |
| `app/vm/run-scenario.sh <name> [--keep]` | creates `run_id`; in the guest: Xvfb `:99` 1600×1000×24, deletes stale shim log, starts `sudo PYTHONPATH=$OCTAPRO_VM_LAB python3 ~/octapro/scripts/uhid_shim.py --report-descriptor docs/iface4_report_descriptor.bin --replay-table docs/replay_table.json --log <run>/shim.log --ms-timestamps`, waits for the new hidraw node, `chmod 666 /dev/hidraw*`, runs `app/vm/scenarios/<name>.sh`, stops everything; copies `<run>` back to `$OCTAPRO_VM_OUT/<run_id>/<name>/` (for `ref-original`: to `$OCTAPRO_VM_OUT/ui-reference/<run_id>/`); runs `check_packets.py` on the host when `<name>.expect.json` exists | refuses when the VM is down (exit 2, "run app/vm/vm.sh start") |
| `app/vm/run-all.sh` | runs every our-app scenario in order, writes `$OCTAPRO_VM_OUT/<run_id>/summary.md` | `ref-original` is run separately |
| `app/vm/measure.sh <proto-web\|proto-slint\|engine>` | runs the metrics scenario 5× and writes `metrics/<target>.json` | |
| `app/vm/assert_untracked.sh` | fails if any path under `app/vm/out/` is tracked or staged (`git ls-files`, `git diff --cached --name-only`) | run after every `ref-original` and before every commit that touches `app/vm/` |
| `app/vm/report.py` | renders the metrics tables of `decision-report.md` from the metrics JSON | pure function of its inputs (offline-tested) |

## In-VM helpers

- `app/vm/act.sh "<label>" <shot|-> -- <xdotool args…>`: appends `### <label>` to the shim log
  (`sudo tee -a`), runs xdotool on `:99`, waits `${WAIT:-1.0}` s, screenshots the root window to
  `<run>/NN-<shot>.png` (ImageMagick `import -window root`), records the step in `steps.jsonl`.
- `app/vm/geom.py`: pixel coordinates from `app/shared/layout.json` (band point from freq/gain,
  channel button, badge, readout fields, band selector) — no hard-coded coordinates in our-app
  scenarios.
- `app/vm/pixel.py`: samples a pixel colour from a screenshot (badge green/red checks).
- `app/vm/procstat.py`: samples CPU and RSS of a process tree from `/proc` at 10 Hz for N seconds.

## Scenarios (`app/vm/scenarios/`)

| name | purpose | target | steps (each with a screenshot) | expectations |
|---|---|---|---|---|
| `harness-selftest` | a | — | xterm with `uname -a` | one screenshot |
| `ref-original` | b | original vendor app under wine | walk of `app/vm/ref/walk.json`: connect (click badge), every channel tab CH1–CH10, EQ graph with a selected point, EQ PASS on/off, crossover panel and its drop-downs, channel strip drop-downs (speaker type), main volume, delay panel in ms/cm/inch, routing matrix, link row, source drop-downs, options menu and each dialog (language, noise gate, version, factory reset, firmware upgrade), Bridge dialog, Save and Load dialogs — every state-changing dialog cancelled | one screenshot per walk step into `app/vm/out/ui-reference/<run_id>/`; `assert_untracked.sh` passes; no packet checks |
| `smoke-cli` | a | CLI | xterm shows `octaproctl --transport hid info`, `read channel 1`, an EQ write and a mute write with `--commit` | all packets MATCH; last EQ packet = expected values |
| `engine-linux` | a | frozen Linux engine | `app/engine/smoke_client.py --transport hid` (hello/connect/channel.read/eq.set_band/channel.set_mute/shutdown) in an xterm | replies valid; packets MATCH; expected EQ + mute packets present |
| `shell-connect` | a | Tauri shell | start → badge green; kill shim → badge red; restart shim → reconnect; kill engine → restarted once, badge green; close window → no engine process | badge pixel colours; process list |
| `eq-web` / `eq-slint` | a | prototype A / B | open (CH1 drawn) → select band 12 → drag up 3 dB → drag band 20 right 1/3 octave → wheel ×3 on band 5 → type gain −4.5 into readout → switch CH5 → drag band 8 down 6 dB | final packet per edited band within tolerance (gain ±0.5 dB, freq ±5 %, Q ±0.2); all write packets MATCH; no CH0 packet; CH5 packets use addr `0x05b7` |
| `metrics-web` / `metrics-slint` | a | prototype A / B | 5 launches (start_to_ready), idle 10 s, scripted drag loop 10 s | metrics JSON written |

## Output layout (git-ignored, local-only)

```text
app/vm/out/
├── ui-reference/<run_id>/       # original-app screenshots — proprietary, NEVER committed
└── <run_id>/
    ├── summary.md
    ├── artefacts/                # built binaries/bundles (sizes measured here)
    ├── metrics/
    └── <scenario>/
        ├── NN-<step>.png
        ├── steps.jsonl
        ├── shim.log
        ├── packets.txt           # diff_app_capture.py -v output
        ├── metrics.jsonl         # prototype OCTAPRO_METRICS_FILE output (if any)
        └── summary.json          # ScenarioRun (data-model.md)
```
