"""Build OUT packets and parse IN packets for the OctaPro HID protocol."""

import struct
from dataclasses import dataclass, field

from octapro.protocol.constants import (
    BRIDGE_CHECKSUM_OFFSET,
    CHANNEL_ADDR_BASE,
    CHANNEL_ADDR_STRIDE,
    CHANNEL_GAIN_RANGE_DB,
    CMD_BRIDGE,
    CMD_GAIN_VECTOR,
    CMD_READ_BLOCK,
    CMD_ROUTING,
    CMD_WRITE_DSP,
    CMD_WRITE_MASTER_VOLUME,
    DELAY_RANGE_MS,
    EQ_BAND_CENTERS_HZ,
    EQ_FREQ_RANGE_HZ,
    EQ_GAIN_RANGE_DB,
    EQ_RESET_ALL,
    FILTER_BESSEL,
    FREQ_RANGE_HZ,
    GAIN_VECTOR_CHECKSUM_OFFSET,
    GAIN_VECTOR_OFFSET,
    GROUP_TABLE_ENTRIES,
    GROUP_TABLE_OFFSET,
    KNOWN_STATUSES,
    MASTER_VOLUME_RANGE_DB,
    MUTE_OFF,
    MUTE_ON,
    NOISE_GATE_GET_CSUM,
    NUM_CHANNELS,
    PRESET_SAVE_FLAG,
    PRESET_SLOT_MAX,
    PRESET_SLOT_MIN,
    Q_RANGE,
    REG_KEEPALIVE,
    REG_NOISE_GATE,
    ROUTING_CHECKSUM_OFFSET,
    ROUTING_CROSSPOINTS,
    ROUTING_LEVEL_BASE,
    ROUTING_ROW_LEN,
    ROUTING_ROW_START,
    SESSION_OPEN_ADDR,
    SUB_BRIDGE,
    SUB_CHANNEL_DELAY,
    SUB_CHANNEL_GAIN,
    SUB_DELAY_UNIT,
    SUB_EQ_PASS,
    SUB_GAIN_VECTOR,
    SUB_HPF_FREQ,
    SUB_LINK,
    SUB_LPF_FREQ,
    SUB_MASTER_VOLUME,
    SUB_MUTE_CHANNEL,
    SUB_MUTE_MASTER,
    SUB_NOISE_GATE_ONOFF,
    SUB_NOISE_GATE_SET,
    SUB_PHASE,
    SUB_PRESET,
    SUB_SENSITIVITY,
    SUB_SESSION_OPEN,
    SUB_SOURCE_HIGH,
    SUB_SOURCE_LOW,
    SUB_SPEAKER_TYPE,
    WRITE_DSP_TRAILER,
    slope_db_to_byte,
)

# ---------------------------------------------------------------------------
# Addressing
# ---------------------------------------------------------------------------

def channel_addr(ch: int) -> int:
    """Return DSP channel base address. ch=0 is the master (main volume);
    ch=1..10 are the DSP channels. Master gain write live-verified 2026-07-04."""
    if not 0 <= ch <= 10:
        raise ValueError(f"channel must be 0..10 (0=master), got {ch}")
    return CHANNEL_ADDR_BASE + ch * CHANNEL_ADDR_STRIDE


def _check_range(name: str, value: float, rng: tuple[float, float]) -> None:
    """Reject values the vendor app itself never sends (constants.*_RANGE_*).

    The encoders clamp or wrap silently (e.g. db_to_byte(30) -> +13.5 dB), so
    an out-of-range request must fail loudly instead of writing something else.
    """
    lo, hi = rng
    if not lo - 1e-6 <= value <= hi + 1e-6:
        raise ValueError(f"{name} must be {lo:g}..{hi:g}, got {value:g}")


# ---------------------------------------------------------------------------
# Checksum
# ---------------------------------------------------------------------------

def compute_checksum(pkt: bytes | bytearray) -> int:
    """Universal checksum: (sum(pkt[4:13]) - 0x20) & 0xFF.

    For CMD 0x0a the result goes at byte [13]; for all others it goes at [8].
    """
    return (sum(pkt[4:13]) - 0x20) & 0xFF


# ---------------------------------------------------------------------------
# OUT packet builders
# ---------------------------------------------------------------------------

def _base_packet(cmd: int, addr: int, sub: int) -> bytearray:
    pkt = bytearray(256)
    pkt[0], pkt[1] = 0xE0, 0xA2
    pkt[2] = cmd
    pkt[3] = 0x00
    struct.pack_into("<H", pkt, 4, addr)
    struct.pack_into("<H", pkt, 6, sub)
    return pkt


def build_write_param(addr: int, reg: int, csum: int | None = None) -> bytearray:
    """CMD 0x04 WRITE_PARAM. Pass explicit csum for observed magic values."""
    pkt = _base_packet(0x04, addr, reg)
    pkt[8] = csum if csum is not None else compute_checksum(pkt)
    return pkt


