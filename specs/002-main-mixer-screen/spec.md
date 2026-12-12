# Feature Specification: Main mixer window of the desktop app

**Feature Branch**: `002-main-mixer-screen`

**Created**: 2026-12-11

**Status**: Merged (PR #12)

Rollout: merged to master as PR #12 (main mixer window). Public-repo review: `review.md`.

**Input**: User description: "Main mixer window of the desktop app: a usable app that copies the original vendor app's main window (Tauri 2 web UI + Python sidecar engine)."

Builds on feature 001 (desktop app foundation: device engine, Linux HID-layer access to the
emulated amp, VM harness, EQ-graph prototype, decision report). All background facts and the
owner's decisions needed by this feature are copied into [research.md](./research.md), so this
folder stands on its own.

## Clarifications

### Session 2026-12-11

Answered by the spec agent from the owner's final decisions (non-interactive run).

- Q: Does the app connect by itself on start, or only when the user clicks the connection button? → A: It connects by itself on start (device selector entry 1, transport from configuration); the button then disconnects/connects on click.
- Q: After the connection drops, does the app try to reconnect by itself? → A: Yes, every 2 seconds, unless the user disconnected with the button; after a reconnect all values are read again.
- Q: What do the controls do while disconnected? → A: They stay visible with their last values in the normal skin, but user input is ignored (nothing changes, nothing is queued or sent) until connected again.
- Q: Where is the user told that some states (EQ bypass, master mute, high source, links, delay unit) are not read back from the amp? → A: In a hover tooltip on the affected controls and in the app README; there is no about dialog in this feature.
- Q: Which original-app reference screenshot is the fidelity baseline? → A: The connected main window with CH1 selected and band 1 selected (the reference walk's "band selected" step); the disconnected launch screenshot is a second baseline for the connection button and empty state.

## User Scenarios & Testing *(mandatory)*

The user is the owner of the amplifier who tunes a car audio system from a computer. Today they
either use the original vendor Windows tool or the command line. This feature gives them a desktop
app whose single main window looks and works like the original tool's main window, so they can do
a complete tuning session without the vendor tool. Everything visible in the original main window
that the project's protocol knowledge covers is operable; the buttons that open the original's
dialogs (routing, options, bridge, preset save/load) are present but inactive until a later
feature.

### User Story 1 - Connect and see the amp's current state (Priority: P1)

The user starts the app. A window of the same size, layout and dark blue skin as the original
opens. The connection button shows the red "Disconnect" state while the app connects by itself
to the first amp found, then turns green "Connected". All ten output
channels are read from the amp: every channel strip shows its speaker type, fader position, gain
value, mute state, phase and link state; the Main fader shows the master volume; the low-source
selector shows the active input source; the EQ section shows channel 1's 31 bands (graph, table,
sliders) and its HPF and LPF settings; the car panel shows each channel's delay.

**Why this priority**: Without a trustworthy view of the current state nothing else is usable.

**Independent Test**: In the VM against the emulated amp, start the app, wait for "Connected",
take a screenshot, and check that the values drawn (fader positions, gain boxes, speaker types,
EQ table) equal the values the emulator serves.

**Acceptance Scenarios**:

1. **Given** the emulated amp is running, **When** the app starts, **Then** within 3 seconds the
   connection button is green and every channel strip, the Main fader, the low-source selector,
   the EQ section and the car panel show the values read from the amp.
2. **Given** the app is connected, **When** the amp disappears, **Then** the button turns red
   "Disconnect", the controls keep their last values but ignore input, the app retries the
   connection every 2 seconds, and on reconnect all values are read again (no stale writes are
   replayed).
3. **Given** the app is connected, **When** the user clicks the connection button, **Then** the
   app disconnects, shows "Disconnect" and does not retry; **When** the user clicks it again,
   **Then** the app connects to the device chosen in the device selector and reads everything
   again.

---

### User Story 2 - Channel strips: level, mute, solo, phase, speaker type (Priority: P1)

Under the EQ section, as in the original, a Main column and ten channel columns (CH1..CH10) are
always visible. For any channel the user can drag the fader (0 dB down to OFF = -60 dB) or type a
dB value, mute and unmute it with the speaker icon, solo it with the S button, toggle phase
between 0 and 180 degrees, and choose a speaker type (HF, MF, LF, MHF, MLF, FF). The Main column
has the master fader (+6 dB down to OFF), its own mute and a dB box. Clicking a channel's CH
button makes it the selected channel for the EQ and filter panels.

**Why this priority**: Levels and mutes are the most frequent operations in a tuning session.

**Independent Test**: In the VM, drive each control of two channels and the Main column with
scripted mouse actions, screenshot after each action, and compare the packets the emulator
received with the packets the command-line tool builds for the same values.

**Acceptance Scenarios**:

1. **Given** CH2 at 0 dB, **When** the user drags its fader down to about -20 dB and releases,
   **Then** the gain box follows the drag, and the last packet for CH2's level equals the
   command-line packet for the released value.
2. **Given** a channel is unmuted, **When** the user clicks its speaker icon, **Then** the icon
   shows the muted state and exactly one mute packet for that channel is sent.
3. **Given** no channel is soloed, **When** the user clicks S on CH3, **Then** the nine other
   channels show muted and the nine mute packets the original app sends for solo are sent; clicking
   S again unmutes the nine others (the original's behaviour: earlier mutes are not remembered).
4. **Given** CH6 at 0 degrees, **When** the user clicks its phase box, **Then** it shows 180 and
   the phase packet for CH6 is sent.
5. **Given** CH5 is FF, **When** the user picks MHF from its speaker-type list, **Then** the list
   shows MHF and the speaker-type packet for CH5 is sent.
6. **Given** the Main fader, **When** the user drags it or types a value in its box, **Then** the
   master volume packet is sent; values outside +6..-60 dB are clamped before sending.
7. **Given** the master is unmuted, **When** the user clicks the Main speaker icon, **Then** the
   master-mute packet (never a channel flag to channel 0) is sent.
8. **Given** a remote-knob change on the amp, **When** the app receives the new master level,
   **Then** the Main fader and box move to it within one keepalive interval.

---

### User Story 3 - EQ section: graph, band table, sliders, Pass and RST (Priority: P1)

For the selected channel the user sees the flat EQ graph (band numerals on a log frequency axis,
response curve including the HPF/LPF roll-off, selected band in blue with two green arrow
handles and an "F:..Hz. G:..dB. Q:.." caption), the 31-column table (Num, Q, Gain), a row of 31
gain sliders, a Freq row, and the Pass and RST buttons. Dragging a band numeral changes its gain
and frequency, the arrows or mouse wheel change its Q, typing in a table cell sets that value,
dragging a slider changes that band's gain. Pass toggles the channel's EQ bypass (large
"EQ Pass" overlay on the graph); RST flattens the channel's EQ. The channel list at the right edge
of the graph shows other channels' curves on top, each in its own colour.

**Why this priority**: The EQ is the core of tuning and the reason the original app exists.

**Independent Test**: In the VM, select a band by clicking its numeral, drag it, use the
arrows/wheel, type into the table, drag a slider, toggle Pass, press RST; screenshot after each
step and compare the emulator's packets with the builders' packets.

**Acceptance Scenarios**:

1. **Given** CH1 is selected, **When** the user clicks band 12's numeral, **Then** band 12 turns
   blue in the graph, its table column and slider are highlighted, and the caption shows its
   values; nothing is sent.
2. **Given** band 12 is selected, **When** the user drags it up about 3 dB and releases, **Then**
   the curve, table cell and slider follow while dragging and the last band packet carries the
   released gain (at most one band packet per 33 ms while dragging, the final value always sent).
3. **Given** a band is selected, **When** the user clicks the right arrow handle or turns the mouse
   wheel, **Then** Q changes within 0.4..20 and the band packet is sent.
4. **Given** the table, **When** the user types a gain of 15 into a band's Gain cell and confirms,
   **Then** the value is clamped to +12 and the clamped value is sent.
5. **Given** a band slider, **When** the user drags it, **Then** that band's gain changes and is
   sent, as for the numeral drag.
6. **Given** EQ bypass is off, **When** the user clicks Pass, **Then** Pass lights up, the graph
   shows the "EQ Pass" overlay with a dimmed curve, and the bypass packet for that channel is sent.
7. **Given** a channel with non-flat bands, **When** the user clicks RST, **Then** the reset
   packet for that channel only is sent and the channel's EQ is read again and redrawn.
8. **Given** CH1 is selected, **When** the user ticks CH3 in the graph's channel list, **Then**
   CH3's curve is drawn in its own colour on top of CH1's; nothing is sent.

---

### User Story 4 - HPF and LPF panels (Priority: P2)

Right of the EQ section, two stacked panels "HPF" and "LPF" show the selected channel's filter
type (Linkwitz-Riley, Bessel, Butterworth), frequency (slider plus numeric box, "OFF" at the end
stop) and slope (6..48 dB/oct). Each drop-down also has left/right step arrows, as in the original.
Changes are sent and the EQ curve shows the new roll-off immediately.

**Why this priority**: Crossovers are set once per channel; needed for a full session but less
frequent than levels and EQ.

**Independent Test**: In the VM, change type with an arrow, pick a slope from the list, drag the
frequency slider, type a frequency; screenshot each and compare packets.

**Acceptance Scenarios**:

1. **Given** CH1's HPF is Linkwitz-Riley 24 dB, **When** the user clicks the type right arrow,
   **Then** the type shows Bessel and the HPF packet with the unchanged frequency and slope is sent.
2. **Given** the LPF frequency slider, **When** the user drags it to the right end, **Then** the
   box shows "OFF" and the LPF packet carries 20600 Hz.
3. **Given** a typed frequency outside 20..20600 Hz, **When** confirmed, **Then** it is clamped
   and the clamped value is sent.

---

### User Story 5 - Input source, device selection and delay panel (Priority: P2)

In the top bar the user picks the high-priority source (Bluetooth or USB disk) and the normal
source (High level, Low level, Optical, USB audio); the round indicator of the active tier is lit.
The device selector lists the connected amps (normally one, "USB1"). In the car panel at the right
end of the strip row the user sees ten speaker markers around a car outline, one per output
channel, each with that channel's delay; the user can type a delay, click a marker to select its
channel, and switch the display unit between milliseconds, centimetres and inches (MS, CM, IN).

**Why this priority**: Used at the start of a session and for time alignment; less frequent than
levels and EQ.

**Independent Test**: In the VM, change both source selectors, the delay unit and one delay
value; screenshot and compare packets.

**Acceptance Scenarios**:

1. **Given** the low source is High level, **When** the user picks Optical, **Then** the low-source
   packet for Optical is sent; when the amp keeps reporting the old source, the selector follows
   the amp (as the original does).
2. **Given** the high-source list, **When** the user picks USB disk, **Then** the high-source
   packet for USB disk is sent.
3. **Given** MS is ticked, **When** the user ticks CM, **Then** the delay-unit packet for
   centimetres is sent and all ten delay values are shown in centimetres with 2 decimals.
4. **Given** CM is ticked, **When** the user types 1.5 into the CH1 marker's value, **Then** the
   delay packet for CH1 carries the equivalent in milliseconds (1.5 / 34.0 ms), as the original.
5. **Given** a delay above 20.01 ms (or its cm/inch equivalent), **When** confirmed, **Then** it is
   clamped to the range before sending.

---

### User Story 6 - Channel link checkboxes (Priority: P3)

At the bottom of the strip row a "Link>>" label is followed by one checkbox per channel, as in
the original. With a channel selected, ticking another channel's checkbox groups it with the
selected channel; unticking removes it. The app sends the channel-group table the original sends
(and the EQ-pass copy the original sends with each new link).

**Why this priority**: Convenience for symmetric L/R tuning; the device-side effect is not yet
verified on hardware.

**Independent Test**: In the VM, with CH1 selected tick CH2 and CH3, then untick them; compare the
packets with the original app's captured sequence and the builders.

**Acceptance Scenarios**:

1. **Given** CH1 selected and no links, **When** the user ticks CH2, **Then** the link table packet
   for group {1, 2} is sent (preceded by the EQ-pass copy for CH2).
2. **Given** group {1, 2, 3}, **When** the user unticks CH3 and then CH2, **Then** the link packets
   for {1, 2} and then the identity table are sent.

---

### User Story 7 - Looks like the original, verified with screenshots (Priority: P1)

Every user-visible result of this feature is checked by a script in the local virtual machine
against the emulated amp, with a screenshot after every step, and the full window is compared
with the original app's reference screenshots (positions of the main regions and controls within
a documented tolerance at the original window size). All artwork (logo, car outline, speaker and
mute icons, arrows) is our own simple drawing.

**Why this priority**: It is the owner's approval gate: nothing is pushed until the owner has seen
the run.

**Independent Test**: Run all scenarios of this feature in the VM; every scenario passes its
packet comparison and the fidelity comparison reports every measured element within tolerance.

**Acceptance Scenarios**:

1. **Given** the full scenario run, **When** it finishes, **Then** each scenario has one
   screenshot per scripted step, a packet comparison result and a pass/fail line in the summary.
2. **Given** the fidelity comparison, **When** our window and the reference are measured,
   **Then** every listed element is within the tolerance or listed as a deliberate difference.
3. **Given** the repository after the run, **When** it is checked, **Then** no reference
   screenshot or other vendor material is tracked or staged.

---

### Edge Cases

- A write fails because the amp disconnected mid-drag: the control keeps the user's value, the
  button turns red, and on reconnect all channels are read again; no queued writes are replayed.
- A value typed into any numeric field is not a number: the field reverts to the last valid value
  and nothing is sent.
- A value outside the vendor app's range: clamped to the range before sending (the engine refuses
  out-of-range values anyway).
