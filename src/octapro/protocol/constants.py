from typing import Final

VID: Final = 0x8888
PID: Final = 0x1234

MAGIC: Final = bytes([0xE0, 0xA2])

# Commands
CMD_WRITE_PARAM: Final = 0x04
CMD_READ_BLOCK: Final = 0x05
CMD_UNKNOWN_08: Final = 0x08
CMD_WRITE_DSP: Final = 0x0A
CMD_UNKNOWN_1C: Final = 0x1C

KNOWN_CMDS: Final[frozenset[int]] = frozenset({CMD_WRITE_PARAM, CMD_READ_BLOCK, CMD_WRITE_DSP})

# CMD 0x04 registers
REG_FIRMWARE: Final = 0x80F0
REG_KEEPALIVE: Final = 0xA515
REG_INIT: Final = 0x9909

# Noise gate — FACTORY-LOCKED (manual: "do not operate by yourself"). Three ops
# live-captured 2026-07-06 via the uhid shim:
#   GET (measure): CMD 0x04 WRITE_PARAM reg 0xa212 @ addr 0x00b0, magic csum 0x94
#                  -> e0 a2 04 00 b0 00 12 a2 94  (triggers the device to measure
#                  the current noise floor; the value returns on the read side /
#                  CH0 master block [27:31], factory -88.0)
#   SET (apply):   CMD 0x08 sub 0x12 @ addr 0x00b7, float32 dB threshold (same
#                  float-write family as master volume) -> ...12 <f32 dB>
#   ON/OFF:        CMD 0x05 selector 0x29 @ addr 0x00b7, byte[7]=1 on / 0 off
#                  -> off: e0 a2 05 00 b7 00 29 00 c0
REG_NOISE_GATE: Final = 0xA212
NOISE_GATE_GET_CSUM: Final = 0x94
SUB_NOISE_GATE_SET: Final = 0x12
SUB_NOISE_GATE_ONOFF: Final = 0x29

# CMD 0x05 session open (usb1.pcapng frame 107) — must be sent once after
# connecting or the device answers READ_BLOCK with a short ee55 refusal ACK
SESSION_OPEN_ADDR: Final = 0x00B7
SUB_SESSION_OPEN: Final = 0x1103

# CMD 0x08 is the volume-write command (float32 dB at [7:11], checksum at [11]),
# live-captured 2026-07-05/06 via the uhid shim from the vendor app's own
# fader traffic. The sub-byte at [6] + addr select the target:
#   sub 0x0c, addr 0x00b7  -> master (Main) volume
#   sub 0x03, addr 0xNNb7  -> channel N output fader/gain
# CMD 0x08's other sub-family (0x06, e.g. sub=0206/8206) is unrelated and
# still unidentified — CMD_UNKNOWN_08 covers that one.
CMD_WRITE_MASTER_VOLUME: Final = 0x08  # == the volume-write command; kept name for back-compat
SUB_MASTER_VOLUME: Final = 0x0C
SUB_CHANNEL_GAIN: Final = 0x03
# sub 0x04, addr 0xNNb7 -> channel N time-alignment delay, float32 milliseconds
# (live-verified CH2 -> 1.512 ms, 2026-07-06). The app's cm/inch modes convert
# to ms before sending.
SUB_CHANNEL_DELAY: Final = 0x04

# CMD 0x08 sub 0x06 — preset SAVE / RECALL (slots M1..M6), live-captured
# 2026-07-06 via the uhid shim. addr 0x00b7 (global). This is the "0x06
# sub-family" the older notes flagged as unidentified. byte[7] encodes both the
# operation and the slot:
#   save:   0x80 | slot   (M1..M6 -> 0x81..0x86)
#   recall: slot           (M1..M6 -> 0x01..0x06)
# byte[8:11] are stale buffer bytes (ignored by the device; the builder zeros
# them). Checksum at [11] = (sum(pkt[4:11]) - 0x20) & 0xFF. byte[12] trailer =
# 0x80 (save) / 0x00 (recall). On recall the app also emits a 0x1c walking-bit
# refresh and re-reads every channel, but the device applies the preset on this
# single packet. Verified byte-perfect: saves M1/M2/M5/M6, recalls M3/M5.
SUB_PRESET: Final = 0x06
PRESET_SAVE_FLAG: Final = 0x80
PRESET_SLOT_MIN: Final = 1
PRESET_SLOT_MAX: Final = 6