def build_read_channel(ch: int) -> bytearray:
    """CMD 0x05 READ_BLOCK. ch=0 reads master; ch=1..10 reads DSP channels.

    Wire bytes at [6:8] are 04 <ch> (usb1.pcapng frame 119) — as a LE u16
    sub that is (ch << 8) | 0x04; the device refuses the swapped form.
    """
    pkt = _base_packet(0x05, 0x00B0, (ch << 8) | 0x04)
    pkt[8] = 0x94 + ch  # observed magic from captures
    return pkt


def build_write_dsp(
    addr: int,
    sub_byte: int,
    float_val: float,
    param_byte: int,
    type_byte: int,
    trailer: bytes = WRITE_DSP_TRAILER,
) -> bytearray:
    """CMD 0x0a WRITE_DSP. Checksum stored at [13] (not [8]).

    The [14:16] trailer is command-specific: HPF uses (0x00, 0x10); the EQ
    band write (sub 0x19) uses (0x00, 0x00). It sits outside the checksum
    range, so pass the observed value to stay byte-exact.
    """
    pkt = bytearray(256)
    pkt[0], pkt[1] = 0xE0, 0xA2
    pkt[2] = CMD_WRITE_DSP
    pkt[3] = 0x00
    struct.pack_into("<H", pkt, 4, addr)
    pkt[6] = sub_byte
    struct.pack_into("<f", pkt, 7, float_val)
    pkt[11] = param_byte
    pkt[12] = type_byte
    pkt[13] = compute_checksum(pkt)
    pkt[14] = trailer[0]
    pkt[15] = trailer[1]
    return pkt


def _build_volume_write(addr: int, sub_byte: int, db: float) -> bytearray:
    """CMD 0x08 volume write — float32 dB at [7:11], checksum at [11].

    The one command the vendor app uses for both the Main fader and the
    per-channel output faders (docs/LINUX_UHID_SHIM_PLAN.md). addr + sub_byte
    select the target; no commit packet follows (applies immediately).

    Checksum sits at [11], right after the float, rather than [8] or [13]
    like the other commands — but it's the same universal formula, and
    compute_checksum(pkt) still gives the right answer here because bytes
    [11:13] are still zero when it's called (summing pkt[4:13] with two
    trailing zeros equals summing just pkt[4:11]).
    """
    pkt = bytearray(256)
    pkt[0], pkt[1] = 0xE0, 0xA2
    pkt[2] = CMD_WRITE_MASTER_VOLUME  # 0x08 — the volume-write command
    pkt[3] = 0x00
    struct.pack_into("<H", pkt, 4, addr)
    pkt[6] = sub_byte
    struct.pack_into("<f", pkt, 7, db)
    pkt[11] = compute_checksum(pkt)
    return pkt


def build_write_master_volume(volume_db: float) -> bytearray:
    """CMD 0x08 sub 0x0c — master (Main) volume write.

    Live-captured 2026-07-05 via the uhid shim. Byte-perfect across 17
    samples spanning -35.9..-0.98 dB, each independently checksum-verified;
    a final live check (drag to "-20.0 dB" on the app's UI) decoded to
    -20.02 dB. Range -60 (fader OFF) .. +6 dB, as the app sends.
    """
    _check_range("master volume (dB)", volume_db, MASTER_VOLUME_RANGE_DB)
    return _build_volume_write(channel_addr(0), SUB_MASTER_VOLUME, volume_db)


def build_channel_gain(ch: int, db: float) -> bytearray:
    """CMD 0x08 sub 0x03 — channel N output fader/gain (ch=1..10).

    Live-captured 2026-07-06 by dragging CH3's fader to -6.0 dB:
        e0 a2 08 00 b7 03 03 00 00 c0 c0 1d   (float32 = -6.00 dB)
    Same command family as the master volume; only addr and the sub-byte
    differ. This is the command the app actually uses for faders — NOT the
    CMD 0x0a WRITE_DSP path that build_write_dsp / the older `write gain`
    used (that was inferred from pcaps and never matched app fader traffic).
    """
    if ch == 0:
        raise ValueError("ch=0 is the master fader — use build_write_master_volume")
    # app: fader top = 0.0 dB, bottom "OFF" = -60.0 dB (no positive channel gain)
    _check_range("channel gain (dB)", db, CHANNEL_GAIN_RANGE_DB)
    return _build_volume_write(channel_addr(ch), SUB_CHANNEL_GAIN, db)