- Solo while another channel is soloed: the original's macro is repeated as is (mute all others /
  unmute all others); no hidden solo state is kept beyond what the strips show.
- The amp keeps reporting the old input source after a source write (the emulator does this): the
  selector follows the amp's report.
- States the amp does not report back (EQ bypass, master mute, high source, links, bridge, delay
  unit): the app starts with the original's defaults (off / none / Bluetooth / MS) and then shows
  what the user set in this session; this limitation is shown in a hover tooltip on the affected
  controls and in the app README, and listed as a follow-up.
- Channel 0 safety: no real-time DSP write and no channel flag can be sent to channel 0 from any
  control; master mute uses its own selector.
- The engine stops unexpectedly: the button turns red, the engine is restarted once and everything
  is read again.
- Overlapping band numerals (600 Hz..3 kHz region): any band can still be selected through its
  table column or slider.
- Buttons whose dialogs are a later feature (Route, Option, Bridge, Save, Call) and the PEQ/GEQ
  switch: drawn as in the original but visibly inactive; clicking them sends nothing.
- Display scaling: the window has a fixed logical size equal to the original's and renders sharply
  at any device-pixel ratio; resizing is not offered.

## Requirements *(mandatory)*

### Functional Requirements

**Window and look**

- **FR-001**: The app MUST open one fixed-size main window whose content area has the original
  main window's size (1200 x 700 logical pixels) and the original's four regions in the same
  places: top bar, EQ section with HPF/LPF panels at its right, channel strip row, car panel.