# CMD 0x05 mute toggle, live-captured 2026-07-06 via the uhid shim
# (docs/LINUX_UHID_SHIM_PLAN.md). byte[7]=state (1=mute, 0=unmute); addr
# picks the target (0x00b7=master, 0xNNb7=channel N). Master and per-channel
# use DIFFERENT sub-bytes at byte[6] — an asymmetry, but both live-verified:
#   master  (ch0):  byte[6]=0x0d
#   channel (chN):  byte[6]=0x01  (LE u16 sub 0x0101 mute / 0x0001 unmute)
# The per-channel form is what earlier notes mislabelled a "commit trigger".
SUB_MUTE_MASTER: Final = 0x0D
SUB_MUTE_CHANNEL: Final = 0x01
MUTE_ON: Final = 0x01
MUTE_OFF: Final = 0x00

# CMD 0x05 phase invert, live-captured 2026-07-06 (channel 6). Same channel-
# flag family as mute: addr=0xNNb7, byte[6]=selector, byte[7]=state. byte[7]:
# 1 = 180° (inverted), 0 = 0° (normal).
SUB_PHASE: Final = 0x02

# CMD 0x05 EQ pass/bypass, live-captured 2026-07-06 (channel 7). Channel-flag
# selector 0x07: byte[7]=1 bypasses the channel EQ, 0 engages it.
SUB_EQ_PASS: Final = 0x07

# EQ RST (reset) byte[7]: a channel number 1..10 resets that channel ("current"),
# while 0xff resets ALL channels ("All" dialog option) — live-captured
# 2026-07-06: e0 a2 05 00 b7 00 07 ff 9d.
EQ_RESET_ALL: Final = 0xFF

# CMD 0x05 speaker type, live-captured 2026-07-06 (channel 3). Same opcode as
# the channel-flag family but with its own selector byte[6]=0x30 and a 1..6
# ENUM in byte[7] (not a 0/1 bool). Enum follows the app's menu order:
#   0x01 HF, 0x02 MF, 0x03 LF, 0x04 MHF, 0x05 MLF, 0x06 FF
# Verified byte-perfect on CH3 for HF(1), LF(3), FF(6); MF/MHF/MLF interpolated.
# The app also appends a fixed 5-byte trailer (a0 41 78 26 1f) at [9:14] that
# is NOT covered by the checksum (byte[8] = (sum(pkt[4:8]) - 0x20)) — it is
# stale app-buffer data the firmware ignores, so we send a clean zero trailer.
SUB_SPEAKER_TYPE: Final = 0x30
SPEAKER_TYPE_HF: Final = 0x01
SPEAKER_TYPE_MF: Final = 0x02
SPEAKER_TYPE_LF: Final = 0x03
SPEAKER_TYPE_MHF: Final = 0x04
SPEAKER_TYPE_MLF: Final = 0x05
SPEAKER_TYPE_FF: Final = 0x06
SPEAKER_TYPE_NAMES: Final[dict[int, str]] = {
    SPEAKER_TYPE_HF: "HF (high freq)",
    SPEAKER_TYPE_MF: "MF (mid freq)",
    SPEAKER_TYPE_LF: "LF (low freq)",
    SPEAKER_TYPE_MHF: "MHF (mid-high freq)",
    SPEAKER_TYPE_MLF: "MLF (mid-low freq)",
    SPEAKER_TYPE_FF: "FF (full freq)",
}
_SPEAKER_TYPE_CODES: Final[dict[str, int]] = {
    "hf": SPEAKER_TYPE_HF,
    "mf": SPEAKER_TYPE_MF,
    "lf": SPEAKER_TYPE_LF,
    "mhf": SPEAKER_TYPE_MHF,
    "mlf": SPEAKER_TYPE_MLF,
    "ff": SPEAKER_TYPE_FF,
}