def build_crossover(
    ch: int, sub_byte: int, freq_hz: float, slope_db: int, filter_type: int
) -> bytearray:
    """CMD 0x0a HPF (sub 0x05) / LPF (sub 0x06) write.

    Live-captured 2026-07-06 (ch8):
        HPF 22 Hz, 30 dB/oct, Bessel: e0 a2 0a 00 b7 08 05 00 00 b0 41 04 01 9a
        LPF 85 Hz, 48 dB/oct, Bessel: e0 a2 0a 00 b7 08 06 00 00 aa 42 07 01 99
    float32 freq at [7:11]; slope code at [11] (`slope_db_to_byte`, dB=(code+1)*6,
    0x00..0x07 = 6..48 dB/oct); filter-type at [12] (0=Linkwitz-Riley, 1=Bessel,
    2=Butterworth); checksum at [13]. The [14:16] trailer is 00 00 (not HPF's
    old 00 10 default) — the vendor app sends no trailer here.
    """
    _check_range("crossover frequency (Hz)", freq_hz, FREQ_RANGE_HZ)
    return build_write_dsp(
        addr=channel_addr(ch),
        sub_byte=sub_byte,
        float_val=float(freq_hz),
        param_byte=slope_db_to_byte(slope_db),
        type_byte=filter_type,
        trailer=b"\x00\x00",
    )


def build_hpf(
    ch: int, freq_hz: float, slope_db: int = 36, filter_type: int = FILTER_BESSEL
) -> bytearray:
    """CMD 0x0a sub 0x05 — high-pass filter (freq, slope dB/oct, filter type)."""
    return build_crossover(ch, SUB_HPF_FREQ, freq_hz, slope_db, filter_type)


def build_lpf(
    ch: int, freq_hz: float, slope_db: int = 36, filter_type: int = FILTER_BESSEL
) -> bytearray:
    """CMD 0x0a sub 0x06 — low-pass filter (freq, slope dB/oct, filter type)."""
    return build_crossover(ch, SUB_LPF_FREQ, freq_hz, slope_db, filter_type)


def build_eq_band(
    ch: int,
    band: int,
    gain_db: float = 0.0,
    freq_hz: float | None = None,
    q: float = 1.0,
) -> bytearray:
    """CMD 0x0a WRITE_DSP — set an EQ band's gain, center frequency, and Q.

    The device writes a whole band in one packet, so all three parameters
    are set together (unspecified ones fall back to the defaults here — a
    gain-only change against the live device should re-send the band's
    current freq/Q, read from the channel block).

    Live-captured 2026-07-06 on ch1/ch3:
        band 18 (1 kHz) +6.0 dB:      e0 a2 0a 00 b7 01 19 00 00 7a 44 b4 0a 2d
        band  8 (100 Hz) -5.0 dB:     e0 a2 0a 00 b7 01 0f 00 00 c8 42 46 0a 01
        band 15 -> 520 Hz, Q 2.9:     e0 a2 0a 00 b7 03 16 ec ff 01 44 78 1d 75
    Sub-byte at [6] = band slot (`eq_band_sub`: band 1..31 -> sub 0x08..0x26);
    float32 center freq at [7:11]; gain byte at [11] (db_to_byte); Q byte at
    [12] (q_to_byte, round(Q*10)). No [14:16] trailer, no commit. `freq_hz`
    defaults to the standard 1/3-octave center. All three params verified.
    """
    from octapro.protocol.constants import eq_band_sub
    from octapro.protocol.eq import q_to_byte
    from octapro.protocol.gain import db_to_byte

    sub_byte = eq_band_sub(band)  # validates band is 1..31
    if freq_hz is None:
        freq_hz = EQ_BAND_CENTERS_HZ[band - 1]
    _check_range("EQ gain (dB)", gain_db, EQ_GAIN_RANGE_DB)
    _check_range("EQ frequency (Hz)", freq_hz, EQ_FREQ_RANGE_HZ)
    _check_range("EQ Q", q, Q_RANGE)
    return build_write_dsp(
        addr=channel_addr(ch),
        sub_byte=sub_byte,
        float_val=float(freq_hz),
        param_byte=db_to_byte(gain_db),
        type_byte=q_to_byte(q),
        trailer=b"\x00\x00",
    )


def build_channel_delay(ch: int, ms: float) -> bytearray:
    """CMD 0x08 sub 0x04 — channel N time-alignment delay in milliseconds.

    Live-captured 2026-07-06 by dragging CH2's delay to 1.512 ms:
        e0 a2 08 00 b7 02 04 37 89 c1 3f 5d   (float32 = 1.512 ms)
    Same volume-write family as the faders; the delay value is plain
    milliseconds as float32 (the app's cm/inch modes convert to ms first).
    """
    if ch == 0:
        raise ValueError("delay is per output channel — ch must be 1..10")
    _check_range("delay (ms)", ms, DELAY_RANGE_MS)
    return _build_volume_write(channel_addr(ch), SUB_CHANNEL_DELAY, ms)