- **FR-002**: The window MUST use the original's dark blue skin (window, panel header, panel body,
  data area, selection, connected and disconnected colours as our own approximations recorded in
  the UI contract); fonts and control shapes MUST resemble the original's.
- **FR-003**: All images and icons (logo mark, product name, car outline, speaker markers, speaker
  and mute icons, step arrows, check boxes) MUST be drawn by this project; nothing may be copied
  or traced from vendor files or screenshots.
- **FR-004**: Positions of the elements listed in the UI contract MUST match the original's
  reference screenshots within the tolerance stated there (default: 4 logical pixels for position
  and size of each listed element at the original window size).

**Top bar**

- **FR-005**: The connection button MUST show "Disconnect" on dark red and "Connected" on green
  as in the original. The app MUST connect by itself on start and retry every 2 seconds after a
  lost connection; clicking the button while connected MUST disconnect and stop retrying,
  clicking it while disconnected MUST connect. While disconnected every control MUST ignore
  input (nothing changes, nothing is queued or sent).
- **FR-006**: The device selector MUST list one entry per amp found ("USB1", "USB2", ...); the
  chosen entry is used for the next connect.
- **FR-007**: The high-source selector (Bluetooth, USB disk) and the low-source selector (High
  level, Low level, Optical, USB audio) MUST send the corresponding source packet; the low-source
  selector and its indicator MUST follow the source the amp reports.
