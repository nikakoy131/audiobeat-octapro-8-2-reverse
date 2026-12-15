# Tasks: Connection UX (feature 009)

Rules: tests first in each task (write them, see them fail, then implement); one commit per task
(Conventional Commits, `git -c user.name=nikakoy -c user.email=nikakoy131@users.noreply.github.com
commit`, trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`); never push or tag
(root agent only); do not commit churn in `src/octapro/_version.py`; one heavy job at a time (4
cores). Python gate after every task: `uv run ruff check src tests && uv run mypy src && uv run
pytest`; app gate `app/vm/check.sh` after every task touching `app/`. Only documentation BLE
addresses (`00:00:5E:00:53:xx`). No test sleeps for real (virtual clock / fake timers). Every
user-visible string comes from contracts/connection-ux.md, verbatim. Progress from the main
checkout: `.specify/scripts/bash/progress.sh 009-connection-ux task-done "T0NN: <plain
sentence>"`.

Order: Phase 1 (engine) and Phase 2 (shell) are independent of each other; Phase 3 needs nothing;
Phase 4 needs 1-3; Phase 5 needs 4; Phase 6 last. Every task leaves all gates green.

## Phase 1: Engine (Python)

- [x] T001 (ble errors) Reason-first Bluetooth error mapping (FR-020). Tests first in
      `tests/test_ble_transport.py`: a stub `BleakBluetoothNotAvailableError` carrying each
      `BleakBluetoothNotAvailableReason` (stub enum in the test's fake bleak module) maps to the
      contracts/engine-api.md table (`DENIED_BY_USER` -> `PermissionDenied` reason `denied`, ...,
      `NO_BLE_CENTRAL_ROLE` -> `AdapterOff` `no_central`); a real-bleak-named class
      `BleakBluetoothNotAvailableError` with `DENIED_BY_USER` is **not** `AdapterOff` (the R4.5
      regression); BlueZ message fallbacks (`org.bluez.Error.NotReady`, `ServiceUnknown`,
      `org.bluez.Error.NotPermitted`) get their reasons. Files: `src/octapro/errors.py`
      (`AdapterOff`/`PermissionDenied` optional `reason`), `src/octapro/transport/ble.py`
      (`map_bleak_error`, reads `exc.reason.name` when present, no bleak import needed).
- [x] T002 (engine) `data.reason` and `device.list` (FR-010, FR-022). Tests first in new
      `tests/test_engine_connection_ux.py`: `map_exception(AdapterOff(..., reason="no_adapter"))`
      has `data.reason`; `device.list {transport: "fake"}` = `{count: 1}`; `hid` with an injected
      backend listing 0 and 2 nodes; `usb` with a monkeypatched `usb.core.find` (0 and 1 device,
      never opened or claimed) and with the library missing (-32014 when 008 is in, else
      `TRANSPORT_ERROR` and a `pytest.mark.xfail` note to drop after the rebase); `ble` ->
      `INVALID_PARAMS`; answered while a fake connection is up (engine-local, not queued);
      `engine.hello.methods` contains `device.list`. Update `tests/golden/engine/*.jsonl` (hello
      methods list). Files: `src/octapro/engine/methods.py`.
- [ ] T003 (scan) Dedupe, stable sort and ble-sim scan modes (FR-021, FR-021a). Tests first in
      `tests/test_linksim.py` and `tests/test_engine_connection_ux.py`: `sort_scan` dedupes by
      address (strongest rssi, first non-empty name), order OctaPro > rssi desc > address, stable
      for equal input in any order; `BleSimScan.parse` accepts every mode of
      contracts/engine-api.md and `prompt_ms=N`, refuses unknown modes/keys; `ble.scan
      {transport: "ble-sim"}` returns `list` (007 list unchanged), `crowded` (10 devices after
      dedupe: 1 OctaPro, `Headphones`, 8 unnamed with name `""`), `others`, `empty`; the error
      modes raise the matching code with `data.reason`; `device.connect` ble-sim follows the
      table; `prompt_ms` delays on the virtual clock; a real `ble` scan ignores the setting; the
      engine exits 2 on a bad `--ble-sim-scan` / `OCTAPRO_BLE_SIM_SCAN`. Files:
      `src/octapro/transport/linksim.py` (`SIM_SCAN_CROWDED`, `SIM_SCAN_OTHERS`, `BleSimScan`),
      `src/octapro/engine/methods.py` (`sort_scan`, `ble_scan`, ble-sim connect), the engine arg
      parser (the module that parses `--link-sim`).

## Phase 2: Shell (Rust)

- [ ] T004 (shell) `app_config` reports `transport_source` and `ble_kind` (FR-011). Tests first
      in `app/tauri/src-tauri/src/main.rs` (`#[cfg(test)]`): `config_json` with env transport
      `hid` -> source `env`; settings transport `ble` and no env -> `settings`; neither ->
      `default` + `usb`; `ble_kind` from `OCTAPRO_BLE_KIND=ble-sim`, from env transport
      `ble-sim`, else `ble`; an invalid `OCTAPRO_BLE_KIND` falls back to `ble`. Files:
      `app/tauri/src-tauri/src/main.rs`, `app/tauri/src/engine.ts` (`AppConfig` fields).

## Phase 3: Pure tables (TypeScript)

- [ ] T005 (connui core) `app/tauri/src/connui.ts`: `connUi`, `connectButton`, `statusFor`,
      `STATUS_MAX = 16`, `isFinal`, `deviceMenu`, `shortBtName`, `startPolicy`. Tests first in
      new `app/tauri/tests/connui.test.ts`, one case per row of connection-ux.md sections 1-5:
      every state's label/class/title/action; quiet searching never yields `Connecting...`;
      `Connecting (12)` <= 15 chars; every status text <= 16 chars and contains no `-320`, no
      `Error` class name, no underscore; rows 1-2 of the status table equal 008's subset (named
      constants exported for 008); `isFinal` set exactly; combo head and items for count null / 0
      / 1 / 3 / missing / BT connected / BT saved / BT without name; `shortBtName("AB OctaPro
      BLE") === "OctaPro"`, long names -> `BT`; `startPolicy` for each row of section 5. Uses
      the `MixerState` fields of T008 as an input type declared locally in connui.ts
      (`ConnInput`) so this task does not need the store. Files: `app/tauri/src/connui.ts`,
      `app/tauri/tests/connui.test.ts`.
- [ ] T006 (connui scan) Scan-view tables (FR-013..FR-017, FR-025, FR-026): `scanRows`,
      `scanSummary`, `scanView`, `errorSentence`, `errorHelp(code, reason, platform)`,
      `signalBars`, `connStatsText`. Tests first in `app/tauri/tests/connui.test.ts`: row
      formatting (`AB OctaPro BLE   [3 bars] -58 dBm  last used`, unnamed ->
      `Unnamed device 5320`, unknown rssi -> `- dBm`), classes `amp`/`other`, dedupe by address
      (strongest wins, named wins over empty), stable order (shuffled input gives the same
      order; ties by address), unnamed hidden without Show all, cap 30, the owner-report
      fixture (1 named headphones + 5 unnamed, no amp) -> no rows by default and summary `No
      OctaPro found, 6 other devices nearby`, with Show all -> headphones first then unnamed by
      rssi; `(1-6 of N)` suffix with offsets 0 and 4; selection keep by address / fallback /
      never an `other` row; every scan state of section 6 incl. the permission-wait switch at
      seconds + 3 s per platform; every error x platform help text; `connStatsText(undefined) ===
      ""`. `views/dialogs/connection.ts` re-exports `errorSentence`, `rowText`,
      `connStatsText` from connui for existing imports; update `app/tauri/tests/
      connection-dialog.test.ts` expectations that change (`No link statistics yet` -> empty).
      Files: `app/tauri/src/connui.ts`, `app/tauri/src/views/dialogs/connection.ts` (exports
      only), tests.
- [ ] T007 (layout) `app/shared/layout.json` (FR-023): colours `connecting` `#8a6a12`,
      `connecting_border` `#b08a2a`; elements `conn_show_all` (x 592 y 250 w 14 h 14),
      `conn_show_all_label` (x 614 y 248 w 60 h 18), `conn_help` (x 416 y 282 w 368 h 142), each
      with `ref` = rect and `baselines: []`; deliberate-difference records for `connect`,
      `device`, `conn_show_all`, `conn_help` with the reasons of spec FR-023. Tests first:
      `tests/test_layout_json.py` (cap 20 -> 26; new ids present and inside `dlg_connection`;
      white on `connecting` >= 4.5:1; the four records exist with non-empty reasons; `CONN_IDS`
      extended), `app/tauri/tests/layout.test.ts` (elements resolvable). Files: layout.json,
      both tests.

## Phase 4: Wiring (TypeScript)

- [ ] T008 (store) New state and actions (plan.md "State"). Tests first in
      `app/tauri/tests/store.test.ts`: defaults (`usb_devices.count === null`, `conn_log` empty,
      `platform` null); `conn_error` set/cleared on connect success; `conn_log` keeps the last
      50; `open_dialog {kind: "connection", auto_scan: true}` opens with Bluetooth ticked,
      `auto_scan` true, `show_all` false; `dialog_update` of `show_all` keeps `selected` by
      address. Files: `app/tauri/src/types.ts`, `app/tauri/src/store.ts`; connui.ts switches
      `ConnInput` to `MixerState`.
- [ ] T009 (manager) Retry policy and actions (FR-002, FR-003, FR-006, FR-007, FR-011). Tests
      first in `app/tauri/tests/connection.test.ts` (fake timers, stub `call`): USB
      DEVICE_NOT_FOUND -> quiet retries every 2 s with no `connection: connecting` dispatch
      while quiet, status `No amp found`, `usb_devices.count = 0`; found but TIMEOUT -> visible
      `retrying`; each final code -> no schedule, `idle`; BLE start with saved address -> 3
      attempts then idle; BLE start without address -> no call to `device.connect`; env source
      -> unbounded (007 tests still pass); `stop()` while retrying cancels the timer, status
      `Stopped`; `stop()` while `device.connect` is pending and it then resolves -> one
      `device.disconnect`, state idle; `connected` click -> `Disconnected`; `log` error /
      `fatal` events -> `conn_log` + status `Engine error`, never the raw text; API mismatch ->
      `conn_blocked`; `refreshUsb` maps METHOD_NOT_FOUND to unknown and -32014 to missing;
      `connectTo` passes `device_index`. If 008 is already merged, replace its error-text
      mapping in `connection.ts` with `statusFor` (rows 1-2 identical by construction). Files:
      `app/tauri/src/connection.ts`.
- [ ] T010 (dropdown) `DropdownItem.disabled/title/action`, `onOpen`, `minListW` (FR-009).
      Tests first in `app/tauri/tests/dropdown.test.ts`: disabled item click keeps the list
      open and does not pick; closed-combo Up/Down skips disabled and action items; open-list
      Enter on a disabled item does nothing; `onOpen` fires once per open; list min width
      applied; existing 004 keyboard tests still pass. Files: `app/tauri/src/views/dropdown.ts`,
      `app/tauri/src/theme.css` (`.dd-item.disabled`).
- [ ] T011 (top bar) Button, status and combo rendering and picks (FR-001..FR-005, FR-008,
      FR-009). Tests first in `app/tauri/tests/topbar.test.ts` (replace the 007 `Disconnect`
      and `USB1` expectations): labels/classes/titles per state, disabled when blocked; status
      `title` = full sentence; combo head and items per `deviceMenu`, disabled while
      connecting; picking `usb:1` calls `ctx.pickDevice("usb:1")`; `Bluetooth...` opens the
      dialog with `auto_scan`. Then `app/tauri/src/views/topbar.ts`, `app/tauri/src/views/ctx.ts`
      (`pickDevice`, `ConnApi.platform`), `app/tauri/src/main.ts` (start policy from
      `appConfig`, `refreshUsb` on start / combo open / after disconnect, `pickDevice` ->
      `connectTo` + `settings.set`, `kind("ble")` = `ble_kind`), `app/tauri/src/theme.css`
      (`[data-layout=connect].connecting` with the layout colours, `.disabled`).
- [ ] T012 (dialog) Scan view (FR-012..FR-019, FR-025, FR-026). Tests first in
      `app/tauri/tests/connection-dialog.test.ts`: auto scan on open from the combo (one
      `ble.scan` call, none from Option > Connection...), no scan when connected over BLE with
      the `Disconnect to scan again.` message; elapsed text ticks once per second (fake timers)
      and switches to the permission wait text at seconds + 3 s (`darwin`) / the generic text
      (`linux`); late scan answer after close is dropped; rows classes and texts from
      `scanRows`; Show all tick toggles others and keeps the selection; wheel and Up/Down
      scroll with the `(1-6 of N)` suffix; `conn_help` visible only without rows; error help per
      platform; message tooltip `<NAME> (<code>): <detail>`; Copy log puts `app ...` lines
      first; `conn_stats` empty before a first `event.link`; Connect disabled + `Connecting...`
      while busy, then `Connected to <name>` and the store's `ble_device` set. Files:
      `app/tauri/src/views/dialogs/connection.ts`, `app/tauri/src/views/assets.ts` (bars glyph
      export if needed), `app/tauri/src/theme.css` (`.conn-row.amp`, `.conn-row.other`,
      `.conn-help`).
- [ ] T013 (dump) Layout dump fields of connection-ux.md section 8. Tests first in
      `app/tauri/tests/dialog-dump.test.ts` (connect `state`, device `items` with `disabled`,
      status `title`, `conn_help` text/visibility, row classes). Files:
      `app/tauri/src/layout-dump.ts`, `app/vm/geom.py` only if new ids need geometry helpers.

## Phase 5: VM scenarios (screenshots reviewed by the implementer)

- [ ] T014 (harness) `app/vm/scenarios/mixer-common.sh`: pass `OCTAPRO_BLE_SIM_SCAN` and
      `OCTAPRO_BLE_KIND` through `launch_app`; `OCTAPRO_TRANSPORT=` (empty) launches without the
      variable; helper `wait_value <id> <regex> <seconds>`. Update
      `app/vm/scenarios/dialog-connection.{sh,expect.json}` (message `Found 2 amplifiers, 1
      other device nearby`, a Show all step, counters line expectation) and
      `dialog-connection-noadapter.expect.json` (new sentences `Bluetooth is off.` / `No
      Bluetooth adapter found.` / `Bluetooth support is not available in this build.`), and any
      expectation naming `Disconnect` as the not-connected label. Add the eight new scenario
      names to `app/vm/run-all.sh`. Test: `tests/test_vm_*.py` harness tests still pass; add a
      check that every scenario in run-all.sh has its `.sh` and `.expect.json`.
- [ ] T015 (VM USB) `app/vm/scenarios/conn-disconnected-no-usb.{sh,expect.json}` and
      `conn-usb-found.{sh,expect.json}` per plan.md table (shim stopped with `$SHIM stop` before
      `launch_app` with `WAIT_GREEN=0`; restart it at the end). Run both in the VM, review the
      screenshots (button red `Connect`, `No USB`, `No amp found`; green `Connected` with
      `USB1`), note the review in the run summary.
- [ ] T016 (VM BLE scan) `conn-ble-scan-list`, `conn-ble-scan-empty`, `conn-ble-adapter-off`,
      `conn-ble-permission-denied`, `conn-ble-scan-crowded` (`.sh` + `.expect.json`) per plan.md
      table, all starting on hid without the shim and `OCTAPRO_BLE_KIND=ble-sim`. Run and review
      the screenshots (rows readable, dimmed others, help text not clipped, no full address).
- [ ] T017 (VM combo connect) `conn-connect-from-combo.{sh,expect.json}` per plan.md table incl.
      the relaunch without `OCTAPRO_TRANSPORT` (saved Bluetooth amp, bounded start policy) and
      the guest config check (documentation address only). Run and review.
- [ ] T018 (VM full run) `app/vm/run-all.sh`: every scenario passes (existing `mixer-*`,
      `dialog-*`, `link-*`, `route-*`, `engine-linux`, `smoke-cli` and the eight new ones);
      fidelity scenarios still within tolerance (the `connect` label change is a recorded
      deliberate difference; update `app/vm/fidelity.py` masks only if a check compares the
      label text). Keep the run summary path for the PR; stop the VM afterwards.

## Phase 6: Docs and delivery

- [ ] T019 (docs) `app/README.md` "Connecting" section (button states, device box, Bluetooth
      scan, Show all, per-OS permission steps, Terminal-launch and ad-hoc re-prompt notes, the
      unverified list); `specs/007-app-bluetooth/contracts/link-ui.md` note "rows `Option menu
      entry`, Connection dialog messages and the counters line superseded by
      specs/009-connection-ux/contracts/connection-ux.md"; `CLAUDE.md` project layout: add
      `connui.ts` to the `src/{...}` list. Set spec.md Status to `review` with the VM run id.
- [ ] T020 (root agent: delivery) Rebase on origin/master (feature 008 first, plan.md "Merge
      with 008"); apply the version rule of research R9 (0.2.2 if `app-v0.2.1*` is tagged, else
      fold into 0.2.1); Python and app gates; public-repo review of `git diff
      origin/master...HEAD` and untracked files (no vendor screenshots, documentation addresses
      only, no home paths); push `009-connection-ux`; open the PR via `gh api` with the VM run
      summary and screenshots, what was checked and left out, and the unverified list; watch CI
      (rerun the known macOS flake once); squash-merge; mark spec.md `Merged (PR #N)`; progress
      `done`.