def build_channel_flag(ch: int, selector: int, on: bool) -> bytearray:
    """CMD 0x05 per-channel boolean flag (the mute / phase command family).

    Live-captured 2026-07-06 via the uhid shim (docs/LINUX_UHID_SHIM_PLAN.md).
    All members share one wire shape:
        e0 a2 05 00 b7 NN <selector> <state> <csum>
    where addr `0xNNb7` = channel_addr(ch), byte[6]=selector picks the
    parameter, byte[7]=state (1=on, 0=off), byte[8]=checksum.

    Known selectors (byte[6]):
        0x01  per-channel mute       0x02  phase invert
        0x07  EQ pass                0x0d  master mute (ch0 only)

    Only selector 0x0d may target the master address: at addr 0x00b7 selector 0x01
    is FACTORY RESET (byte[7]=0xcc) and 0x07 is EQ reset, so a per-channel
    flag sent to ch=0 would hit a different, possibly destructive register.
    """
    if ch == 0 and selector != SUB_MUTE_MASTER:
        raise ValueError(
            f"channel flag 0x{selector:02x} is per-channel (1..10); at the master "
            "address it selects a different register (0x01 = factory reset)"
        )
    pkt = _base_packet(CMD_READ_BLOCK, channel_addr(ch), 0)
    pkt[6] = selector
    pkt[7] = MUTE_ON if on else MUTE_OFF
    pkt[8] = compute_checksum(pkt)
    return pkt


def build_mute(ch: int, mute: bool) -> bytearray:
    """CMD 0x05 mute / unmute a channel (ch=0 = master/Main, 1..10 = DSP).

    Live-captured 2026-07-06 via the uhid shim. **Master and per-channel mute
    use different selector bytes** — an asymmetry, but both directly verified:

        master  (ch0): e0 a2 05 00 b7 00 0d 01 a5   byte[6]=0x0d
        channel (chN): e0 a2 05 00 b7 0N 01 01 ..   byte[6]=0x01

    byte[7] is the state (1=mute, 0=unmute). Verified byte-perfect: master
    on/off, and channels 2/6/10 mute + channel 6 unmute.

    The per-channel form (byte[6]=0x01, i.e. LE u16 sub 0x0101/0x0001) is
    the command PROTOCOL.md previously mislabelled a "DSP commit trigger" —
    see PROTOCOL.md "DSP Channel Trigger" (retracted); those captures were mute toggles.
    """
    selector = SUB_MUTE_MASTER if ch == 0 else SUB_MUTE_CHANNEL
    return build_channel_flag(ch, selector, mute)


def build_phase(ch: int, invert: bool) -> bytearray:
    """CMD 0x05 phase invert for a channel (byte[6]=0x02, 1=180°, 0=0°).

    Live-captured 2026-07-06 by toggling channel 6's phase in the app:
        180°: e0 a2 05 00 b7 06 02 01 a0
          0°: e0 a2 05 00 b7 06 02 00 9f
    Both byte-perfect incl. checksum. Only channel 6 is live-verified; other
    channels follow from the shared channel-flag addressing.
    """
    return build_channel_flag(ch, SUB_PHASE, invert)


def build_eq_pass(ch: int, bypass: bool) -> bytearray:
    """CMD 0x05 EQ pass/bypass for a channel (channel-flag selector 0x07).

    Live-captured 2026-07-06 by toggling channel 7's EQ Pass:
        bypass on:  e0 a2 05 00 b7 07 07 01 a6
        bypass off: e0 a2 05 00 b7 07 07 00 a5
    byte[6]=0x07, byte[7]=1 (bypass) / 0 (EQ engaged).
    """
    return build_channel_flag(ch, SUB_EQ_PASS, bypass)


def build_eq_reset(ch: int) -> bytearray:
    """CMD 0x05 EQ reset (RST) — flatten EQ for channel `ch`, or ALL channels.

    Live-captured 2026-07-06:
        reset ch7:  e0 a2 05 00 b7 00 07 07 a5
        reset ch3:  e0 a2 05 00 b7 00 07 03 a1
        reset ALL:  e0 a2 05 00 b7 00 07 ff 9d   (ch = EQ_RESET_ALL = 0xff)
    Shares selector 0x07 with EQ pass, but distinguished by the address: RST
    uses the FIXED master address 0x00b7 and puts the target channel in
    byte[7] (7->0x07, 3->0x03), whereas EQ pass uses addr 0xNNb7 with
    byte[7]=bool. byte[7]=0xff is the "reset All" dialog option; 1..10 is the
    "reset current channel" option. The device resets the band gains itself
    (no band-write burst).
    """
    if not (1 <= ch <= 10 or ch == EQ_RESET_ALL):
        raise ValueError(f"channel must be 1..10 or EQ_RESET_ALL (0xff), got {ch}")
    pkt = _base_packet(CMD_READ_BLOCK, channel_addr(0), 0)
    pkt[6] = SUB_EQ_PASS
    pkt[7] = ch
    pkt[8] = compute_checksum(pkt)
    return pkt