- **FR-008**: The Route, Option, Bridge, Save and Call buttons MUST be drawn as in the original
  and be visibly inactive; they send nothing in this feature.

**EQ section**

- **FR-009**: The EQ graph MUST keep feature 001's graph behaviour (numerals at band frequency and
  gain, drag for gain/frequency, wheel and arrow handles for Q, caption, live redraw, at most one
  band write per 33 ms per band with the final value always sent) and add: arrow handles placed at
  the band's bandwidth ends like the original, the "H"/"L" markers at the HPF/LPF corner
  frequencies, per-channel curve colours, and the curve drawn distinguishably from the 0 dB line.
- **FR-010**: The channel list at the right edge of the graph MUST toggle overlay curves of other
  channels (read-only), each in that channel's colour; the selected channel is always drawn.
- **FR-011**: The band table MUST show 31 columns with Num, Q and Gain rows and a Freq row; Q,
  Gain and Freq cells MUST be editable, values clamped to the vendor ranges (Q 0.4..20, gain
  ±12 dB, frequency 20..20600 Hz) and sent as one band write.
- **FR-012**: The 31 band sliders MUST change their band's gain like a vertical numeral drag; the
  selected band's slider, table column and numeral MUST be highlighted together.
- **FR-013**: Pass MUST toggle the selected channel's EQ bypass and show the "EQ Pass" overlay
  while on; RST MUST reset only the selected channel's EQ and then re-read that channel.
