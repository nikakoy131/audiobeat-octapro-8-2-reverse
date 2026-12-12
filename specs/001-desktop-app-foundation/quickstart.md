# Quickstart / validation guide: desktop app foundation

Everything below runs without real hardware. Host commands run from the repo root.

## 1. Python side (host, offline)

```bash
uv run ruff check src tests && uv run mypy src && uv run pytest     # quality gate (must be clean)
```

Expected: all old tests plus the new ones (`test_transport_oshid*.py`, `test_transport_fake.py`,
`test_engine_*.py`, `test_response_curve.py`, `test_vm_packetcheck.py`, `test_vm_report.py`) pass.

Engine by hand against the in-memory amp:

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"engine.hello","params":{}}' \
 '{"jsonrpc":"2.0","id":2,"method":"device.connect","params":{"transport":"fake"}}' \
 '{"jsonrpc":"2.0","id":3,"method":"channel.read","params":{"ch":1}}' \
 | uv run python -m octapro.engine
```

Expected: three result lines (plus `event.connection` lines); `api_version` is 1.

CLI over the new HID-layer method (only meaningful in the VM): `octaproctl --transport hid read
channel 1`.

## 2. Existing VM (emulated amp) — Linux only

The VM already exists with the shim and wine; nothing is provisioned.

```bash
app/vm/vm.sh start          # no-op if the existing VM already answers on ssh
app/vm/sync.sh
app/vm/doctor.sh            # report; add --install for missing app build tools (exit 3 = no network → owner)
app/vm/run-scenario.sh ref-original   # original app under wine → app/vm/out/ui-reference/<run_id>/ (local only)
app/vm/assert_untracked.sh
app/vm/build.sh all         # engine, tauri, slint (Linux, sequential)
app/vm/check.sh             # cargo fmt/clippy/test + npm typecheck/test
app/vm/run-all.sh           # our-app scenarios; screenshots + packet checks
app/vm/measure.sh engine && app/vm/measure.sh proto-web && app/vm/measure.sh proto-slint
uv run python app/vm/report.py app/vm/out/<run_id>   # refresh decision-report tables
```

Expected: `run-all.sh` prints `PASS` for `harness-selftest`, `smoke-cli`, `engine-linux`,
`shell-connect`, `eq-web`, `eq-slint`; `ui-reference.md` has a section per walked screen;
`decision-report.md` has both prototypes' numbers filled in.

## 2b. Build-only matrix (macOS, Windows, Linux)

```bash
uv run pytest tests/test_app_build_workflow.py      # structure: 3 OSes, no test steps
actionlint .github/workflows/app-build.yml          # static check (binary fetched by the task)
```

The workflow itself first runs on the first push the owner approves; it only builds and bundles.

## 3. Success-criteria checks

| SC | how |
|---|---|
| SC-001 | `test_engine_golden.py` (dry-run packets == builders) + `packets.txt` of each scenario has 0 MISMATCH |
| SC-002 | `metrics/engine-linux.json`: `first_reply_ms` < 1000, `size_disk_bytes` < 40 MB |
| SC-003 | `metrics/proto-*.json`: `start_to_ready_ms` < 3000 |
| SC-004 | `fps_drag` ≥ 30, `release_to_packet_ms` ≤ 100 |
| SC-005 | `cpu_idle_pct` < 3; `rss_idle_kib`, `rss_drag_kib` reported |
| SC-006 | every `summary.json` has `result: pass` and ≥ 1 screenshot per step |
| SC-007 | decision-report.md tables complete, each number cites its metrics file |
| SC-008 | step 1 green |
| SC-009 | step 2b green |

## 4. Before asking the owner for approval

Show the owner: `summary.md`, the screenshots of `eq-web`, `eq-slint`, `shell-connect`, the
local original-app reference folder, `ui-reference.md` and the decision report. Nothing is pushed or merged before the owner approves.