def build_speaker_type(ch: int, code: int) -> bytearray:
    """CMD 0x05 speaker type for a channel (selector 0x30, byte[7]=1..6 enum).

    Live-captured 2026-07-06 by cycling channel 3's speaker type in the app:
        HF: e0 a2 05 00 b7 03 30 01 cb
        LF: e0 a2 05 00 b7 03 30 03 cd
        FF: e0 a2 05 00 b7 03 30 06 d0
    Same opcode/shape as the channel-flag family, but byte[6]=0x30 and byte[7]
    is a 1..6 enum (HF/MF/LF/MHF/MLF/FF in menu order), not a bool. The app
    also emits a fixed trailer (a0 41 78 26 1f) that the checksum ignores; it
    is stale buffer data, so we send a clean zero trailer. Verified byte-perfect
    on CH3 for HF/LF/FF.
    """
    if not 1 <= ch <= 10:
        raise ValueError(f"channel must be 1..10, got {ch}")
    if not 1 <= code <= 6:
        raise ValueError(f"speaker-type code must be 1..6, got {code}")
    pkt = _base_packet(CMD_READ_BLOCK, channel_addr(ch), 0)
    pkt[6] = SUB_SPEAKER_TYPE
    pkt[7] = code
    pkt[8] = compute_checksum(pkt)
    return pkt


def _build_source_select(selector: int, code: int) -> bytearray:
    """CMD 0x05 global source-select (byte[6]=selector, byte[7]=code)."""
    pkt = _base_packet(CMD_READ_BLOCK, SESSION_OPEN_ADDR, 0)
    pkt[6] = selector
    pkt[7] = code
    pkt[8] = compute_checksum(pkt)
    return pkt


def build_source_low(code: int) -> bytearray:
    """CMD 0x05 LOW (normal-priority) source select — selector 0x26.

    Live-captured 2026-07-06 (global addr 0x00b7). byte[7] is the SOURCE_NAMES
    enum (0=high level, 1=low level, 2=opt, 3=USB audio), matching the keepalive
    read ID. Verified byte-perfect:
        high level: e0 a2 05 00 b7 00 26 00 bd
        low level:  e0 a2 05 00 b7 00 26 01 be
    """
    if not 0 <= code <= 3:
        raise ValueError(f"low-source code must be 0..3, got {code}")
    return _build_source_select(SUB_SOURCE_LOW, code)


def build_source_high(code: int) -> bytearray:
    """CMD 0x05 HIGH (auto-switch) source select — selector 0x0e.

    Live-captured 2026-07-06 (global addr 0x00b7). byte[7]: 0=BT, 1=USB disk.
    Verified byte-perfect:
        BT:       e0 a2 05 00 b7 00 0e 00 a5
        USB disk: e0 a2 05 00 b7 00 0e 01 a6
    """
    if not 0 <= code <= 1:
        raise ValueError(f"high-source code must be 0 (BT) or 1 (USB disk), got {code}")
    return _build_source_select(SUB_SOURCE_HIGH, code)


def build_noise_gate_get() -> bytearray:
    """CMD 0x04 WRITE_PARAM reg 0xa212 — trigger a noise-floor measurement.

    Live-captured 2026-07-06: e0 a2 04 00 b0 00 12 a2 94. A bare register write
    (magic checksum 0x94, like the keepalive/firmware regs) that tells the
    device to re-measure the current floor; the value comes back on the read
    side (also visible in the CH0 master block [27:31]). FACTORY-LOCKED.
    """
    return build_write_param(0x00B0, REG_NOISE_GATE, csum=NOISE_GATE_GET_CSUM)


def build_noise_gate_set(threshold_db: float) -> bytearray:
    """CMD 0x08 sub 0x12 — set the noise-gate threshold (float32 dB).

    Live-captured 2026-07-06: e0 a2 08 00 b7 00 12 00 00 b0 c2 1b (-88.0 dB).
    Same float-write family as master volume, just sub-byte 0x12. FACTORY-LOCKED
    — the manual says not to change this by hand.
    """
    return _build_volume_write(SESSION_OPEN_ADDR, SUB_NOISE_GATE_SET, threshold_db)


def build_noise_gate_onoff(on: bool) -> bytearray:
    """CMD 0x05 selector 0x29 @ global addr — enable/disable the noise gate.

    Live-captured 2026-07-06 (off): e0 a2 05 00 b7 00 29 00 c0. byte[7]=1 on /
    0 off; universal checksum at [8].
    """
    pkt = _base_packet(CMD_READ_BLOCK, SESSION_OPEN_ADDR, 0)
    pkt[6] = SUB_NOISE_GATE_ONOFF
    pkt[7] = MUTE_ON if on else MUTE_OFF
    pkt[8] = compute_checksum(pkt)
    return pkt


def _build_preset(slot: int, save: bool) -> bytearray:
    """CMD 0x08 sub 0x06 — preset save/recall (M1..M6). See constants.SUB_PRESET.

    byte[7] = 0x80|slot (save) or slot (recall); checksum (sum(pkt[4:11])-0x20)
    at [11]. byte[8:11] and byte[12] are left zero: the app reuses one send
    buffer and only rewrites the bytes a command needs, so everything else is
    the previous packet's leftovers (the old "0x80 save trailer" was one — the
    real device accepted a save with byte[12]=0x00 in usb2.pcapng).
    """
    if not PRESET_SLOT_MIN <= slot <= PRESET_SLOT_MAX:
        raise ValueError(f"preset slot must be {PRESET_SLOT_MIN}..{PRESET_SLOT_MAX}, got {slot}")
    byte7 = (PRESET_SAVE_FLAG | slot) if save else slot
    pkt = _base_packet(0x08, SESSION_OPEN_ADDR, SUB_PRESET | (byte7 << 8))
    pkt[11] = (sum(pkt[4:11]) - 0x20) & 0xFF
    return pkt