- **FR-014**: The PEQ/GEQ switch MUST be drawn as in the original and inactive in this feature.

**HPF / LPF panels**

- **FR-015**: Each panel MUST offer type (Linkwitz-Riley, Bessel, Butterworth) and slope (6..48
  dB/oct in 6 dB steps) as drop-downs with left/right step arrows, and frequency as a slider plus a
  numeric box; the box MUST show "OFF" at the end stop (HPF at 20 Hz, LPF at 20600 Hz). Every
  change MUST send one filter packet carrying all three values and redraw the curve.

**Channel strips and Main**

- **FR-016**: Each of the ten channel columns MUST offer: CH button (selects the channel for EQ,
  filter panels and link), speaker-type drop-down (HF, MF, LF, MHF, MLF, FF), vertical fader
  (0..-60 dB, OFF at the bottom), speaker icon (mute), S button (solo), gain box (dB, editable),
  phase box (0/180), link checkbox.
- **FR-017**: Solo MUST send exactly the original's macro (mute or unmute every other channel) and
  update the other strips' mute icons accordingly.
- **FR-018**: The Main column MUST offer the master fader (+6..-60 dB, OFF at the bottom), master
  mute (its own selector, never a channel flag to channel 0) and an editable dB box, and MUST
  follow remote-knob changes reported by the amp.
- **FR-019**: Fader drags MUST redraw on every pointer move and limit writes to at most one per
  33 ms per control, always sending the final value on release.
- **FR-020**: Link checkboxes MUST maintain channel groups around the selected channel and send
  the channel-group table (and the EQ-pass copy for a newly linked channel) exactly as the
  original does; edits to a linked channel send only that channel's packet, as observed in the
  original.

**Car / delay panel**

- **FR-021**: The car panel MUST show a redrawn car outline with ten markers, one per output
  channel, each with that channel's delay; clicking a marker MUST select its channel (marker
  highlighted); each delay value MUST be editable and sent as the channel's delay in milliseconds
  (range 0..20.01 ms).
- **FR-022**: The MS / CM / IN boxes MUST behave as one exclusive choice, send the delay-unit
  packet, and change the display format (3 decimals for ms, 2 for cm and inch; 34.0 cm per ms,
  13.39 inch per ms).

**Engine and safety**

- **FR-023**: Every packet the app causes MUST be produced by the project's existing tested
  packet builders through the versioned engine interface; the app MUST NOT contain packet layouts.
  New engine operations needed by this window MUST be added to the engine interface contract,
  accept the dry-run flag, and be covered by golden request/reply transcripts.
- **FR-024**: The app MUST NOT be able to send a real-time DSP write or a channel flag to channel
  0, nor a factory reset, a preset save/recall, a routing write or a bridge write in this feature.
- **FR-025**: The app MUST read all ten channels and the master state on every connect and after
  every reconnect, and MUST never replay writes that were pending when the connection dropped.

**Verification and housekeeping**

- **FR-026**: Each user story MUST have a VM scenario that drives the app against the emulated amp
  with scripted mouse actions, takes a screenshot after every step and compares the emulator's
  packet log with the builders' output; all scenarios MUST pass before the owner is asked to look.
