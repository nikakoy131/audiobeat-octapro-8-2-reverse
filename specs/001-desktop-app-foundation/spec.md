# Feature Specification: Cross-platform desktop app foundation + EQ-graph prototype

**Feature Branch**: `001-desktop-app-foundation`

**Created**: 2026-12-10

**Status**: Merged (PR #11)

Rollout: merged to master as PR #11 (engine, emulator, VM harness, Tauri prototype). Later
features 002 and 003 superseded parts of it; see the "Historical" notes in this folder.

**Input**: User description: "Cross-platform desktop app for the OctaPro amp (foundation + EQ-graph prototype)." The long-term goal is a fast, small desktop app for macOS, Linux and Windows that reproduces the layout, dark/green look and workflow of the original vendor Windows tuning app (all artwork redrawn by us), built on this project's protocol knowledge. This feature delivers only the foundation and a decision prototype, **built for Linux, macOS and Windows but tested on Linux only**: the device engine that the app will talk to, the emulated-device test path, a minimal app shell, a screenshot reference of the original app's screens (captured in the existing VM, kept local), the interactive EQ graph built twice (once per candidate UI technology), automated verification in the existing local emulator VM, and a decision report for the owner.

Background facts and the owner's decisions are recorded in [research.md](./research.md), so this folder stands on its own.

## Clarifications

### Session 2026-12-10

Answered by the spec agent from the owner's final decisions (non-interactive run).

- Q: Which Windows and macOS parts are in this feature? → A: (owner corrections, 2026-12-10) Build only: the app shell, both prototypes and the packaged engine are built and bundled for macOS and Windows by a build-only CI matrix using the frameworks' standard build/bundle steps; nothing is tested on macOS or Windows. Tests, VM scenarios and screenshots are Linux-only. Hard platform-specific work (Windows HID access method, macOS permissions, udev packaging, signing) is a documented follow-up. Wine in the VM is used only to run the original vendor app as a UI reference.
- Q: Should the EQ graph also show the channel's high-pass/low-pass crossover? → A: Yes, read-only: the drawn curve includes the channel's HPF/LPF as read from the amp; dragging crossover points is a later feature.
- Q: Should EQ edits follow channel link or bridge settings? → A: No; the prototype edits exactly the selected channel. Link/bridge behaviour is a later feature.
- Q: Which message format does the engine use? → A: JSON-RPC 2.0, one JSON object per line on standard input/output, with a separate format version number reported by the version request.
- Q: Where are the prototype metrics measured so the two are comparable? → A: Both in the same VM on the same virtual screen (software rendering), same scripted scenario; bundle sizes are measured from the Linux release builds.
- Q: Does this feature provision or build the VM? → A: No (owner correction). The existing local QEMU VM already has the emulated amp and wine; the harness is a thin start/sync/run wrapper. Build tools for our own app may be installed inside it only if missing; without network that step needs the owner.
- Q: What is the VM used for? → A: Exactly two things: (a) run our app on Linux against the emulated amp and take screenshots; (b) run the original vendor app under wine against the emulated amp and screenshot every screen, tab and dialog as a local-only UI reference for the clone.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Desktop shell can control the amp through a device engine (Priority: P1)

The future desktop app must not reimplement the amp protocol. Instead, the existing, fully tested protocol core runs as a separate background "device engine" process. The app sends it small, versioned messages ("read channel 3", "set EQ band 12 of channel 1 to +3 dB at 1 kHz, Q 4.3", "mute channel 5") and receives replies and live events (master volume and input source changes made with the remote knob, connection lost/restored).

**Why this priority**: Every later screen depends on this channel. Without it there is no app.

**Independent Test**: Start the engine on its own, feed it scripted messages, and check the replies and the exact device packets it produced against the existing golden packet tests, with a fake in-memory device (no hardware, no UI).

**Acceptance Scenarios**:

1. **Given** the engine is started with a fake device, **When** the client asks for its version and capabilities, **Then** it replies with the message-format version and the list of supported operations.
2. **Given** a connected (fake) device, **When** the client asks to read channel 1, **Then** the reply contains the decoded channel state (gain, delay, mute, phase, crossover, 31 EQ bands, speaker type).
3. **Given** a connected device, **When** the client asks to set an EQ band, **Then** the engine sends exactly the packet the existing CLI would send for the same values and replies with success.
4. **Given** a value outside the vendor app's range (for example EQ gain +15 dB), **When** the client asks to write it, **Then** the engine refuses with a clear error and sends nothing.
5. **Given** a connected device, **When** the remote knob changes the master volume, **Then** the client receives an event with the new level and input source within one keepalive interval.
6. **Given** a client sends a malformed or unknown message, **When** the engine reads it, **Then** it answers with a structured error and keeps running.

---

### User Story 2 - The engine can talk to the emulated amp through the Linux HID layer (Priority: P1)

The project tests everything against an emulated amp in a local virtual machine. That emulator appears to the operating system as a HID device node, which the current USB access method cannot see. The engine needs a second, selectable way to reach the device through the Linux HID layer (HID device nodes). The same idea is what Windows will need later (the built-in Windows HID driver owns the amp's control interface); that Windows variant is a documented follow-up, not part of this feature.

**Why this priority**: Without it nothing in this feature can be verified end to end.

**Independent Test**: Unit tests with a fake HID device layer (offline) prove the framing (report ID, 256-byte payload, request/response pairing, timeouts); an emulator run in the VM proves a real read and write round-trip.

**Acceptance Scenarios**:

1. **Given** the configuration selects the HID-layer access method, **When** the engine connects, **Then** it finds the amp's control interface by vendor/product ID and interface/usage (not the media-key interface), sends the mandatory session-open packet and reports "connected".
2. **Given** the emulated amp is running in the VM, **When** the CLI or engine reads channel 1 through the HID-layer method, **Then** the decoded block matches what the emulator serves.
3. **Given** no matching device, **When** the engine connects, **Then** it reports "device not found" without crashing.

---

### User Story 3 - The engine ships as one small, self-contained program (Priority: P1)

The app must bundle the engine so users do not install a language runtime. The engine is packaged as a self-contained program; it is built for all three operating systems (macOS and Windows by build-only CI jobs) and tested and measured on Linux.

**Why this priority**: The owner's main goals are "fast" and "small"; the packaged engine is the largest single part of the bundle.

**Independent Test**: Build the packaged engine for Linux, run it with a version request, and record disk size, compressed size, time to first reply and memory use.

**Acceptance Scenarios**:

1. **Given** a clean build machine, **When** the packaging command runs, **Then** a self-contained engine is produced that answers a version request without any installed language runtime.
2. **Given** the packaged engine, **When** the measurement script runs, **Then** it records size on disk, compressed size, time to first reply and resident memory in a machine-readable file.

---

### User Story 8 - Screenshot reference of the original app (Priority: P2)

To copy the original app's layout faithfully without copying any of its files, the original vendor Windows app is run under wine in the existing VM against the emulated amp, and a script walks through every screen, tab and dialog, taking a screenshot of each. The screenshots are proprietary and stay in a local-only, git-ignored folder. For each screen a short written analysis (words only: regions, controls, order, sizes and colours in plain terms) is added to the feature folder and feeds the shared UI layout contract.

**Why this priority**: The prototypes' layout depends on it, so it runs before them; it is not needed by the engine work.

**Independent Test**: Run the walk scenario in the VM: it must produce one screenshot per listed screen/tab/dialog in the local-only folder, nothing of it inside the repository's tracked files, and a written analysis entry per screen.

**Acceptance Scenarios**:

1. **Given** the VM with wine, the original app and the emulated amp, **When** the walk scenario runs, **Then** the original app connects to the emulated amp and a screenshot is saved for each screen, channel tab, panel and dialog in the walk list.
2. **Given** the screenshots, **When** the analysis is written, **Then** each screen has a words-only description and the EQ-graph region measurements used by the UI contract are taken from it.
3. **Given** the walk finished, **When** the repository is checked, **Then** no screenshot, vendor file or text dump from the original app is tracked or staged.

---

### User Story 4 - App shell starts, connects and shows the original look (Priority: P2)

A minimal desktop window starts the engine, shows the connection badge ("Disconnect" in red / "Connected" in green, as in the original app), the dark charcoal background with green accents, and hosts the EQ graph prototype. It stops the engine cleanly when closed.

**Why this priority**: It proves the shell-plus-engine architecture before any screen is built.

**Independent Test**: Launch the shell in the VM against the emulator; take a screenshot; check the badge turns green and that closing the window leaves no engine process behind.

**Acceptance Scenarios**:

1. **Given** the emulated amp is running, **When** the user starts the app, **Then** the badge shows "Connected" within 3 seconds.
2. **Given** the engine exits unexpectedly, **When** the shell notices, **Then** the badge shows "Disconnect" and the shell restarts the engine once.
3. **Given** the app is open, **When** the user closes the window, **Then** no engine process remains.

---

### User Story 5 - Interactive EQ graph, built in both candidate UI technologies (Priority: P2)

The user sees the EQ graph of the selected channel, as in the original app: a response curve over a logarithmic frequency axis (20 Hz – 20 kHz) with a ±12 dB grid, and 31 band points on the curve. Dragging a point up/down changes its gain, left/right changes its frequency, and the mouse wheel (or arrow handles next to the selected point, like the original's green arrows) changes its width (Q). The selected band's frequency, gain and Q are shown as numbers and can be typed. The curve redraws live while dragging, and the changes are sent to the amp. A channel selector (CH1–CH10) switches the graph to another channel's stored EQ. The same prototype is built twice, once in each candidate UI technology, with the same behaviour.

**Why this priority**: The EQ graph is the hardest and most performance-sensitive screen; it is the deciding test between the two UI technologies.

**Independent Test**: In the VM against the emulator, drive each prototype with scripted mouse actions, take screenshots, and compare the packets the emulator received with the packets the CLI builds for the same values.

**Acceptance Scenarios**:

1. **Given** the prototype is connected, **When** it opens, **Then** it shows the 31 points at the values read from the amp for CH1.
2. **Given** a band point, **When** the user drags it up by about 3 dB and releases, **Then** the curve follows the pointer while dragging and the last packet the amp receives for that band carries the released gain value.
3. **Given** a band point, **When** the user drags it sideways, **Then** the band's frequency changes, stays within 20 Hz – 20.6 kHz and is sent to the amp.
4. **Given** a selected point, **When** the user scrolls the mouse wheel, **Then** Q changes within 0.4–20 and the curve narrows or widens.
5. **Given** a drag at full mouse speed, **When** many movement events arrive, **Then** the prototype limits the packets sent (at most 30 per second per band, i.e. one per 33 ms) and always sends the final value.
6. **Given** the user types a value outside the range, **When** they confirm, **Then** the value is clamped to the range and the clamped value is sent.
7. **Given** the user switches to CH5, **When** the graph redraws, **Then** it shows CH5's bands read from the amp.

---

### User Story 6 - Automated verification in the emulator VM with screenshots (Priority: P2)

Because no real amp is connected and nothing may be merged without the owner's approval after full testing, every user-visible result of this feature is checked by a script that runs the app (or prototype) in the local virtual machine against the emulated amp on a virtual screen, performs scripted mouse/keyboard actions, captures screenshots into a git-ignored folder, and compares the emulator's packet log with the packets the CLI builders produce.

**Why this priority**: It is the owner's approval gate and is used by every other story; it is built early.

**Independent Test**: Run the harness with only the CLI (no app) against the emulator: it must start the VM services, read a channel, capture a screenshot of the virtual screen and produce a pass/fail summary.

**Acceptance Scenarios**:

1. **Given** the VM is running, **When** the harness is started with a scenario name, **Then** it copies the needed files in, starts the virtual screen and the emulated amp, runs the scenario and copies screenshots and logs back into the git-ignored output folder.
2. **Given** a scenario finished, **When** its packet log is compared with the expected builder output, **Then** the harness prints "match" or lists the differing packets and fails.
3. **Given** the VM is not running or unreachable, **When** the harness starts, **Then** it stops with a clear message telling what to start, and does not touch the host's own HID system.

---

### User Story 7 - Decision report for the owner (Priority: P3)

The owner receives a short report comparing the two EQ-graph prototypes: bundle size, start time to first drawn graph, memory at idle and while dragging, CPU while dragging, screenshots of both, how faithful each looks to the original, build effort per operating system, and a recommendation. The owner picks the UI technology from it.

**Why this priority**: It is the deliverable that unblocks the next features, but it depends on all the others.

**Independent Test**: The report exists in the feature folder, every number in it comes from a measurement file produced by the harness, and every screenshot it refers to was produced by the harness.

**Acceptance Scenarios**:

1. **Given** both prototypes were measured, **When** the report is generated, **Then** it shows the same metrics for both side by side with the measurement date and environment.
2. **Given** the report, **When** the owner reads it, **Then** it ends with a recommendation and the open risks, and asks for a decision.

---

### Edge Cases

- The amp (or emulator) disappears mid-drag: writes fail with a "disconnected" event; the graph keeps the user's values; on reconnect the graph re-reads the channel rather than replaying stale writes.
- Two amps attached: the engine uses the configured device index and reports how many were found.
- On Linux both access methods may be available; the configured one wins; the default stays the current USB method so the CLI behaviour does not change.
- A packet is not answered within the timeout: the engine reports a timeout error for that request only and keeps the session.
- The shell starts an engine that speaks an incompatible message-format version: the shell refuses to continue and shows the version mismatch.
- The engine's output contains a line that is not a valid message (for example a stray log line): the shell ignores it and logs it; engine diagnostics go to a separate stream.
- A packet to channel 0 that is forbidden (real-time DSP write or channel flag, which would switch the input source or factory-reset the amp) must be impossible through the message interface, exactly as in the CLI.
- Two EQ points dragged onto the same frequency: both remain selectable (the one on top wins the pointer; a band list/selector allows picking the other).
- Display scaling: the prototype window has a fixed logical size of 1280×800 and renders sharply at any device-pixel ratio; resizable layouts are a later feature.
- The emulator's log already exists in a place the root-run emulator cannot write: the harness removes or relocates it before starting (known VM gotcha).
- The original app does not connect on its own: the walk clicks its connection badge once (known VM gotcha); keyboard focus in the original app is unreliable, so the walk uses mouse actions.
- A dialog of the original app would change the emulated amp's state (for example factory reset or firmware upgrade): the walk only opens such dialogs and cancels them; it never confirms them.

## Requirements *(mandatory)*

### Functional Requirements

**Device engine and message interface**

- **FR-001**: The device engine MUST run as a separate process controlled through a versioned JSON-RPC 2.0 message interface, one message per line over its standard input/output, documented in a contract file in this folder.
- **FR-002**: The interface MUST support at least: version/capabilities, connect (with access-method choice), disconnect, status, read channel (1–10), read master block, write EQ band (frequency, gain, Q), write channel gain, mute, phase, EQ bypass, EQ reset (one channel), write HPF/LPF, write master volume, and a live event subscription for master volume/input source and connection state.
- **FR-003**: Every write MUST be produced by the existing, tested packet builders, with the vendor app's value ranges and the channel-0 safety rules enforced; the engine MUST NOT contain a second copy of any packet layout.
- **FR-004**: Every request MUST receive exactly one reply carrying the request's ID, either a result or a structured error (error code + message); events MUST be distinguishable from replies.
- **FR-005**: The engine MUST keep the device session alive with the existing keepalive timing and MUST serialise keepalives with requests so they never interleave.
- **FR-006**: Engine diagnostics MUST NOT be written to the message stream.
- **FR-007**: The engine MUST exit cleanly (closing the device) when its input closes or on a shutdown request.

**HID-layer access method**

- **FR-008**: The project MUST gain an additional device access method that reaches the amp's control interface through the Linux HID layer (HID device nodes), selectable via the existing transport configuration and the CLI's transport option; the existing USB and Bluetooth methods MUST keep working unchanged and USB MUST remain the default.
- **FR-009**: The HID-layer method MUST select the control interface (not the media-key interface of the same device) and MUST send the session-open packet on connect, like the USB method.
- **FR-010**: The design MUST keep the access method replaceable per operating system so a Windows variant using only the built-in HID functions (never a driver replacement) can be added later; that variant is documented, not built, in this feature.
- **FR-011**: (Moved out of this feature: the Windows configuration-file location belongs to the Windows HID follow-up F-005 in plan.md.)

**Packaged engine**

- **FR-012**: The engine MUST be packaged as a self-contained program that runs without an installed language runtime, built for Linux, macOS and Windows; only the Linux build is run, tested and measured (macOS/Windows builds come from build-only CI jobs).
- **FR-013**: A measurement step MUST record the packaged engine's size on disk, compressed size, time to first reply and resident memory to a machine-readable file.

**App shell and EQ-graph prototypes**

- **FR-014**: A minimal desktop shell MUST start the packaged engine, check the message-format version, show the connection badge, host the EQ graph prototype and stop the engine on exit.
- **FR-015**: The EQ graph MUST show a logarithmic frequency axis 20 Hz–20 kHz with decade/third-octave grid lines, a ±12 dB gain grid, the combined response curve and 31 draggable band points; dragging vertically changes gain, horizontally changes frequency; wheel/handles change Q; the selected band's values are shown and editable as numbers.
- **FR-016**: The response curve MUST be computed from the band values with standard peaking-filter maths so that the drawn curve reflects what was set, and MUST include the channel's HPF/LPF (type, slope, frequency) as read from the amp; crossover points are not draggable in this feature.
- **FR-016a**: EQ edits MUST apply only to the selected channel; channel link and bridge are ignored by the prototypes.
- **FR-017**: While dragging, the prototype MUST redraw continuously and MUST limit outgoing writes to at most 30 per second per band (one per 33 ms), always sending the final value on release.
- **FR-018**: The EQ graph prototype MUST be built twice, once in each candidate UI technology, with identical behaviour and the same dark charcoal/green visual style.
- **FR-019**: All visual assets MUST be drawn by this project; no image, icon, style sheet or text dump from vendor files may be copied (constitution Principle I).

**Verification and decision**

- **FR-020**: An automated harness, a thin start/sync/run wrapper over the existing local VM (no VM provisioning or image building), MUST run the CLI, the shell and each prototype inside the local emulator VM against the emulated amp on a virtual screen, drive them with scripted input, store screenshots and logs in a git-ignored folder, and compare the emulator's packet log with the expected builder output.
- **FR-021**: The harness MUST never run the emulator on the host machine; it MUST stop with a clear message when the VM is unavailable.
- **FR-022**: Size, start time, memory and CPU for both prototypes MUST be measured by script, in the same VM, virtual screen and scripted scenario for both, and written to machine-readable files; the decision report MUST be generated from those files and reference the harness screenshots.
- **FR-023**: Any step that cannot run without the owner (for example installing packages in the VM when it has no network access) MUST be listed as such and not silently skipped.
- **FR-024**: All new Python code MUST pass the project's quality gate (lint, types, offline tests); all new app code MUST have its own automated build/test command documented in the feature's quickstart.
- **FR-025**: A scripted walk MUST run the original vendor app under wine in the existing VM against the emulated amp and screenshot every screen, channel tab, panel and dialog in a walk list into a local-only, git-ignored folder; dialogs that change device state are only opened and cancelled.
- **FR-026**: For each walked screen a words-only UI-structure analysis MUST be written to the feature folder; it MUST NOT contain images, copied strings dumps or other vendor material, and the EQ-graph layout numbers in the UI contract MUST be derived from it.
- **FR-027**: A build-only CI matrix (Linux, macOS, Windows) MUST compile and bundle the app shell, both prototypes and the packaged engine with each framework's standard build/bundle steps on native runners; these jobs MUST NOT run tests or scenarios, and MUST NOT require platform-specific implementation work beyond the frameworks' own configuration.

### Key Entities

- **Device engine**: background process that owns the device connection; has a state (disconnected, connecting, connected), an access method, and a message-format version.
- **Request / Reply / Event**: messages on the interface; a request has an ID, a method and parameters; a reply echoes the ID with a result or an error; an event has a name and data and no ID.
- **Channel state**: decoded state of one output channel (gain, delay, mute, phase, speaker type, HPF/LPF, 31 EQ bands, EQ bypass).
- **EQ band**: band number 1–31, frequency (Hz), gain (dB), Q.
- **Access method**: USB (current), HID layer (new; Linux, used with the emulator), Bluetooth (existing, not used by the app in v1).
- **Scenario run**: one harness execution: name, target (CLI/engine/shell/prototype A/prototype B/original app), screenshots, packet log, comparison result, metrics.
- **Measurement**: metric name, value, unit, target, environment, date.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of the EQ, gain, mute, phase, bypass, reset, crossover and master writes sent through the message interface are byte-identical to the CLI's packets for the same values (checked by unit tests and by the emulator log comparison).
- **SC-002**: The packaged engine answers its first request in under 1 second on the development machine and is under 40 MB on disk (earlier measurement: about 30 MB, 0.2 s).
- **SC-003**: Each prototype shows the populated EQ graph within 3 seconds of launch in the VM, including engine start and the first channel read.
- **SC-004**: While a point is dragged, the curve visibly follows the pointer without stutter (at least 30 redraws per second measured in the VM) and the amp receives the released value within 100 ms of release.
- **SC-005**: Idle CPU of each prototype (shell plus engine, connected, no interaction) stays under 3% of one core; memory at idle and while dragging is measured and reported.
- **SC-006**: Every harness scenario produces at least one screenshot per scripted step and a pass/fail packet comparison; all scenarios pass before the owner is asked for approval.
- **SC-007**: The decision report compares both prototypes on at least: bundle size, start time, idle memory, memory and CPU while dragging, visual faithfulness (screenshots, compared with the original-app reference), build steps on Linux and expected effort for Windows/macOS; every number traces to a measurement file.
- **SC-008**: The CLI's existing offline tests stay green and the new code adds offline tests for the HID-layer method, the message interface (golden request/reply files) and the response-curve maths.
- **SC-009**: The build-only matrix definition covers all three operating systems for the shell, both prototypes and the engine, and passes a static workflow check locally; its first real run happens on the first push the owner approves.

## Assumptions

- **Owner decisions (2026-12-10, final)**: app = desktop shell + the existing Python protocol core as a packaged background engine; a native port of the protocol is deferred. UI technology is undecided between a web UI inside the shell and a native declarative UI toolkit; this feature builds the EQ graph in both and ends with a report. v1 of the full app (later features) is USB only and is tested on Linux only (owner correction 2026-12-10), Bluetooth in v2, no firmware-update screen. Builds are unsigned at first. App code lives in this repository under `app/`. See [research.md](./research.md) for the named technologies.
- Only the EQ graph and the connection badge are built here; the other screens (channel strips, crossover panel, routing matrix, delay panel, presets, source panels, options menu) are later features.
- This feature builds for all three operating systems (macOS/Windows via build-only CI, using only what the frameworks provide) and tests and measures on Linux in the existing VM only. Signing, notarisation, installers polish, udev-rule packaging, macOS permission plumbing, the Windows HID access method and any macOS/Windows testing are later features listed in plan.md.
- No real amp is connected; all verification uses the emulated amp in the local VM. Hardware behaviour is recorded as unverified until the owner confirms it.
- The existing local VM already has the emulated amp, wine and the original app set up (local-only, outside the repository); it is reused as is. Installing build tools for our own app inside it may need network access; if the VM has none, the step is listed as needing the owner.
- The constitution currently only defines the Python quality gate; amending it for the app's own checks and build-only macOS/Windows CI jobs is proposed to the owner, not done here.
- The development machine has 4 cores; heavy builds run one at a time.