def speaker_type_code(name: str) -> int:
    """Map a speaker-type name (hf/mf/lf/mhf/mlf/ff) to its byte[7] code."""
    code = _SPEAKER_TYPE_CODES.get(name.strip().lower())
    if code is None:
        raise ValueError(
            f"unknown speaker type {name!r}; use one of: "
            f"{', '.join(_SPEAKER_TYPE_CODES)}"
        )
    return code


# CMD 0x1c bridge (CH7+CH8 — the only bridgeable pair on this device),
# live-captured 2026-07-06. addr=0x00b7, byte[6]=sub 0x28, then a fixed
# 23-byte "walking-bit" payload [8:31] with the bridge state in byte[19]
# (bit 0x80: set = bridged), checksum at byte[31] = (sum(pkt[4:31]) - 0x20).
# The payload is the channel-group table (see SUB_LINK below): the bridge is
# group {7,8}, i.e. entry 7 = 0x00c0. The companion sub-0x21 packet the app
# sends first is the LINK table reset, not a refresh. Checksum spans [4:31],
# unlike the short commands' [4:13] — compute it explicitly.
CMD_BRIDGE: Final = 0x1C
SUB_BRIDGE: Final = 0x28
BRIDGE_STATE_OFFSET: Final = 19       # byte[19]
BRIDGE_STATE_BIT: Final = 0x80        # OR'd into byte[19] when bridged
BRIDGE_CHECKSUM_OFFSET: Final = 31    # byte[31]
# Fixed payload [8:31] captured live (unbridged base; byte[19]=0x40 here, at
# index 11 of this slice). build_bridge sets/clears the 0x80 bit on top.
BRIDGE_PAYLOAD_TEMPLATE: Final = bytes([
    0x00, 0x02, 0x00, 0x04, 0x00, 0x08, 0x00, 0x10, 0x00, 0x20, 0x00, 0x40,
    0x00, 0x80, 0x00, 0x00, 0x01, 0x00, 0x02, 0x00, 0x04, 0x00, 0x08,
])

# CMD 0x1c CHANNEL-GROUP TABLES (decoded 2026-12-09 from the vendor app).
# Both the bridge (sub 0x28) and the channel LINK (sub 0x21) packets carry the
# same 12-entry table: u16 LE per channel at [7:31] (entry n at 7+2*(n-1)),
# each a bitmask of the channels grouped with channel n. Ungrouped = own bit
# only (0x0001, 0x0002, ... 0x0800 — 12 slots, the amp uses 10). The lowest
# channel of a group holds the OR of the group; the others keep their own bit
# (app: ticking CH2+CH3 while on CH1 -> entry1 = 0x0007). Bridge = group {7,8}
# in the sub-0x28 table. Checksum at byte[31] = (sum(pkt[4:31]) - 0x20).
# The app sends a link reset (identity sub-0x21 table) before every bridge
# change (its dialog: "Bridge will clear the existing Link") and after a
# preset recall / factory reset.
SUB_LINK: Final = 0x21
# The mask of a group sits in the entry of the channel that was SELECTED when the
# group was last edited (the "leader"), not necessarily the lowest (2026-12-14:
# CH4 selected + tick CH1 -> entry4 = 0x0019, entry1 = 0x0001).
GROUP_TABLE_OFFSET: Final = 7
GROUP_TABLE_ENTRIES: Final = 12

# CMD 0x05 @ 0x00b7, selector 0x70 — input SENSITIVITY (Option > Sensitivity),
# byte[7] = 0 (6 V) / 1 (20 V) / 2 (36 V). Captured from the app 2026-12-09.
SUB_SENSITIVITY: Final = 0x70
SENSITIVITY_CODES: Final[dict[str, int]] = {"6v": 0, "20v": 1, "36v": 2}

