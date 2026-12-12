# Data Model: main mixer window

Field names are `snake_case` in JSON (engine API) and in TypeScript state. Engine shapes that
already exist (ChannelState, MasterState, KnobEvent, WriteResult, EqBand, Crossover) are copied
here from feature 001 so this folder stands on its own; additions are marked **new**.

## Engine-side shapes (JSON)

### EqBand
| field | type | rule |
|---|---|---|
| `band` | int | 1..31 |
| `freq_hz` | float | 20..20600 |
| `gain_db` | float | −12..+12, quantised to 0.1 dB on write |
| `q` | float | 0.4..20, quantised to 0.1 on write |

### Crossover (HPF or LPF)
| field | type | rule |
|---|---|---|
| `freq_hz` | float | 20..20600 (20600 = LPF "OFF"; 20 = HPF "OFF" in the UI) |
| `slope_db_oct` | int | 6, 12, …, 48 |
| `type` | str | `"lr"` \| `"bessel"` \| `"butterworth"` |

### ChannelState (reply of `channel.read`, element of `channel.read_all`)
| field | type | note |
|---|---|---|
| `ch` | int | 1..10 |
| `gain_db` | float | −60..0 |
| `delay_ms` | float | 0..20.01 |
| `muted` | bool | block byte 29 |
| `phase_inverted` | bool | block byte 30 |
| `speaker_type` | int | 1..6 = HF, MF, LF, MHF, MLF, FF |
| `hpf`, `lpf` | Crossover | |
| `eq` | EqBand[31] | |
| `eq_bypass` | bool \| null | null = not decoded (treated as off by the UI) |

### MasterState (reply of `master.read`)
`{volume_db: float, preset_slot: int|null, noise_gate_db: float, firmware: str}`

### KnobEvent (`event.knob`)
`{volume_db: float, knob_step: int, knob_exact: bool, source: int, source_name: str}` with
`source_name` ∈ `"high_level" | "low_level" | "optical" | "usb_audio" | "unknown"`.

### WriteResult (every write)
`{sent: bool, applied: object, packet_hex: str}`; **new** optional field `packets_hex: str[]`
(only `channel.solo`: all nine packets in send order; `packet_hex` is the last one).

### Enumerations (new names used by the new methods)
| name | values | builder code |
|---|---|---|
| speaker type | `hf mf lf mhf mlf ff` | 1..6 |
| low source | `high_level low_level optical usb_audio` | 0..3 |
| high source | `bluetooth usb_disk` | 0..1 |
| delay unit | `ms cm inch` | 0..2 |

## UI-side state (TypeScript, `app/tauri/src/store.ts`)

### MixerState
| field | type | initial / source |
|---|---|---|
| `connection` | `"disconnected" \| "connecting" \| "connected"` | `"disconnected"`; `event.connection` |
| `user_disconnected` | bool | false; true after the user clicks the button while connected |
| `device_index` | int | 0 (device selector) |
| `device_count` | int | 1 until a connect reports it |
| `master` | `{volume_db, muted, low_source, high_source}` | `master.read`, `event.knob`; `volume_db` −60..+6 (−60 = OFF), 0.1 dB steps; `muted` = false, `high_source` = `"bluetooth"` (session-only); `low_source`/`high_source` use the Enumerations names |
| `delay_unit` | `"ms" \| "cm" \| "inch"` | `"ms"` (session-only) |
| `channels` | ChannelView[10] | `channel.read_all` |
| `groups` | int[][] | `[]` (session-only) |
| `solo` | int \| null | null; the channel whose S is lit |
| `selected_ch` | 1..10 | 1 |
| `selected_band` | 1..31 | 1 |
| `overlay` | Set<1..10> | empty (graph channel list) |
| `selected_marker` | 1..10 \| null | null (car panel) |
| `status_text` | str | engine version / last error |
| `firmware` | str \| null | from `device.connect` |

### ChannelView
ChannelState plus `eq_bypass: bool` (null → false) and nothing else; session-only values are
reset on every (re)connect.

### State transitions
```text
disconnected ──auto/click connect──► connecting ──ok──► connected ──read_all──► (populated)
     ▲   ▲                              │ fail                 │ lost (event.connection)
     │   └──────── retry every 2 s ◄────┘                      │
     │                 (unless user_disconnected)              │
     └──────────── user click (user_disconnected = true) ◄─────┘
```
- On entering `connected`: subscribe, `master.read`, `channel.read_all`, reset session-only
  values, redraw.
- On leaving `connected`: drop pending coalesced writes; keep displayed values; ignore input.