def build_preset_save(slot: int) -> bytearray:
    """CMD 0x08 sub 0x06 — SAVE current settings to preset slot `slot` (1..6).

    Live-captured 2026-07-06 (byte-perfect M1/M2/M5/M6):
        save M2: e0 a2 08 00 b7 00 06 82 00 00 00 1f
    byte[7] = 0x80 | slot.
    """
    return _build_preset(slot, save=True)


def build_preset_recall(slot: int) -> bytearray:
    """CMD 0x08 sub 0x06 — RECALL (load) preset slot `slot` (1..6).

    Live-captured 2026-07-06 (byte-perfect M5, M3 with app's stale bytes):
        recall M5: e0 a2 08 00 b7 00 06 05 00 00 00 a2 00
    byte[7] = slot (no 0x80 save bit). The device applies the preset on this
    packet; the app additionally emits a 0x1c refresh and re-reads all channels.
    """
    return _build_preset(slot, save=False)


def routing_row_from_block(block: bytes) -> bytes:
    """The CMD 0x20 row (pkt[6:35]) for a channel, from its READ_BLOCK data.

    `block` is the 242-byte channel payload (InPacket.data). The routing write
    is byte-for-byte the block's [0:29] — verified against the vendor app,
    which writes back exactly what it read with only the edited crosspoint
    changed (2026-12-09).
    """
    if len(block) < ROUTING_ROW_LEN:
        raise ValueError(f"channel block too short: {len(block)} bytes")
    return bytes(block[:ROUTING_ROW_LEN])


def routing_levels(row: bytes) -> dict[str, int | None]:
    """Decode a routing row (pkt[6:35] / block[0:29]) to input -> percent.

    None for a byte without the 0x80 level flag (not a crosspoint value).
    """
    out: dict[str, int | None] = {}
    for name, off in ROUTING_CROSSPOINTS.items():
        b = row[off - ROUTING_ROW_START]
        out[name] = b - ROUTING_LEVEL_BASE if b >= ROUTING_LEVEL_BASE else None
    return out


def build_routing_row(
    output_ch: int, current_row: bytes, changes: dict[str, int]
) -> bytearray:
    """CMD 0x20 — rewrite output `output_ch`'s routing row (read-modify-write).

    `current_row` is the row as read from the device (`routing_row_from_block`
    of the channel's READ_BLOCK); `changes` maps crosspoint names from
    constants.ROUTING_CROSSPOINTS (HL-1..6 high-level inputs, LL-1..6 low-level
    RCA inputs, BT-L/R, UDISK-L/R, OPT-L/R, USB-L/R) to a percentage 0..100.
    Every other byte is written back unchanged, exactly like the vendor app —
    the row is atomic, so a from-scratch template would clobber the other
    input bank and the not-yet-understood bytes.

    Re-decoded 2026-12-09 (vendor app under wine vs this builder): the earlier
    builder put IN-1..6 only in the high-level bank and overwrote the
    low-level bank with a fixed pattern it mistook for structure.
    """
    if not 1 <= output_ch <= NUM_CHANNELS:
        raise ValueError(f"output channel must be 1..{NUM_CHANNELS}, got {output_ch}")
    if len(current_row) != ROUTING_ROW_LEN:
        raise ValueError(f"current_row must be {ROUTING_ROW_LEN} bytes, got {len(current_row)}")
    if current_row[0] != 0x00:
        raise ValueError("current_row does not look like a routing row (byte 0 != 0x00)")

    pkt = _base_packet(CMD_ROUTING, channel_addr(output_ch), 0)
    pkt[ROUTING_ROW_START : ROUTING_ROW_START + ROUTING_ROW_LEN] = current_row
    for name, lv in changes.items():
        if name not in ROUTING_CROSSPOINTS:
            raise ValueError(
                f"unknown routing input {name!r}; use one of {', '.join(ROUTING_CROSSPOINTS)}"
            )
        if not 0 <= lv <= 100:
            raise ValueError(f"{name} level must be 0..100, got {lv}")
        pkt[ROUTING_CROSSPOINTS[name]] = ROUTING_LEVEL_BASE + lv
    pkt[ROUTING_CHECKSUM_OFFSET] = (sum(pkt[4:ROUTING_CHECKSUM_OFFSET]) - 0x20) & 0xFF
    return pkt