# CMD 0x05 @ 0x00b7, selector 0x0b — delay display UNIT stored on the device
# (MS/CM/IN tick boxes): byte[7] = 0 ms / 1 cm / 2 inch. Display-only: delay
# writes are always float milliseconds (the app converts cm at 34.0 cm/ms).
SUB_DELAY_UNIT: Final = 0x0B
DELAY_UNIT_CODES: Final[dict[str, int]] = {"ms": 0, "cm": 1, "inch": 2}

# DANGER — FACTORY RESET is CMD 0x05 @ 0x00b7, selector 0x01, byte[7]=0xcc
# (e0 a2 05 00 b7 00 01 cc 64; Option > Factory Reset, captured 2026-12-09).
# Selector 0x01 is the per-channel MUTE selector, so a "mute" sent to the
# MASTER address (ch 0) lands in the factory-reset register. Never build
# selector 0x01 at addr 0x00b7 (build_mute(0) correctly uses 0x0d).
SUB_FACTORY_RESET: Final = 0x01
FACTORY_RESET_CODE: Final = 0xCC

# Value ranges the vendor app enforces (captured 2026-12-09 by driving each
# control to both ends): channel fader OFF = -60.0 dB .. 0.0 dB, Main -60 ..
# +6 dB, EQ band gain +-12 dB, delay 0 .. 20.01 ms (typing 999 sends 20.01),
# crossover 20 .. 20600 Hz (20600 = LPF "OFF").
# Corrected 2026-12-14 (feature 004, vendor app under wine): the crossover
# minimum is 19.6 Hz (HPF "OFF" = 19.6, `cd cc 9c 41`), the EQ band frequency
# minimum is 19.7 Hz (`9a 99 9d 41`) and the EQ Q maximum is 15.0 (typing 30
# sent byte 0x96 = 150).
CHANNEL_GAIN_RANGE_DB: Final = (-60.0, 0.0)
MASTER_VOLUME_RANGE_DB: Final = (-60.0, 6.0)
EQ_GAIN_RANGE_DB: Final = (-12.0, 12.0)
DELAY_RANGE_MS: Final = (0.0, 20.01)
FREQ_RANGE_HZ: Final = (19.6, 20600.0)  # HPF/LPF; 19.6 = HPF "OFF", 20600 = LPF "OFF"
EQ_FREQ_RANGE_HZ: Final = (19.7, 20600.0)
HPF_OFF_HZ: Final = 19.6
Q_RANGE: Final = (0.4, 15.0)  # the app clamps at 15 (manual says 20); q_byte = round(Q*10)

# CMD 0x0a sub-addresses (known)
SUB_HPF_FREQ: Final = 0x05
SUB_GAIN: Final = 0x26
# EQ band write, live-captured 2026-07-06 (ch1: band 18/1 kHz +6.0 dB, and
# band 8/100 Hz -5.0 dB). One WRITE_DSP carries the whole band: the sub-byte
# at [6] selects the band slot (sub = 0x08 + (band-1), so band 1..31 -> sub
# 0x08..0x26); float32 center freq at [7:11] (settable per band); gain byte at
# [11] (db_to_byte); Q byte at [12] (default 0x0a). No [14:16] trailer, no
# commit. Gain verified on 2 bands; freq-move and Q-change not yet captured.
EQ_BAND_SUB_BASE: Final = 0x08


def eq_band_sub(band: int) -> int:
    """Sub-byte at [6] for EQ band `band` (1..31)."""
    if not 1 <= band <= EQ_BAND_COUNT:
        raise ValueError(f"band must be 1..{EQ_BAND_COUNT}, got {band}")
    return EQ_BAND_SUB_BASE + (band - 1)

# CMD 0x0a sub 0x06 = LPF freq (HPF is 0x05). Same packet shape as HPF:
# freq float [7:11], slope byte [11], filter-type byte [12]. Live-verified
# 2026-07-06 (ch8 LPF 80->85 Hz, slope 24->48, type link->bessel).
SUB_LPF_FREQ: Final = 0x06

# CMD 0x0a type bytes
TYPE_GAIN: Final = 0x0A