### Actions (store reducer inputs) and their writes
| action | state change | write (engine method) | coalesced key |
|---|---|---|---|
| `set_gain(ch, db)` | `channels[ch].gain_db` | `channel.set_gain` | `gain:<ch>` |
| `toggle_mute(ch)` | `muted` | `channel.set_mute` | — |
| `toggle_solo(ch)` | others' `muted`, `solo` | `channel.solo` | — |
| `toggle_phase(ch)` | `phase_inverted` | `channel.set_phase` | — |
| `set_speaker(ch, type)` | `speaker_type` | `channel.set_speaker_type` | — |
| `set_master(db)` | `master.volume_db` | `master.set_volume` | `master` |
| `toggle_master_mute()` | `master.muted` | `master.set_mute` | — |
| `set_band(ch, band, f, g, q)` | `eq[band]` | `eq.set_band` | `eq:<ch>:<band>` |
| `toggle_pass(ch)` | `eq_bypass` | `eq.set_bypass` | — |
| `reset_eq(ch)` | then re-read ch | `eq.reset` + `channel.read` | — |
| `set_hpf(ch, x)` / `set_lpf(ch, x)` | `hpf` / `lpf` | `xover.set_hpf` / `xover.set_lpf` | `hpf:<ch>` / `lpf:<ch>` |
| `set_low_source(s)` / `set_high_source(s)` | `master.*_source` | `source.set_low` / `source.set_high` | — |
| `set_delay(ch, ms)` | `delay_ms` | `channel.set_delay` | `delay:<ch>` |
| `set_delay_unit(u)` | `delay_unit` | `delay.set_unit` | — |
| `toggle_link(m)` | `groups` | (tick) `eq.set_bypass(m, bypass[selected])` then `link.set`; (untick) `link.set` | — |
| `select_ch / select_band / toggle_overlay / select_marker` | selection only | none | — |

Every value is clamped to its range before the write; the UI adopts the `applied` values of the
reply (quantised). Disallowed by construction: any action targeting channel 0 except
`set_master` and `toggle_master_mute`.

## Layout entities (`app/shared/layout.json`, version 3)

| field | meaning |
|---|---|
| `window` | `{w: 1200, h: 700}` |
| `colors` | named colours (A7 of research.md), per-channel curve colours `ch_colors[10]` |
| `elements` | map id → `{x, y, w, h, ref: {x, y, w, h}, tol?: int}`: our rectangle and the reference rectangle (window-relative) |
| `repeat` | pitches for repeated controls: `strip_pitch` 88, `eq_col_pitch` 31, `ch_list_pitch` 16 |
| `plot` | `{x0, y0, w, h}` and axis (`freq_min_hz` 10.6, `freq_max_hz` 28500, gain ±12, grid) |
| `scales` | fader tracks (`y_top`, `y_bottom`, `db_top`, `db_bottom`) for channel and Main, slider tracks, filter slider (log) |
| `car` | `markers[10]` `{ch, marker: {x,y}, value: rect}`, `cm_per_ms` 34.0, `inch_per_ms` |
| `deliberate_differences` | list of `{id, reason}` excluded from the tolerance check (≤ 10) |
| `fidelity` | `{default_tol: 4, ref_offset: {x: 200, y: 150}, baselines: {connected, disconnected}}` |

### LayoutDump (written by the app with `OCTAPRO_LAYOUT_DUMP`)
`{window: {w, h}, dpr: float, elements: {<id>: {x, y, w, h}}, values: {<id>: str}}` —
rectangles in window-relative CSS pixels; `values` holds the displayed text of every value box,
drop-down and table cell (used by `mixer-connect` to compare with the emulator's values). Written
again after each change when `OCTAPRO_LAYOUT_DUMP` is set (last state wins).

### FidelityReport (`fidelity.json`, harness output)
`{baseline, elements: [{id, ours, ref, dx, dy, dw, dh, tol, ok, deliberate}], max_offset, failed:
[ids], result: "pass"|"fail"}`.

## Harness records (unchanged from 001, extended)

`ScenarioRun` (`summary.json`): `{run_id, scenario, target, steps: [{n, name, screenshot, ok,
note}], packet_check: {match, match_star, mismatch, no_builder, expectations: [{name, ok,
detail}]}, result}` — `target` gains `"app"`.

Expectation kinds in `<scenario>.expect.json`: existing `last_eq_band`, `addr_for_ch`,
`absent_addr`; **new** `builder_packets` (`[{builder|helper, args}]`, ordered subsequence of the
log) and `count_cmd` (`{cmd, addr, selector?, max}`).