def _build_group_table(
    sub: int, groups: list[list[int]], leaders: list[int] | None = None
) -> bytearray:
    """CMD 0x1c channel-group table (bridge sub 0x28 / link sub 0x21).

    12 u16 LE entries at [7:31], entry n = bitmask of the channels grouped
    with n. Ungrouped = own bit; the leader of a group (default: its lowest
    channel; the app uses the channel that was selected when it edited the
    group) holds the OR of the group, the others keep their own bit.
    Checksum at [31] = (sum(pkt[4:31]) - 0x20).
    """
    if leaders is not None and len(leaders) != len(groups):
        raise ValueError("leaders must have one entry per group")
    entries = [1 << i for i in range(GROUP_TABLE_ENTRIES)]
    seen: set[int] = set()
    for gi, group in enumerate(groups):
        chans = sorted(set(group))
        if len(chans) < 2:
            raise ValueError(f"a group needs at least 2 channels, got {group}")
        for c in chans:
            if not 1 <= c <= NUM_CHANNELS:
                raise ValueError(f"channel must be 1..{NUM_CHANNELS}, got {c}")
            if c in seen:
                raise ValueError(f"channel {c} is in more than one group")
            seen.add(c)
        leader = chans[0] if leaders is None else leaders[gi]
        if leader not in chans:
            raise ValueError(f"leader {leader} is not in group {group}")
        mask = 0
        for c in chans:
            mask |= 1 << (c - 1)
        entries[leader - 1] = mask
    pkt = _base_packet(CMD_BRIDGE, channel_addr(0), sub)
    for i, e in enumerate(entries):
        struct.pack_into("<H", pkt, GROUP_TABLE_OFFSET + 2 * i, e)
    pkt[BRIDGE_CHECKSUM_OFFSET] = (sum(pkt[4:BRIDGE_CHECKSUM_OFFSET]) - 0x20) & 0xFF
    return pkt


def build_link(groups: list[list[int]], leaders: list[int] | None = None) -> bytearray:
    """CMD 0x1c sub 0x21 — channel LINK groups (the app's Link>> checkboxes).

    Captured from the vendor app 2026-12-09: with CH1 selected, ticking CH2
    then CH3 sent entry1 = 0x0003 then 0x0007 (byte[7] 01 -> 03 -> 07):
        e0 a2 1c 00 b7 00 21 03 00 02 00 04 00 ... 08 c8
    `groups` like [[1, 2, 3], [7, 8]]; [] = no links (= build_link_reset()).
    `leaders` (one per group, optional) names the channel whose entry holds the
    mask; the app uses the channel selected at the time (2026-12-14: CH4
    selected, tick CH1 and CH5 -> entry4 = 0x0019). Default: lowest channel.
    Device-side effect not yet live-verified on hardware.
    """
    return _build_group_table(SUB_LINK, groups, leaders)


def build_gain_vector(gains_db: list[float]) -> bytearray:
    """CMD 0x2c @ 0x00b7 sub 0xc0 — the gains of all ten channels in one packet.

    Observed from the vendor app 2026-12-14 (channel links present, CH1 fader
    dragged): ten float32 dB (CH1..CH10) at [7:47], checksum at [47] =
    (sum(pkt[4:47]) - 0x20) & 0xff. Example (CH1..CH6 = -10.0, -6.4, -5.0,
    -5.0, -4.0, -4.0, rest 0):
        e0 a2 2c 00 b7 00 c0 00 00 20 c1 cc cc cc c0 fa ff 9f c0 ... 9c
    The app sends it after a linked gain change in addition to the CMD 0x08
    write of the edited channel. Device-side effect not live-verified.
    """
    if len(gains_db) != NUM_CHANNELS:
        raise ValueError(f"need {NUM_CHANNELS} gains, got {len(gains_db)}")
    pkt = _base_packet(CMD_GAIN_VECTOR, channel_addr(0), SUB_GAIN_VECTOR)
    for i, g in enumerate(gains_db):
        _check_range(f"CH{i + 1} gain (dB)", g, CHANNEL_GAIN_RANGE_DB)
        struct.pack_into("<f", pkt, GAIN_VECTOR_OFFSET + 4 * i, g)
    pkt[GAIN_VECTOR_CHECKSUM_OFFSET] = (sum(pkt[4:GAIN_VECTOR_CHECKSUM_OFFSET]) - 0x20) & 0xFF
    return pkt


def build_link_reset() -> bytearray:
    """CMD 0x1c sub 0x21 identity table — clears all channel links.

    The app sends this before every bridge change and after preset recall /
    factory reset (usb1.pcapng too): e0 a2 1c 00 b7 00 21 01 00 02 00 ... c6
    """
    return _build_group_table(SUB_LINK, [])


def build_bridge(bridged: bool) -> bytearray:
    """CMD 0x1c sub 0x28 — bridge CH7+CH8 (the only bridgeable pair).

    Live-captured 2026-07-06, byte-perfect for both states:
        bridged:   e0 a2 1c 00 b7 00 28 01 ...00 c0 00 80... 4d
        unbridged: e0 a2 1c 00 b7 00 28 01 ...00 40 00 80... cd
    The payload is the channel-group table (see _build_group_table): bridged =
    group {7, 8}, so entry 7 (byte[19]) = 0xc0 instead of 0x40. The vendor app
    sends build_link_reset() first (bridging clears Link) — `write bridge`
    does the same.
    """
    return _build_group_table(SUB_BRIDGE, [[7, 8]] if bridged else [])


