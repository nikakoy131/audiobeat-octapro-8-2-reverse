# Feature Specification: Dialogs of the desktop app

**Feature Branch**: `003-app-dialogs`

**Created**: 2026-12-11

**Status**: Merged (PR #15)

Rollout: merged to master as PR #15 (dialogs). Public-repo review: `review.md`.

**Input**: User description: "Dialogs of the desktop app: Route matrix, Option, Bridge, Save/Call presets (and channel-link dialog if the original has one)."

Builds on feature 002 (main mixer window: Tauri 2 web UI, Python engine sidecar, VM harness with
fidelity comparison). Feature 002 drew the top-bar buttons Route, Option, Bridge, Save and Call
as inactive; this feature makes them work like the original vendor app, and adds every other
dialog the original opens from its main window. All facts and owner decisions needed are copied
into [research.md](./research.md), so this folder stands on its own.

## Clarifications

### Session 2026-12-11

Answered by the spec agent from the owner's final decisions (non-interactive run).

- Q: How does the user edit a matrix cell? → A: A click selects the cell and opens it for typing with the current value selected; Enter or clicking elsewhere confirms; Escape reverts; no mouse-wheel stepping (as in the original walk).
- Q: Does Import ask for an extra confirmation before it overwrites the amp's current values? → A: No; choosing the file in the system dialog is the confirmation, as in the original; the dialog then shows the progress and the result.
- Q: Which file name and folder does Export suggest? → A: The file name `octapro-preset.dat` in the user's documents folder (or the folder used last in this session); the user can change both.
- Q: What does Software Version show? → A: This app's version and, in brackets, the engine version, for example "0.3.0 (engine 0.3.0)"; never the vendor tool's version.
- Q: What happens to an open matrix or dialog when the connection drops and comes back? → A: The matrix stays open and is redrawn from the fresh read after reconnect; an open dialog stays open and its actions work again once connected; session-only states return to the original's defaults on every new connect.

## User Scenarios & Testing *(mandatory)*

The user is the owner of the amplifier who tunes a car audio system from a computer. With feature
002 they can do a full tuning session in the main window, but they still need the vendor tool or
the command line to route inputs to outputs, bridge CH7 with CH8, store and recall the amp's six
preset memories, save a tuning to a file, change the input sensitivity or check the firmware
version. This feature closes that gap so the app replaces the vendor tool for everything the
project's protocol knowledge covers.

What the original main window opens (from the reference walk through every screen):

| Opened by | What opens | In this feature |
|---|---|---|
| Route (top bar pill) | Routing matrix that replaces the EQ section and the HPF/LPF panels in place | yes |
| Option (top bar) | Menu: Language ▸ (English, Ukrainian), Factory Reset, Sensitivity, Noise gate threshold, Firmware Version, Software Version | yes, except Factory Reset (shown disabled) and the Ukrainian language (shown disabled, follow-up) |
| Bridge | Bridge dialog (warning, "CH7 Bridges with CH8" check box, OK / Cancel) | yes |
| Save | Save dialog (M1..M6, Export to a computer file) | yes |
| Call | Load dialog (M1..M6, Import from a computer file) | yes |
| EQ RST button | Reset choice for the current channel or all channels (seen in the 2026-12-09 differential session) | yes; its look is captured from the original first |
| Link>> label | Nothing (no link dialog in the original) | no dialog; link stays the 002 check boxes |
| Firmware upgrade | Hidden in the original (menu entry never shown) | never built |

### User Story 1 - Route inputs to outputs with the matrix (Priority: P1)

The user clicks the Route pill in the top bar. As in the original, the pill lights up and the EQ
section and HPF/LPF panels are replaced by a matrix: 14 input columns (IN-1..IN-6, BT-L, BT-R,
UDISK-L, UDISK-R, OPT-L, OPT-R, USB-L, USB-R) by 10 output rows (CH1..CH10), each cell a level
from 0 to 100 (left inputs in orange, right inputs in blue), with an RST button at the top right.
The values are the routing the amp reports. The user clicks a cell, types a new level and
confirms; the amp's routing for that output changes. Clicking Route again brings back the EQ
section. The channel strips and car panel stay visible and usable throughout.

**Why this priority**: Routing decides which input reaches which speaker; without it a new
installation cannot be set up from the app.

**Independent Test**: In the VM against the emulated amp, open the matrix, edit cells in two
output rows under two different low sources, close and reopen the matrix; screenshot each step,
compare packets with the command-line tool's packets for the same edits, and check the reopened
matrix shows the emulator's new values.

**Acceptance Scenarios**:

1. **Given** the app is connected, **When** the user clicks Route, **Then** the pill is lit, the
   matrix replaces the EQ section and filter panels, and every cell shows the level the amp
   reports for that output and input.
2. **Given** the low source is High Level, **When** the user sets CH3's IN-3 cell to 40 and
   confirms, **Then** exactly one routing packet for CH3 is sent, equal to the command-line
   packet that changes CH3's high-level input 3 to 40 % and keeps every other byte of the row as
   read.
3. **Given** the low source is Low Level, **When** the user edits an IN column cell, **Then** the
   low-level input bank of that output is changed instead (as the original does).
4. **Given** a typed value outside 0..100 or not a number, **When** confirmed, **Then** a number
   outside the range is clamped to 0..100 before sending, and non-numeric text reverts the cell
   without sending.
5. **Given** the matrix shows edited values, **When** the user clicks Route twice (close, open),
   **Then** the matrix shows the values read back from the amp, including the edits.
6. **Given** the matrix is open, **When** the user changes a fader, mute or delay in the strip row,
   **Then** that works exactly as with the EQ section shown.

---

### User Story 2 - Save and recall the amp's preset memories (Priority: P1)

The user clicks Save. A small modal dialog in the original's grey skin opens with "Save as
built-in sound effects:" and six buttons M1..M6 (the amp's active memory highlighted blue), and
"Save as a computer file:" with an Export button. Clicking M3 stores the current tuning in the
amp's memory 3. Later the user clicks Call; the Load dialog shows the same six buttons and an
Import button; clicking M3 recalls memory 3 and the whole window shows the recalled values.

**Why this priority**: Preset memories let the owner keep several tunings (for example "daily"
and "show") and switch between them; the remote control also uses them.

**Independent Test**: In the VM, save to M3, change a channel level, recall M3; screenshot each
step, compare packets with the command-line packets, and check that the window shows the level
from before the change (the emulated amp restores it).

**Acceptance Scenarios**:

1. **Given** the amp reports memory 2 as active, **When** the user opens Save or Call, **Then**
   M2 is highlighted.
2. **Given** the Save dialog, **When** the user clicks M3, **Then** the save packet for memory 3
   is sent, the dialog closes and the next opening highlights M3.
3. **Given** the Load dialog, **When** the user clicks M3, **Then** the recall packet for memory 3
   and then the link-reset packet are sent (as the original does), the dialog closes, all channel
   and master values are read again and redrawn, and the link check boxes are cleared.
4. **Given** either dialog, **When** the user clicks the close button, **Then** the dialog closes
   and nothing is sent.

---

### User Story 3 - Bridge CH7 with CH8 (Priority: P2)

The user clicks Bridge. The dialog explains that using bridge clears the existing links and shows
one check box "CH7 Bridges with CH8" (showing the bridge state of this session) with OK and
Cancel. Ticking the box and pressing OK bridges the pair; unticking and OK removes the bridge.

**Why this priority**: Needed only for installations with a bridged subwoofer amplifier output.

**Independent Test**: In the VM, link CH1 with CH2, then bridge, then unbridge; screenshot each
step and compare the packets with the command-line bridge command (link reset first, then the
bridge table).

**Acceptance Scenarios**:

1. **Given** no bridge, **When** the user ticks the box and presses OK, **Then** the link-reset
   packet and then the bridge-on packet are sent, the dialog closes and every link check box in
   the strip row is cleared.
2. **Given** a bridge, **When** the user unticks the box and presses OK, **Then** the link-reset
   packet and the bridge-off packet are sent.
3. **Given** the dialog, **When** the user changes the box and presses Cancel or the close button,
   **Then** nothing is sent and the bridge state is unchanged.
4. **Given** the box state equals the current bridge state, **When** the user presses OK, **Then**
   nothing is sent.

---

### User Story 4 - Option menu: sensitivity, noise gate, versions, language (Priority: P2)

The user clicks Option. A grey menu opens below it with the original's six entries. Language
opens a sub-menu with English (active) and Ukrainian (visibly disabled). Factory Reset is
visibly disabled and does nothing. Sensitivity opens a dialog with three exclusive check boxes
(6 V, 20 V, 36 V); ticking one sets the amp's input sensitivity. Noise gate threshold opens the
original's dialog ("keep the volume to minimum", an ON/OFF box, the threshold field, Get and Set);
Get asks the amp to measure and shows the threshold it reports, Set stores the typed threshold,
the ON/OFF box switches the gate. Firmware Version shows the amp's firmware text; Software
Version shows this app's version.

**Why this priority**: Rarely used settings, but needed to replace the vendor tool completely.

**Independent Test**: In the VM, open the menu and each dialog, change sensitivity twice, Get /
Set the noise gate and toggle it, open both version dialogs, click the disabled entries;
screenshot each step and compare packets with the command-line packets; check no factory-reset
packet appears.

**Acceptance Scenarios**:

1. **Given** the menu is open, **When** the user clicks Factory Reset or Ukrainian, **Then**
   nothing happens and nothing is sent; the entries look disabled and their tooltip says why.
2. **Given** the Sensitivity dialog shows 6 V ticked, **When** the user ticks 20 V, **Then** only
   20 V is ticked and the sensitivity packet for 20 V is sent.
3. **Given** the Noise gate dialog, **When** the user clicks Get, **Then** the measure packet is
   sent, the master state is read and the field shows the threshold the amp reports (−88.0 on
   the emulator's seed state).
4. **Given** the Noise gate dialog, **When** the user types −80 and clicks Set, **Then** the
   threshold packet for −80.0 dB is sent; a non-numeric value reverts the field and sends nothing;
   a value outside the accepted range is clamped before sending.
5. **Given** the Noise gate dialog shows ON, **When** the user clicks the box, **Then** it shows
   OFF and the gate-off packet is sent.
6. **Given** the app is connected, **When** the user opens Firmware Version, **Then** the dialog
   shows the firmware text the amp reported on connect; Software Version shows the app's version.
7. **Given** the menu is open, **When** the user presses Escape or clicks outside it, **Then** it
   closes; dialogs close only with their close button, Cancel or their action (as the original).

---

### User Story 5 - EQ reset of the current channel or all channels (Priority: P2)

Feature 002 made the EQ RST button reset the selected channel at once. The original opens a small
choice instead: reset the current channel or all channels. This feature adds that dialog, copied
from the original's look (captured in the VM without confirming it).

**Why this priority**: Prevents an accidental reset and adds the "all channels" reset the
original offers.

**Independent Test**: In the VM, press RST and cancel, press RST and choose current, press RST and
choose all; screenshot each and compare packets.

**Acceptance Scenarios**:

1. **Given** CH1 is selected, **When** the user presses RST and cancels, **Then** nothing is sent.
2. **Given** CH1 is selected, **When** the user chooses the current channel, **Then** the reset
   packet for CH1 is sent and CH1 is read again.
3. **Given** any channel is selected, **When** the user chooses all channels, **Then** the
   all-channels reset packet is sent and all ten channels are read again.

---

### User Story 6 - Export and import a preset file (Priority: P3)

From the Save dialog the user clicks Export; the system's own save-file dialog opens with the
preset file type; the app writes the amp's current tuning as a preset file in the project's
known format. From the Load dialog the user clicks Import, picks a preset file, and the app
applies every per-channel value the format carries (gain, delay, HPF, LPF, speaker type, 31 EQ
bands; routing is not applied, as with the command-line import), then reads everything again.

**Why this priority**: Backup and sharing of tunings; less frequent than the amp's memories.

**Independent Test**: In the VM, export to a file, change two channel values, import the file;
screenshot each step (including the system file dialog), check the exported file parses, and
compare the import packets with the command-line import packets for the same file.

**Acceptance Scenarios**:

1. **Given** the Save dialog, **When** the user exports to a new file, **Then** a valid preset
   file of the known size is written with the ten channels as read from the amp, and the dialog
   reports success.
2. **Given** the Load dialog, **When** the user imports a valid file, **Then** the packets sent
   equal the command-line import packets for that file in order, and afterwards the window shows
   the file's values.
3. **Given** an unreadable or invalid file, **When** imported, **Then** an error message is shown
   in the dialog and nothing is sent.
4. **Given** the system file dialog, **When** the user cancels it, **Then** nothing is written or
   sent.

---

### User Story 7 - Looks like the original, verified with screenshots (Priority: P1)

Every dialog and the matrix view are checked by scripted scenarios in the local virtual machine
against the emulated amp, with a screenshot after every step, and compared with the original's
reference screenshots (positions of the listed elements within the tolerance, and the per-region
pixel score). All drawing is our own.

**Why this priority**: It is the owner's approval gate: nothing is pushed until the owner has seen
the run.

**Independent Test**: Run all scenarios of features 002 and 003 in the VM; every scenario passes
its packet comparison and the fidelity comparison reports every listed dialog element within
tolerance or as a deliberate difference.

**Acceptance Scenarios**:

1. **Given** the full run, **When** it finishes, **Then** each scenario has one screenshot per
   scripted step, a packet comparison result and a line in the summary page.
2. **Given** the fidelity comparison for each dialog baseline, **When** our screenshot and the
   reference are measured, **Then** every listed element is within tolerance or listed as a
   deliberate difference, and a per-region pixel score is reported.
3. **Given** the repository after the run, **When** it is checked, **Then** no reference
   screenshot or other vendor material is tracked or staged.

---

### Edge Cases

- The connection drops while a dialog is open: the dialog stays open, its action buttons ignore
  clicks until connected again (nothing is queued) and then work again; the close button still
  works. Session-only states return to the original's defaults on every new connect. Export and
  Import report "not connected".
- The connection drops during an import: the import stops at the failing packet, the dialog
  shows how many packets were sent, and after reconnect everything is read again; nothing is
  replayed.
- The matrix is open when the amp reconnects: the matrix is redrawn from the fresh read.
- A matrix edit while a different cell is being typed into: the first cell's value is confirmed
  (or reverted if invalid) before the second cell is selected, as with the EQ table.
- Preset recall restores per-channel values but not mute, EQ bypass or routing (protocol fact);
  the app re-reads everything, so the window shows what the amp now reports, and session-only
  states (EQ bypass, links) are reset to their defaults because the recall clears the links.
- The amp's active-memory value is outside 1..6 (unknown): no M button is highlighted.
- Bridge while links exist: the links are cleared (the dialog text warns about it), as the
  original does.
- States the amp does not report back (bridge, sensitivity, noise-gate on/off, links): the dialogs
  start with the original's defaults (no bridge, 6 V, gate ON) after each connect and then show what
  the user set in this session; their controls carry the "not read back from the amp" tooltip.
- The original's file dialog also lists a second preset file type that is not understood: this app
  accepts only the known preset format.
- Matrix RST: works as the original's matrix RST only if what the original sends was captured and
  can be produced by the existing routing writes; otherwise it is drawn but inactive and listed as
  a deliberate difference.
- Safety: no control in this feature can send a factory reset, a firmware-update command, a
  real-time DSP write to channel 0 or a channel flag to channel 0.

## Requirements *(mandatory)*

### Functional Requirements

**Common dialog behaviour**

- **FR-001**: Every dialog MUST be a modal panel drawn inside the main window like the original
  (grey body, dark-blue title bar with title text and a close button), at the original's position
  and size within the tolerance of the UI contract; while it is open the rest of the window
  ignores input; it closes only with its close button, Cancel or its action.
- **FR-002**: The Option menu and the Language sub-menu MUST open below their button like the
  original, highlight the hovered entry, and close on Escape, on a click outside or after an
  entry is chosen. (Deliberate difference: our Language sub-menu opens to the left, see
  `opt_lang_menu` in `app/shared/layout.json`.)
- **FR-003**: All artwork and text styling of dialogs, menus and the matrix MUST be our own; no
  image may be copied or traced from vendor files or screenshots. Dialog texts may carry the
  original's functional meaning in our own wording.
- **FR-004**: While disconnected, dialog actions that would talk to the amp MUST do nothing (no
  queue), and the dialog MUST say "not connected".

**Route matrix**

- **FR-005**: The Route pill MUST toggle between the EQ view and the matrix view; the matrix MUST
  occupy the region of the EQ section and HPF/LPF panels, with 14 columns and 10 rows labelled as
  in the original, left inputs orange and right inputs blue, and the selected cell highlighted.
- **FR-006**: Matrix values MUST be the routing levels the amp reports for each output; the IN-1..
  IN-6 columns MUST show and edit the input bank that matches the selected low source (High Level →
  high-level bank, Low Level → low-level bank; Optical and USB audio as observed in the original,
  research.md).
- **FR-007**: Confirming a cell MUST send one routing write for that output that changes only the
  edited input level and keeps every other byte of the row as last read from the amp; values are
  clamped to 0..100; invalid text reverts without sending. A click opens the cell for typing with
  its value selected; Enter or a click elsewhere confirms; Escape reverts.
- **FR-008**: The matrix RST button MUST behave as the original's matrix RST if, and only if, the
  original's behaviour was captured and every packet it sends can be produced by the existing
  routing writes; otherwise it MUST be drawn inactive and listed as a deliberate difference.

**Presets**

- **FR-009**: Save and Call MUST open their dialogs with six memory buttons M1..M6, the amp's active
  memory highlighted, and Export / Import buttons.
- **FR-010**: A memory button in Save MUST send the save for that memory; in Load it MUST send the
  recall followed by the link reset, then re-read the master and all channels and redraw; both
  dialogs close after a memory action (Export and Import keep the dialog open to show their result).
- **FR-011**: Export MUST open the system's save-file dialog filtered to the preset file type and
  write the ten channels as read from the amp in the known preset file format; Import MUST open the
  system's open-file dialog, validate the file, and send exactly the command-line import's packets
  for it (routing excluded) without a further confirmation, showing progress and the result, then
  re-read everything. Export suggests `octapro-preset.dat` in the documents folder (or the folder
  used last in this session).

**Bridge**

- **FR-012**: The Bridge dialog MUST show the warning text, the "CH7 Bridges with CH8" box (session
  state) and OK / Cancel; OK with a changed box MUST send the link reset then the bridge packet for
  the new state and clear the link check boxes; OK without change and Cancel send nothing.

**Option menu**

- **FR-013**: The Option menu MUST list Language ▸, Factory Reset, Sensitivity, Noise gate
  threshold, Firmware Version and Software Version in the original's order.
- **FR-014**: Language MUST offer English (active) and Ukrainian (disabled, follow-up); Factory
  Reset MUST be disabled and unreachable: no code path, engine operation or packet for it exists.
- **FR-015**: Sensitivity MUST offer three exclusive choices 6 V / 20 V / 36 V and send the
  sensitivity packet for the ticked one.
- **FR-016**: The noise gate dialog MUST offer Get (measure packet, then read the master state and
  show its threshold), Set (send the typed threshold, clamped to the accepted range) and ON/OFF
  (send the gate on/off packet); the dialog keeps the original's caution text.
- **FR-017**: Firmware Version MUST show the firmware text read from the amp on connect; Software
  Version MUST show this app's version followed by the engine version in brackets.

**EQ reset**

- **FR-018**: The EQ RST button MUST open the reset choice (current channel, all channels, cancel)
  with the original's look; current sends the single-channel reset and re-reads that channel; all
  sends the all-channels reset and re-reads all ten channels.

**Engine and safety**

- **FR-019**: Every packet MUST be produced by the project's existing tested builders and helpers
  through the versioned engine interface; new engine operations MUST be added additively to the
  engine contract, accept the dry-run flag where they send, and be covered by golden transcripts.
- **FR-020**: The app MUST NOT be able to send a factory reset, a firmware-update command, a
  real-time DSP write to channel 0, or a channel flag to channel 0 other than master mute.
- **FR-021**: The engine MUST report each channel's routing levels with the channel state so the
  matrix and read-modify-write use the amp's current row.

**Verification and housekeeping**

- **FR-022**: Each user story MUST have a VM scenario that drives the app against the emulated amp
  with scripted mouse actions, a screenshot after every step, packet comparison with the builders,
  and read-back checks against the emulator's state where the amp reports the value.
- **FR-023**: A fidelity comparison MUST measure the listed elements of every built dialog, menu and
  the matrix view against the original's reference screenshots (rectangles within tolerance plus
  per-region pixel scores); missing baselines (the EQ reset choice, matrix details) MUST first be
  captured from the original in the VM without confirming any dialog that changes device state;
  reference screenshots stay local and are never committed.
- **FR-024**: The existing feature-002 scenarios MUST keep passing (the EQ scenario updated for the
  RST dialog), and the app MUST still build for Linux, macOS and Windows in the build-only matrix.

### Key Entities

- **Dialog state**: which dialog or menu is open (none, option menu, language sub-menu,
  sensitivity, noise gate, firmware version, software version, bridge, save, load, EQ reset), its
  pending inputs and its last message.
- **Routing matrix**: per output channel the 29-byte row as read and the decoded levels per input;
  the view state (EQ or matrix) and the selected cell.
- **Session settings**: values the amp does not report back (bridge, sensitivity, noise-gate on/off,
  links), with the original's defaults after each connect.
- **Preset memory**: slot 1..6; the active slot reported by the amp.
- **Preset file**: the known preset format (header plus ten channel blocks), written by Export and
  read by Import.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can route inputs, bridge, save and recall a memory, export and import a file,
  set sensitivity and the noise gate, read both versions and reset the EQ in one session without
  any other tool.
- **SC-002**: 100% of the packets the app sends in the scenarios are byte-identical to the builders'
  packets for the same values; no factory-reset packet, no channel-0 DSP write and no channel-0
  channel flag appears in any scenario log.
- **SC-003**: Every dialog opens within 300 ms of the click in the VM; a preset recall shows the
  recalled values within 2 seconds.
- **SC-004**: After a matrix edit or preset recall, 100% of the values the window shows equal the
  values the emulated amp reports on read-back.
- **SC-005**: Every listed dialog element is within 4 logical pixels of its reference position and
  size, or appears in the documented list of deliberate differences (no more than 6 new entries).
- **SC-006**: Every scenario produces at least one screenshot per scripted step and passes; the
  owner can review all screenshots of the run in one summary page.
- **SC-007**: The project's existing offline tests stay green and the new engine operations and UI
  logic add offline tests.

## Assumptions

- **Owner decisions (2026-12-11, final)**: usable desktop app (Linux tested; macOS and Windows
  build-only); dialogs the original opens from its main window, same layout, skin and workflow, our
  own assets; web UI in Tauri 2 with the Python engine, additive engine contract, existing builders
  only, golden transcripts; the emulator is stateful (writes show on read-back); dangerous actions
  (factory reset, firmware upgrade) never implemented or reachable; preset file import/export is
  included because the original's Save and Load dialogs open them; tests only on Linux in the VM
  with screenshots; original-app dialogs that change device state are never confirmed; builds on
  the host; nothing is pushed until the owner has seen the run. See research.md Part B.
- The original has no channel-link dialog: clicking "Link>>" opens nothing (reference walk), so the
  feature-002 link check boxes stay as they are.
- The original's firmware-upgrade menu entry is created hidden and never shown; it is out of scope
  and never built.
- Language switching (Ukrainian texts) belongs to the settings/preferences follow-up; the entry is
  drawn disabled.
- Whether Save/Load dialogs close after a memory click cannot be observed without confirming a
  state-changing dialog in the original; this app closes them (our choice, recorded in research).
- The accepted noise-gate threshold range is not known from the original; the app accepts −100..0
  dB (our choice, not a protocol claim).
- The input bank edited by the IN columns with Optical or USB audio selected, and the matrix RST
  behaviour, are captured from the original in the VM before the matrix is built; until then the
  working default is: High Level → high-level bank, every other source → low-level bank; RST
  inactive.
- No real amp is connected; all verification uses the emulator in the local VM. Hardware behaviour
  of bridge, sensitivity, noise gate and presets is recorded as unverified until the owner confirms
  it.
