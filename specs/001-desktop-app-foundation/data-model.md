# Data Model: desktop app foundation

All wire shapes are JSON (engine API) unless stated. Field names are `snake_case` everywhere
(Python, JSON, TS, Rust serde).

## Engine state machine

```text
            device.connect                 session-open ack
disconnected ─────────────► connecting ───────────────────────► connected
     ▲                          │ DeviceNotFound / timeout           │
     │◄─────────────────────────┘                                    │
     │◄──────── device.disconnect / transport error / 3 keepalive ───┘
     │          timeouts in a row  (emits event.connection)
```

- `state`: `"disconnected" | "connecting" | "connected"`.
- Every state change emits `event.connection {state, transport, reason?}`.
- Writes and reads while not `connected` → error `NOT_CONNECTED` (-32001).
- `device_count`: number of matching amps the transport saw on the last connect (null before the
  first connect); the engine uses `device_index` among them (spec edge case "two amps").

## Entities

### TransportKind
`"usb" | "hid" | "ble" | "fake"`. `usb` default (pyusb). `hid` = OS HID layer (Linux hidraw in this
feature; a Windows hid.dll backend is a follow-up). `ble` exists in the CLI but the engine rejects it in this feature
(`UNSUPPORTED_TRANSPORT`, -32007) — v1 app is USB only. `fake` = in-memory amp; never persisted.

### Request / Reply / Event (JSON-RPC 2.0)
- Request: `{"jsonrpc":"2.0","id":<int>,"method":<str>,"params":<object>}`; `params` always an
  object (may be `{}`); `id` positive integer, unique per client session.
- Reply: `{"jsonrpc":"2.0","id":<same>,"result":<object>}` or
  `{"jsonrpc":"2.0","id":<same|null>,"error":{"code":<int>,"message":<str>,"data":<object?>}}`.
- Event: `{"jsonrpc":"2.0","method":"event.<name>","params":<object>}` (no `id`).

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
| `freq_hz` | float | 20..20600 |
| `slope_db_oct` | int | 6,12,…,48 |
| `type` | str | `"lr" \| "bessel" \| "butterworth"` (bytes 0/1/2) |

### ChannelState (reply of `channel.read`)
| field | type | source |
|---|---|---|
| `ch` | int | 1..10 |
| `gain_db` | float | `ChannelBlock.gain_db` |
| `delay_ms` | float | `ChannelBlock.delay_ms` |
| `muted` | bool | `ChannelBlock.muted` |
| `phase_inverted` | bool | `ChannelBlock.phase_inverted` |
| `speaker_type` | int | `ChannelBlock.speaker_type_byte` (1..6 = HF..FF) |
| `hpf`, `lpf` | Crossover | `*_freq_hz`, `*_slope_byte`→dB/oct, `*_type_byte`→name |
| `eq` | EqBand[31] | `ChannelBlock.eq_bands` (`index`+1, `freq_hz`, `gain_db`, `q`) |
| `eq_bypass` | bool \| null | null when the block does not carry it (not decoded in the block) |
| `raw_hex` | str | optional, only if `params.include_raw` |

Unknown slope/type bytes are passed through as `"unknown:<hex>"` strings and logged via
`warn_unknown` (constitution IV).

### MasterState (reply of `master.read`)
`{volume_db: float, preset_slot: int|null, noise_gate_db: float, firmware: str}` from
`MasterBlock`.

### KnobEvent (`event.knob`)
`{volume_db: float, knob_step: int, knob_exact: bool, source: int, source_name: str}` —
`source_name` ∈ `"high_level" | "low_level" | "optical" | "usb_audio" | "unknown"`.
Emitted only when `volume_db` (rounded to 0.01) or `source` changes, and once right after
`events.subscribe`.

### WriteResult (reply of every write method)
`{"sent": true, "applied": <object of the quantised values actually encoded>, "packet_hex": <str>}`
— with `dry_run: true` in params: `{"sent": false, "applied": …, "packet_hex": …}` and nothing is
sent (works while disconnected).

### ScenarioRun (harness, `summary.json`)
| field | type |
|---|---|
| `run_id` | str (UTC timestamp) |
| `scenario` | str |
| `target` | `"none" \| "cli" \| "engine-linux" \| "shell" \| "proto-web" \| "proto-slint" \| "original-app"` |
| `steps` | list of `{n, name, screenshot, ok, note}` |
| `packet_check` | `{match, match_star, mismatch, no_builder, expectations: [{name, ok, detail}]}` |
| `result` | `"pass" \| "fail"` |

### Measurement (harness metrics, `metrics/*.json`)
`{"target", "metric", "value", "unit", "target_value"?, "environment": {"vm_vcpus", "vm_ram_mib",
"display": "Xvfb 1600x1000x24", "renderer"}, "date"}`. Metrics: `bundle_bytes`, `bundle_tgz_bytes`,
`engine_bytes`, `start_to_ready_ms` (median of 5), `rss_idle_kib`, `rss_drag_kib`, `cpu_idle_pct`,
`cpu_drag_pct`, `fps_drag`, `release_to_packet_ms`, `build_seconds`.
