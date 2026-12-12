# Quickstart: validate the dialogs

All commands run from the repository root on the **host**. Hardware is not needed; end-to-end runs
use the local VM against the emulated amp. One heavy job at a time (4 cores).

## Prerequisites (host, user-space)

As for feature 002: `uv` (Python 3.11), Node 22+ with npm, Rust stable via rustup, the Tauri Linux
build packages listed in `app/README.md`; the local VM folder (`OCTAPRO_VM_DIR`) and the
original's reference screenshots (`OCTAPRO_UI_REF`, local-only) as in research.md A6. The Tauri
dialog plugin comes from crates.io / npm through the normal build (no system package).

## 1. Offline gates (no VM)

```bash
uv run ruff check src tests && uv run mypy src && uv run pytest      # Python gate
(cd app && cargo fmt --check && cargo clippy --workspace -- -D warnings && cargo test --workspace)
(cd app/tauri && npm ci && npm run typecheck && npm test)              # app gate
```

Expected: all clean. New tests: golden transcripts `tests/golden/engine/dialogs_*.jsonl`
([contracts/engine-api.md](./contracts/engine-api.md)), `tests/test_engine_dialogs.py`,
`tests/test_vm_packetcheck.py` (new helpers), `tests/test_vm_routemap.py`,
`tests/test_vm_expected_dialogs.py`, `tests/test_vm_fidelity.py` / `test_vm_visualdiff.py`
(baselines), and `app/tauri/tests/{modal,option-menu,sensitivity,noise-gate,versions,bridge,
presets,files,eq-reset,route-matrix}.test.ts`.

## 2. Try the dialogs without a device

```bash
app/engine/build.sh
OCTAPRO_TRANSPORT=fake OCTAPRO_ENGINE=app/engine/dist/octapro-engine/octapro-engine \
  npm --prefix app/tauri run tauri dev
```

The fake amp is stateful: routing edits, saves and recalls show on read-back.

## 3. End-to-end in the VM (emulator, screenshots)

```bash
app/vm/vm.sh start && app/vm/doctor.sh
app/vm/build.sh all && app/vm/push-artifacts.sh       # host build (heavy), then copy into the guest
app/vm/run-scenario.sh dialog-route                   # one scenario while working
app/vm/run-all.sh                                     # final: 002 + 003 scenarios, summary.md
app/vm/assert_untracked.sh                            # nothing from app/vm/out/ tracked
```

Expected: every scenario `pass`; `summary.md` links one screenshot per step; packet checks show
no MISMATCH / NO-BUILDER and no factory-reset or channel-0 packet; `dialogs-fidelity` reports every
baseline within 4 px (or deliberate differences D4..D7) plus per-region pixel scores.

## 4. Reference capture (once, original app)

```bash
app/vm/run-scenario.sh ref-dialogs     # never confirms a state-changing dialog
uv run python app/vm/routemap.py app/vm/out/ui-reference/<run_id>/shim.log --out app/vm/out/route-map.json
```

Copy the resulting values (bank per source, RST behaviour, EQ RST dialog) by hand into
`app/shared/layout.json` `route` and research.md C4/C5. Screenshots stay local.
