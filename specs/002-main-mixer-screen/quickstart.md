# Quickstart: validate the main mixer window

All commands run from the repository root on the **host**. Hardware is not needed; everything
end-to-end runs in the local VM against the emulated amp. One heavy job at a time (4 cores).

## Prerequisites (host, user-space)

`uv` (Python 3.11), Node 22+ with npm, Rust stable via rustup, and the Tauri Linux build packages
listed in `app/README.md`. The local VM folder (`OCTAPRO_VM_DIR`) and the original app's
reference screenshots (`OCTAPRO_UI_REF`, local-only) exist as described in research.md A6.

## 1. Offline gates (no VM)

```bash
uv run ruff check src tests && uv run mypy src && uv run pytest      # Python gate
(cd app && cargo fmt --check && cargo clippy --workspace -- -D warnings && cargo test --workspace)
(cd app/tauri && npm ci && npm run typecheck && npm test)              # app gate
```

Expected: all clean. New tests include the engine golden transcripts `mixer_*.jsonl`
([contracts/engine-api.md](./contracts/engine-api.md)), the store/format/scale tests in
`app/tauri/tests/`, and `tests/test_vm_fidelity.py`, `tests/test_vm_packetcheck.py`,
`tests/test_vm_expected_values.py`.

## 2. Try the window without a device

```bash
app/engine/build.sh                                   # frozen engine
OCTAPRO_TRANSPORT=fake OCTAPRO_ENGINE=app/engine/dist/octapro-engine/octapro-engine \
  npm --prefix app/tauri run tauri dev
```

Expected: a 1200 × 700 window, green "Connected", ten strips populated from the fake amp.

## 3. Build and run in the VM

```bash
app/vm/build.sh all && app/vm/vm.sh start && app/vm/push-artifacts.sh
app/vm/run-scenario.sh mixer-strips        # one scenario
app/vm/run-all.sh                          # everything + app/vm/out/<run_id>/summary.md
app/vm/run-scenario.sh mixer-fidelity      # fidelity report vs the original's baselines
app/vm/measure.sh app                      # start, idle CPU, drag fps, release-to-packet, bundle size
app/vm/assert_untracked.sh
```

Expected: every scenario `pass`, packet comparison without MISMATCH / NO-BUILDER, every
expectation met; `mixer-fidelity/fidelity-connected/fidelity.md` shows every element within 4 px or listed as a
deliberate difference; screenshots for every step under `app/vm/out/<run_id>/`.

## 4. What the owner looks at before approving a push

`app/vm/out/<run_id>/summary.md` (links to every screenshot), `mixer-fidelity/fidelity-connected/side-by-side.png`
and `blend.png` (local-only), and `app/vm/out/metrics/app.json` (from `app/vm/measure.sh app`)
against SC-003..SC-005.