# HPF/LPF byte[12] filter type — live-verified 2026-07-06. The old TYPE_HPF=0x00
# was actually the Linkwitz-Riley code, not an "HPF marker".
FILTER_LINKWITZ_RILEY: Final = 0x00
FILTER_BESSEL: Final = 0x01
FILTER_BUTTERWORTH: Final = 0x02
FILTER_TYPE_NAMES: Final[dict[int, str]] = {
    FILTER_LINKWITZ_RILEY: "Linkwitz-Riley",
    FILTER_BESSEL: "Bessel",
    FILTER_BUTTERWORTH: "Butterworth",
}
_FILTER_TYPE_CODES: Final[dict[str, int]] = {
    "lr": FILTER_LINKWITZ_RILEY,
    "linkwitz-riley": FILTER_LINKWITZ_RILEY,
    "linkwitz": FILTER_LINKWITZ_RILEY,
    "bessel": FILTER_BESSEL,
    "butterworth": FILTER_BUTTERWORTH,
    "butter": FILTER_BUTTERWORTH,
}


def filter_type_code(name: str) -> int:
    """Map a filter-type name (bessel/butterworth/lr) to its byte."""
    code = _FILTER_TYPE_CODES.get(name.strip().lower())
    if code is None:
        raise ValueError(f"unknown filter type {name!r}; use bessel, butterworth, or lr")
    return code

# HPF/LPF slope codes — live-verified 2026-07-06 by sweeping ch8 HPF slope
# through all 8 steps (6..48 dB/oct → byte 0x00..0x07). Linear:
#   dB/oct = (code + 1) * 6   ⇔   code = dB/oct / 6 - 1
# This CORRECTS the earlier guess (0x03 was mislabelled 12 dB — it's 24 dB;
# only 0x05=36 dB was right). dsp_m2.dat's "unknown 0x01" is simply 12 dB.
SLOPE_STEP_DB: Final = 6
SLOPE_CODE_MIN: Final = 0x00   # 6 dB/oct
SLOPE_CODE_MAX: Final = 0x07   # 48 dB/oct
KNOWN_SLOPES: Final[frozenset[int]] = frozenset(range(SLOPE_CODE_MIN, SLOPE_CODE_MAX + 1))
SLOPE_NAMES: Final[dict[int, str]] = {
    c: f"{(c + 1) * SLOPE_STEP_DB} dB/oct" for c in range(SLOPE_CODE_MIN, SLOPE_CODE_MAX + 1)
}
# Back-compat aliases (values corrected to the verified encoding)
SLOPE_12DB: Final = 0x01
SLOPE_36DB: Final = 0x05


def slope_db_to_byte(db_per_oct: int) -> int:
    """Encode an HPF/LPF slope (dB/oct) to its code. dB must be a 6..48 multiple of 6."""
    code = db_per_oct // SLOPE_STEP_DB - 1
    if db_per_oct % SLOPE_STEP_DB or not SLOPE_CODE_MIN <= code <= SLOPE_CODE_MAX:
        raise ValueError(f"slope must be a multiple of 6 in 6..48 dB/oct, got {db_per_oct}")
    return code


def slope_byte_to_db(code: int) -> int:
    """Decode a slope code to dB/oct = (code + 1) * 6."""
    return (code + 1) * SLOPE_STEP_DB

# IN status codes
STATUS_ACK_SHORT: Final = 0x0002   # magic=eebb; generic ack, also initial "not connected"
STATUS_KEEPALIVE: Final = 0x000F
STATUS_INIT: Final = 0x002F
STATUS_FIRMWARE: Final = 0x006A
STATUS_MASTER: Final = 0x008D
STATUS_CHANNEL: Final = 0x00F6
KNOWN_STATUSES: Final[frozenset[int]] = frozenset({
    STATUS_ACK_SHORT, STATUS_KEEPALIVE, STATUS_INIT,
    STATUS_FIRMWARE, STATUS_MASTER, STATUS_CHANNEL,
})