def build_sensitivity(code: int) -> bytearray:
    """CMD 0x05 @ 0x00b7 selector 0x70 — input sensitivity (0=6 V, 1=20 V, 2=36 V).

    Captured from the app (Option > Sensitivity) 2026-12-09:
        6 V:  e0 a2 05 00 b7 00 70 00 07    20 V: ...70 01 08    36 V: ...70 02 09
    """
    if code not in (0, 1, 2):
        raise ValueError(f"sensitivity code must be 0 (6V), 1 (20V) or 2 (36V), got {code}")
    return _build_source_select(SUB_SENSITIVITY, code)


def build_delay_unit(code: int) -> bytearray:
    """CMD 0x05 @ 0x00b7 selector 0x0b — delay display unit (0=ms, 1=cm, 2=inch).

    Captured from the app 2026-12-09 (MS/CM/IN boxes): ...0b 00 a2 / 0b 01 a3 /
    0b 02 a4. Display preference only; delay writes stay float ms.
    """
    if code not in (0, 1, 2):
        raise ValueError(f"delay unit code must be 0 (ms), 1 (cm) or 2 (inch), got {code}")
    return _build_source_select(SUB_DELAY_UNIT, code)


def build_keepalive() -> bytearray:
    """CMD 0x04 keepalive. CMD 0x04 has NO checksum: the app's byte[8] is a
    leftover from its previous packet (0x94 at connect = READ CH0's checksum)
    and varies freely in captures; the device ignores it. 0x94 kept for
    byte-identity with usb1.pcapng."""
    return build_write_param(0x00B0, REG_KEEPALIVE, csum=0x94)


def build_session_open() -> bytearray:
    """CMD 0x05 addr=0x00b7 sub=0x1103 — first packet the vendor app sends.

    Without it the device answers READ_BLOCK with a short ee55 refusal ACK
    instead of the channel block (verified against live device).
    """
    pkt = _base_packet(0x05, SESSION_OPEN_ADDR, SUB_SESSION_OPEN)
    pkt[8] = compute_checksum(pkt)
    return pkt


def parse_keepalive_knob_vol(resp: bytes) -> tuple[float, bool]:
    """Decode knob-vol (remote-knob volume) from a keepalive IN packet (0x000f).

    The keepalive response doubles as a knob-vol readback: float32 LE dB
    at [12:16], live-verified against the remote knob across its full range
    (knob 0 = -60.0 dB ... knob 35 = +6.0 dB, audio-taper curve between).
    Resolved 2026-07-05: this is THE master volume register — the remote
    knob and the software Main fader both control it (manual p.14: the
    knob "adjusts the main volume (0-35)"; p.10: Main range +6…−60 dB).
    The CH0 block float at [9:13] is the same value.

    Byte [16] is a response checksum: (sum(resp[8:16]) - 0x70) & 0xFF —
    fits all live samples so far (n=3); returned flag is False on mismatch.
    """
    volume_db: float = struct.unpack_from("<f", resp, 12)[0]
    trailer_ok = resp[16] == (sum(resp[8:16]) - 0x70) & 0xFF
    return volume_db, trailer_ok


def parse_keepalive_source(resp: bytes) -> int:
    """Input source ID from a keepalive IN packet, byte [11].

    Live-mapped 2026-07-05 by cycling the remote panel's source menu:
    0x00=high level, 0x01=low level, 0x02=opt, 0x03=USB AUDIO (menu order).
    Each source stores its own knob-vol level — the volume float [12:16]
    is the *current source's* level and changes on source switch.
    """
    return resp[11]


# ---------------------------------------------------------------------------
# IN packet parser
# ---------------------------------------------------------------------------

@dataclass
class InPacket:
    raw: bytes
    status: int = field(init=False)
    magic: bytes = field(init=False)
    data_len: int = field(init=False)
    addr: int = field(init=False)
    data: bytes = field(init=False)

    def __post_init__(self) -> None:
        r = self.raw
        self.status = struct.unpack_from("<H", r, 0)[0] if len(r) >= 2 else 0
        self.magic = r[2:4] if len(r) >= 4 else b""
        self.data_len = struct.unpack_from("<H", r, 4)[0] if len(r) >= 6 else 0
        self.addr = struct.unpack_from("<H", r, 6)[0] if len(r) >= 8 else 0
        self.data = r[8:] if len(r) >= 8 else b""

    @property
    def is_ack_short(self) -> bool:
        return self.status == 0x0002 and self.magic == b"\xEE\xBB"

    @property
    def status_known(self) -> bool:
        return self.status in KNOWN_STATUSES