- **FR-027**: A full-window fidelity comparison MUST measure the listed elements in our screenshot
  and in the original's reference screenshot (both at the original window size) and report each
  difference against the tolerance; the baselines are the original's connected window with CH1
  and band 1 selected, and its disconnected launch window; reference screenshots stay local and
  are never committed.
- **FR-028**: Tests of the original app MUST never confirm a dialog that changes device state.
- **FR-029**: The Slint prototype of feature 001 (its code, build job, scenarios and mentions in
  docs) MUST be removed; the decision report stays as history.
- **FR-030**: The app MUST still build for Linux, macOS and Windows in the build-only CI matrix;
  tests and scenarios run on Linux only.

### Key Entities

- **Mixer state**: everything the window shows: master (volume, mute, sources, delay unit), ten
  channel states (gain, mute, phase, speaker type, delay, HPF, LPF, 31 EQ bands, EQ bypass, link
  group), selected channel, selected band, overlay channels, connection state.
- **Channel state**: one output channel's values as read from the amp, plus session-only values
  the amp does not report (EQ bypass, link group).
- **Control**: one operable element (fader, box, drop-down, checkbox, button, numeral, slider)
  bound to one engine operation, a value range and a write-rate limit.
- **Layout element**: a named rectangle of the UI contract with its reference position and size
  in the original window and the tolerance used by the fidelity comparison.
- **Scenario run**: one VM execution with screenshots, packet comparison and result.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user can connect, change a channel level, mute, solo, phase, speaker type, an EQ
  band, the HPF and LPF, both sources, a delay and the delay unit in one session without leaving
  the main window and without any other tool.
- **SC-002**: 100% of the packets the app sends in the scenarios are byte-identical to the
  builders' packets for the same values (no mismatch, no unknown packet, no channel-0 DSP write
  or channel flag).
- **SC-003**: From launch to a fully populated window (all ten strips, EQ, filters, car panel) takes
  under 3 seconds in the VM.
- **SC-004**: While dragging a band numeral, slider or fader the display follows at 30 or more
  updates per second in the VM, and the amp receives the released value within 100 ms of release.
- **SC-005**: Idle CPU (app plus engine, connected, no interaction) stays under 3% of one core; the
  Linux bundle (app plus engine) stays under 60 MB on disk.
- **SC-006**: Every element listed in the UI contract is within 4 logical pixels of its reference
  position and size, or appears in the documented list of deliberate differences; the list has
  no more than 10 entries.
- **SC-007**: Every scenario produces at least one screenshot per scripted step and passes; the
  owner can review all screenshots of the run in one summary page.
- **SC-008**: The project's existing offline tests stay green and the new engine operations and
  UI logic add offline tests.

## Assumptions

- **Owner decisions (2026-12-11, final)**: web UI in the Tauri 2 shell with the existing Python
  engine; usable app, Linux tested, macOS/Windows build-only; copy the original main window's
  layout, skin and workflow with our own redrawn assets; scope = everything visible and operable
  in the original main window that the protocol covers; dialogs (Route, Option, Bridge, Save/Call,
  link dialog) are a later feature; tests in the VM against the emulator with screenshots; builds
  on the host; remove the Slint prototype; nothing is pushed until the owner has seen the run. See
  research.md Part B.
- The original window is 1200 x 700 logical pixels; our window content uses the same size and
  coordinates so the fidelity comparison measures like with like. The original draws its own
  frameless title area with three round window buttons; our window keeps the operating system's
  title bar instead and uses that top-right space for a short status text (deliberate difference).
- States the amp does not report back (EQ bypass, master mute, high source, link groups, bridge,
  delay unit) start at the original's defaults; decoding their readback is a follow-up research
  item.
- The mapping of the car panel's ten markers to channels is established by observing the original
  app in the VM (the top-left marker is CH1, known from an earlier capture); until then the
  working assumption is left column CH1, CH3, CH5, CH7, CH9 and right column CH2, CH4, ..., CH10
  from top to bottom.
- The emulated amp only updates its master volume after writes; all other writes are checked
  through the packet comparison, and the app keeps the applied values locally.
- Device-side propagation of linked-channel edits is unverified; the app sends what the original
  was observed to send.
- No real amp is connected; all verification uses the emulator in the local VM. Hardware
  behaviour is recorded as unverified until the owner confirms it.
- The machine has 4 cores; heavy builds run one at a time on the host; the VM only runs the
  emulator, wine and the built binaries.