# Input source IDs — keepalive byte [11]; live-mapped 2026-07-05 by cycling
# the remote panel's source menu (IDs follow the menu order). These are the
# read-side IDs, which also match the LOW-source write enum below.
SOURCE_NAMES: Final[dict[int, str]] = {
    0x00: "high level",
    0x01: "low level",
    0x02: "opt",
    0x03: "USB AUDIO",
}

# Input source SELECT writes — live-captured 2026-07-06 via the uhid shim. The
# app has TWO independent source registers (two dropdowns), both CMD 0x05 at
# the global addr 0x00b7 with a channel-flag-style shape (byte[6]=selector,
# byte[7]=code, byte[8]=checksum, plus a fixed stale trailer the checksum
# ignores):
#   LOW source  (normal-priority selector): selector 0x26, byte[7] = SOURCE_NAMES
#               enum (0=high level, 1=low level, 2=opt, 3=USB audio). byte[7]=0/1
#               verified byte-perfect; 2/3 follow the confirmed read IDs.
#   HIGH source (high-priority auto-switch): selector 0x0e, byte[7] = 0=BT,
#               1=USB disk. Both verified byte-perfect.
SUB_SOURCE_LOW: Final = 0x26
SUB_SOURCE_HIGH: Final = 0x0E
SOURCE_LOW_NAMES: Final[dict[int, str]] = SOURCE_NAMES
SOURCE_HIGH_NAMES: Final[dict[int, str]] = {0x00: "BT", 0x01: "USB disk"}
_SOURCE_LOW_CODES: Final[dict[str, int]] = {
    "high-level": 0x00, "high level": 0x00, "hl": 0x00,
    "low-level": 0x01, "low level": 0x01, "ll": 0x01,
    "opt": 0x02, "optical": 0x02, "toslink": 0x02,
    "usb-audio": 0x03, "usb audio": 0x03, "usb-au": 0x03,
}
_SOURCE_HIGH_CODES: Final[dict[str, int]] = {
    "bt": 0x00, "bluetooth": 0x00, "ble": 0x00,
    "usb-disk": 0x01, "usb disk": 0x01, "udisk": 0x01, "u-disk": 0x01,
}


def source_low_code(name: str) -> int:
    """Map a low-source name to its byte[7] code (high-level/low-level/opt/usb-audio)."""
    code = _SOURCE_LOW_CODES.get(name.strip().lower())
    if code is None:
        raise ValueError(
            f"unknown low source {name!r}; use one of: high-level, low-level, opt, usb-audio"
        )
    return code


def source_high_code(name: str) -> int:
    """Map a high-source name to its byte[7] code (bt/usb-disk)."""
    code = _SOURCE_HIGH_CODES.get(name.strip().lower())
    if code is None:
        raise ValueError(f"unknown high source {name!r}; use one of: bt, usb-disk")
    return code

# CMD 0x20 routing matrix write — one packet per OUTPUT channel (addr 0x0Nb7)
# carrying that output's whole crosspoint row. Crosspoint byte = 0x80 + percent
# (0..100): 0x80 = 0%, 0xe4 = 100%. Checksum at byte[35] = (sum(pkt[4:35]) -
# 0x20) & 0xFF.
#
# RE-DECODED 2026-12-09 by diffing the vendor app (wine + uhid shim) against
# the builder — the 2026-07-06 decode was wrong. There are TWO banks of the six
# analog inputs, and which one the app's "IN-1..IN-6" columns edit depends on
# the selected low source:
#   [7:13]   IN-1..IN-6, HIGH-LEVEL (speaker-level) inputs  (low source = High Level)
#   [15:21]  IN-1..IN-6, LOW-LEVEL (RCA) inputs             (low source = Low Level)
#   [23:29]  BT-L, BT-R, UDISK-L, UDISK-R, OPT-L, OPT-R
#   [31:33]  USB-L, USB-R
# [6], [13:15], [21:23] are 0x00 and [29:31] / [33:35] are two not-yet-
# understood bytes pairs (values WITHOUT the 0x80 bit, e.g. 64 00 / 32 32).
# What the old decode called a "structural one-hot self-marker" was simply the
# factory-default low-level routing (LL-n -> CHn at 100%; CH7/CH8 sub pair =
# LL-1/LL-2 at 50%).
#
# The row is EXACTLY the channel READ_BLOCK's bytes [0:29] (pkt[k] = block[k-6]):
# the app writes back the row it read with only the edited crosspoint changed
# (verified on CH3/CH7/CH9/CH10). So routing writes are read-modify-write —
# writing a template would silently clobber the other bank and unknown bytes.
CMD_ROUTING: Final = 0x20
ROUTING_LEVEL_BASE: Final = 0x80          # crosspoint byte = 0x80 + percent
ROUTING_ROW_START: Final = 6              # pkt[6:35] == channel block [0:29]
ROUTING_ROW_LEN: Final = 29
ROUTING_CHECKSUM_OFFSET: Final = 35
ROUTING_CROSSPOINTS: Final[dict[str, int]] = {
    **{f"HL-{i}": 6 + i for i in range(1, 7)},    # 7..12  high-level IN-1..6
    **{f"LL-{i}": 14 + i for i in range(1, 7)},   # 15..20 low-level (RCA) IN-1..6
    "BT-L": 23, "BT-R": 24, "UDISK-L": 25, "UDISK-R": 26, "OPT-L": 27, "OPT-R": 28,
    "USB-L": 31, "USB-R": 32,
}
ROUTING_INPUT_NAMES: Final[list[str]] = list(ROUTING_CROSSPOINTS)

# Channel addressing
NUM_CHANNELS: Final = 10
CHANNEL_ADDR_BASE: Final = 0x00B7
CHANNEL_ADDR_STRIDE: Final = 0x0100

# Gain encoding
GAIN_MUTE_BYTE: Final = 0x80
GAIN_ZERO_BYTE: Final = 0x78

# Keepalive interval. The Windows app polls reg 0xa515 every ~500 ms over USB
# (PROTOCOL.md "Keepalive"); whether the device actually drops the session
# when it goes quiet has not been measured.
KEEPALIVE_INTERVAL_S: Final = 0.45
# Over BLE one keepalive round-trip is itself ~0.3-0.5 s (docs/findings/BLE.md
# "Timing"), so the USB cadence would hog the link about half the time. 1 s
# keeps the poll well below any plausible idle drop while leaving room for
# real commands. Not yet soak-tested live over BLE.
BLE_KEEPALIVE_INTERVAL_S: Final = 1.0

# WRITE_DSP trailer at [14:16] — meaning unknown, consistently observed
WRITE_DSP_TRAILER: Final = bytes([0x00, 0x10])

# Fixed float reference in WRITE_DSP GAIN commands (always 20000.0)
WRITE_DSP_GAIN_FLOAT_REF: Final = 20000.0

# EQ — 31 standard 1/3-octave band centers
EQ_BAND_CENTERS_HZ: Final[list[float]] = [
    20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160,
    200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600,
    2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000,
]

EQ_DEFAULT_Q_BYTE: Final = 0x0A
# Plausible Q byte range: the manual gives Q = 0.4 .. 20, and q_byte = Q * 10.
# Anything outside is a decode problem, not a user setting.
EQ_Q_MIN_BYTE: Final = 0x04
EQ_Q_MAX_BYTE: Final = 0xC8
EQ_BAND_COUNT: Final = 31
EQ_BAND_STRIDE: Final = 6

# LPF "bypass" frequency used when filter is off
LPF_BYPASS_HZ: Final = 20600.0

# CMD 0x2c @ 0x00b7, byte[6]=0xc0 — all ten channel gains as float32 dB at
# [7:47], checksum at [47] = (sum(pkt[4:47]) - 0x20) & 0xff. The vendor app
# sends it after a gain change while channel links exist (2026-12-14).
CMD_GAIN_VECTOR: Final = 0x2C
SUB_GAIN_VECTOR: Final = 0xC0
GAIN_VECTOR_OFFSET: Final = 7
GAIN_VECTOR_CHECKSUM_OFFSET: Final = 47
