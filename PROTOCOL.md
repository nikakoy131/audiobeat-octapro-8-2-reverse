# PROTOCOL.md — Audiobeat OctaPro 8.2 / SP601 USB HID Protocol

Reverse engineered from:
- usb1.pcapng (2736 packets, enumeration + full readback)
- usb2.pcapng (566 packets, live EQ parameter changes)
- dsp_m2.dat  (preset export file, 2387 bytes)

---

## Device

| Field | Value |
|-------|-------|
| Brand | Audiobeat OctaPro 8.2 |
| OEM | Guangzhou Nisson / Sennuopu HIFI-X12 |
| USB VID | 0x8888 |
| USB PID | 0x1234 |
| USB Name | "Car DSP AMP" (mfr: "AIGER") |
| Speed | USB Full Speed (12 Mb/s) |
| DSP chip | ADAU1452 (Analog Devices) |
| MCU | BMP885B |
| Firmware | A239-A-DP603-U5.6-250110-DSP1452-BMP885B |
| Channels | 10 (8 amplified + 2 line out) |
| Amplifier | AB×6 + D×2 |

---

## USB Transport

Transfer type: **HID CONTROL** (not Interrupt!)

| Direction | bmRequestType | bRequest | wValue | wIndex | wLength |
|-----------|--------------|----------|--------|--------|---------|
| OUT (host→device) | 0x21 | 0x09 SET_REPORT | 0x0200 (Output, report ID 0) | 0x0004 | 256 |
| IN  (device→host) | 0xa1 | 0x01 GET_REPORT | 0x0100 (Input, report ID 0) | 0x0004 | 256 |

SETUP (8 bytes) + 256-byte payload = 264 bytes per transaction.

The protocol lives on **interface 4** (wIndex=4), a HID-class interface with
**no interrupt endpoints** — non-compliant per the HID spec, so OS HID stacks
do not bind to it (on macOS it does not exist as a HID device at all; hidapi
only sees interface 3, the media-key remote). Talk to it with **libusb**
(pyusb), claiming the unclaimed interface 4 and issuing the two control
transfers above per transaction. Verified live on macOS 2026-07-04, firmware
`A239-A-DP603-U5.6-250110-DSP1452-BMP885`.

**OS HID layer (emulator path).** The uhid emulator (`scripts/uhid_shim.py`) registers a
virtual HID device with the same report descriptor, so the kernel *does* bind it and exposes a
`/dev/hidrawN` node. `--transport hid` (`HidLayerTransport`) uses it: `write()` of a 257-byte
output report (report ID 0 + 256 bytes) and the `HIDIOCGINPUT` ioctl for the answering input
report. Real hardware keeps report ID 0 in `buf[0]` (the usbhid driver returns 257 bytes); uhid
hands back the bare 256-byte payload, which the backend normalises. This path is for the emulator
and tests; on real hardware use the libusb transport. A Windows `hid.dll` backend is described
in the design notes but **not built yet** (follow-up F-005); the Windows engine build cannot reach
an amp until it exists.

Full interface map: 0 = audio control, 1/2 = audio streaming (USB Audio),
3 = HID consumer-control (volume/track/mute remote, 1-byte input report),
4 = HID DSP command channel (this protocol).

Interface 4's HID report descriptor (256-byte In + Out reports, 1-byte
Feature report, Usage Page `0xFF00`, no report IDs) and the full config
descriptor are dumped in [`docs/HID_DESCRIPTORS.md`](docs/HID_DESCRIPTORS.md)
— needed to build a virtual-device shim that the vendor app will enumerate.
Full shim design and rationale: [`docs/LINUX_UHID_SHIM_PLAN.md`](docs/LINUX_UHID_SHIM_PLAN.md).

---

## Packet Structure

### OUT (host → device): 256 bytes
```
[0]     0xe0          magic[0]
[1]     0xa2          magic[1]
[2]     CMD           command type
[3]     0x00          always 0
[4:6]   ADDR          target address, uint16 LE
[6:8]   REG/SUB       register or sub-address, uint16 LE
[8]     CSUM          checksum (see below)
[9:]    DATA          command payload
```

### IN (device → host): 256 bytes
```
[0]     STATUS_LO
[1]     STATUS_HI
[2:4]   0xe0 0xa2     magic echo
[4:6]   DATA_LEN      uint16 LE
[6:8]   ADDR          echo of request address
[8:]    DATA          response payload
```

---

## Checksum Formula

**Universal for all commands:**
```
csum = (sum(pkt[4:13]) - 0x20) & 0xFF
```
i.e. sum of: addr_lo + addr_hi + sub + data_bytes[0..4], minus 32, mod 256.

### Length field (observed 2026-12; offline, `tests/test_protocol_length_field.py`)

Bytes `[2:4]` of every OUT packet are a little-endian length: `u16 + 4` equals the meaningful
packet length (checksum byte included, zero padding excluded). The "CMD byte" is therefore the
low byte of that length. Every builder in `protocol/packet.py` agrees:

| CMD (`[2]`) | meaningful length | notes |
|---|---|---|
| `0x04` | 8 | no checksum; byte `[8]` of a USB report is a stale leftover |
| `0x05` | 9 | session open, READ_BLOCK, channel flags, source, sensitivity, delay unit |
| `0x08` | 12 | float writes, preset save/recall |
| `0x0a` | 14 | WRITE_DSP, checksum at `[13]` |
| `0x1c` | 32 | link / bridge group table |
| `0x20` | 36 | routing row |
| `0x2c` | 48 | all-gain vector |

The same field in a response gives the BLE frame length (`u16 + 4`, see BLE.md "Response
framing"). Over BLE the packet is sent at exactly this length, not padded to 256 bytes.

### Channel-block trailer checksum (BLE frame layout)

A channel READ_BLOCK response carries a checksum in its last meaningful byte:
`frame[245] == (sum(frame[2:245]) - 0x12) & 0xFF` (frame = the BLE response, 246 bytes, no
status word; the USB `InPacket` equivalent is shifted by the 2-byte status word). Evidence: all
ten channel blocks in the shipped fixture (`src/octapro/transport/fake_device.json`, loaded by
`transport.amp_state.load_fixture`) and the paired request/response replay table
(`scripts/build_replay_table.py`) satisfy it; `AmpState` recomputes it after every write, and
`ble_frame.channel_trailer_ok` checks it. A reassembled block that fails the check (a duplicated
or lost notification chunk) is discarded and read again. Cross-reference: BLE.md "Desktop app".
BLE drops the two trailing zero bytes of a block, so a BLE block is 2 bytes shorter than the USB
one; the engine pads them back before parsing.

### Write semantics over BLE

A write (anything except READ_BLOCK and the CMD 0x04 queries at `0x00b0`) is answered only by
short ACK frames (`ee bb`, `ee 55`, `be 70 1d 00`, `be 70 22`), never by an `e0 a2` echo. The
vendor app (and, per the owner's field-tested Android app, the desktop design) therefore treats a
write as complete on the GATT write acknowledgement. Unverified on hardware by this repository:
the only evidence is that Android app's behaviour; a read-back (READ_BLOCK) is the way to confirm
a write took effect. Earlier text in this repo that implies `octaproctl --transport ble write`
returned a verified reply is historical (see BLE.md).

---

## Command Types

| CMD  | Name        | Description |
|------|-------------|-------------|
| 0x04 | WRITE_PARAM | Write single register parameter |
| 0x05 | READ_BLOCK  | Read full channel parameter block |
| 0x08 | ?           | Unknown (seen in handshake) |
| 0x0a | WRITE_DSP   | Write DSP RAM parameter (with float) |
| 0x1c | ?           | Unknown (seen in handshake) |

---

## CMD 0x05 — READ_BLOCK

Reads the full state of one channel (256 bytes).

```
OUT: e0 a2 05 00  b0 00  04 CH  CS  00...
                               ^
                               channel: 0x00=master, 0x01..0x0a=CH1..CH10
     csum = 0x94 + channel
```

Response: `f6 00 e0 a2 f2 00 b0 CH [256 bytes data]`

Checksum table:
| CH | csum |
|----|------|
| 0x00 | 0x94 |
| 0x01 | 0x95 |
| 0x0a | 0x9e |

---

## CMD 0x0a — WRITE_DSP (real-time parameter write)

Full 16-byte layout (verified by checksum analysis):

```
[0]     0xe0
[1]     0xa2
[2]     0x0a        CMD
[3]     0x00
[4:6]   ADDR        channel base address, uint16 LE  (CHn = 0x00b7 + n*0x0100)
[6]     SUB         parameter index within the channel block
[7:11]  float32 LE  parameter value
[11]    PARAM_BYTE  slope code (HPF) or gain byte (GAIN)
[12]    TYPE_BYTE   parameter qualifier: 0x00=HPF, 0x0a=GAIN
[13]    CSUM        checksum = (sum(pkt[4:13]) - 0x20) & 0xFF
[14]    0x00
[15]    0x10
```

**CSUM for 0x0a is at byte [13], NOT byte [8] like other commands.**

### Channel base address formula

`ADDR = 0x00b7 + channel_number × 0x0100`

| CH | ADDR   |   | CH | ADDR   |
|----|--------|---|----|--------|
|  1 | 0x01b7 |   |  6 | 0x06b7 |
|  2 | 0x02b7 |   |  7 | 0x07b7 |
|  3 | 0x03b7 |   |  8 | 0x08b7 |
|  4 | 0x04b7 |   |  9 | 0x09b7 |
|  5 | 0x05b7 |   | 10 | 0x0ab7 |

> **Correction from earlier docs:** The stride is **0x0100** (256) per channel,
> not 0x0200. The apparent 0x200 difference between 0x07b7 and 0x09b7 is because
> those examples happened to use CH7 and CH9 (two channels apart).

### Known parameter sub-addresses

| SUB  | byte[11]  | byte[12]  | Parameter | float32 meaning |
|------|-----------|-----------|-----------|-----------------|
| 0x05 | slope     | filter type | HPF | frequency Hz |
| 0x06 | slope     | filter type | LPF | frequency Hz |
| 0x08+band-1 | gain | Q byte | EQ band | center freq Hz |

Fully live-decoded 2026-07-06 — see "HPF/LPF crossover" and "EQ band" below.

**Slope code** (byte[11]) = `dB/oct = (code+1)*6`: `0x00`=6 … `0x05`=36 … `0x07`=48.
**Filter type** (byte[12]): `0x00`=Linkwitz-Riley, `0x01`=Bessel, `0x02`=Butterworth.

**How the vendor app DRAWS these filters (2026-12-14).** The packets above were verified byte-identical
to the original's for all 96 slope/type/freq combinations; the original's EQ graph does not draw a true
filter of that slope though. Its curve code (EXE, disassembled) is one RBJ biquad at a fixed corner
w0 = pi/2 with Q by type (LR 0.64, Bessel 0.72, Butterworth 0.67), scaled by slope/12 in dB, with a
linear template-to-frequency map (w/w0 = 1 + log10(f/fc)/0.7785) on a 512-point 10.6 Hz..28.5 kHz grid;
OFF (HPF <= 19.7 Hz, LPF >= 20600 Hz) is flat. `protocol/response.py` and the desktop app's
`eq-math.ts` reproduce that DRAWING model (pixel fit rms 0.06-0.14 dB). It is not the amp's real DSP
response, which is unknown without hardware.

### HPF frequency example (CH7, older pcap — note the trailer)

```
e0 a2 0a 00 b7 07 05 cd cc a0 41 05 00 22 00 10  (HPF=20.1 Hz, LR, 36 dB/oct)
```
This older capture has `00 10` at [14:16]; the current app sends `00 00`
there. The trailer is outside the checksum ([13]) and ignored by the device.

Byte map for first packet:
```
e0 a2 0a 00 | b7 07 | 05 | cd cc a0 41 | 05 | 00 | 22 | 00 10
  magic       addr    sub   float=20.1   slp  typ  csum tail
```

### Channel GAIN example (CH9):

```
e0 a2 0a 00 b7 09 26 00 40 9c 46 79 0a 6b 00 10  (gain=+0.1 dB)
e0 a2 0a 00 b7 09 26 00 40 9c 46 dc 0a ce 00 10  (gain=+10.0 dB)
```

Gain byte encoding: `gain_dB = (byte - 0x78) / 10.0`

| byte | dB      |   | byte | dB     |
|------|---------|---|------|--------|
| 0x80 | -inf (mute) | | 0x78 | 0.0  |
| 0x6e | -1.0    |   | 0x88 | +1.6   |
| 0x5a | -3.0    |   | 0xdc | +10.0  |

---

## CMD 0x04 — WRITE_PARAM

```
e0 a2 04 00  b0 00  REG_LO REG_HI  CSUM  DATA...
```

| Register | Purpose |
|----------|---------|
| 0x80f0   | Read firmware string |
| 0xa515   | Keepalive (every ~500ms) |
| 0x9909   | Init param (unknown) |
| 0xa212   | Noise-gate measure (factory-locked) |

**CMD 0x04 carries no checksum.** The app reuses one 256-byte send buffer and
rewrites only the bytes each command needs, so byte[8] of a keepalive is
whatever the previous packet left there (`0x94` at connect is READ CH0's
checksum; after a mute it is the mute's checksum, after an HPF write `00 7a 45
04 …` — the HPF's float). The device accepts all of these. The same buffer
reuse explains every "stale trailer" noted elsewhere (speaker type, preset
`[8:13]`): bytes past a command's checksum are leftovers, not protocol.

---

## Handshake Sequence

```
1. Session open (MANDATORY — device refuses channel reads until sent):
   OUT: e0 a2 05 00 b7 00 03 11 ab 00...
   IN:  02 00 ee bb 00...
   Without this packet READ_BLOCK answers with a short refusal ACK
   `02 00 ee 55` instead of the channel block (verified on live device).

2. Init param:
   OUT: e0 a2 04 00 b0 00 09 99 ab 00...

3. Read firmware:
   OUT: e0 a2 04 00 b0 00 f0 80 ab 00...
   IN:  2f 00 e0 a2 2b 00 b0 00 09 "A239-A-DP603-U5.6-250110-DSP1452-BMP885B"

4. Read all channels:
   for ch in range(0x00, 0x0b):
       OUT: e0 a2 05 00 b0 00 04 CH (0x94+CH) 00...
       IN:  f6 00 e0 a2 f2 00 b0 CH [256 bytes]

5. Start keepalive loop (every ~500ms):
   OUT: e0 a2 04 00 b0 00 15 a5 94 00...
```

---

## Channel Data Block Layout

Used in both the **USB channel readback** (CMD 0x05 response) and the **.dat preset file**.

### USB channel readback (CMD 0x05 response data, 242 bytes after 8-byte IN header)

```
[0:29]   routing row — byte-identical to the CMD 0x20 write's pkt[6:35]
         (block[0]=0x00, HL bank [1:7], LL bank [9:15], BT/UDISK/OPT [17:23],
          USB [25:27]; 0x80+percent) ← corrected 2026-12-09, see "Routing matrix write"
  [29]     doubles as the MUTE flag        (0 = unmuted, 1 = muted)
  [30]     doubles as the PHASE INVERT flag (0 = 0°, 1 = 180°) ← decoded 2026-08-24
[31:35]  float32 LE  per-channel GAIN (dB)          ← decoded 2026-07-06
[35:39]  float32 LE  per-channel DELAY (ms)         ← decoded 2026-07-06
[39:43]  float32 LE  HPF frequency (Hz)
[43]     HPF slope code  (dB/oct = (code+1)*6)
[44]     HPF filter type (0=LR, 1=Bessel, 2=Butterworth)
[45:49]  float32 LE  LPF frequency (Hz)   20600.0 = bypass
[49]     LPF slope code
[50]     LPF filter type
[51]     unknown (0x00)
[52]     SPEAKER TYPE (1..6)  ← was mislabelled "EQ marker 0x06" (0x06=FF)
[53:239] EQ data — 31 bands × 6 bytes each
[239]    trailing byte (varies per channel)
[240:242] padding zeros
```

The hidden gain/delay/filter-type/speaker-type fields were verified 2026-07-06
against an app `.dat` export with known CH1 values (gain −10.0, delay 2.5 ms,
speaker type HF). The `.dat` block is this block shifted −1 (see below).

### .dat Preset File Format (US002)

```
Header: "US002" (5 bytes ASCII)
Body:   10 × 238 bytes  (one block per channel, stride confirmed)
```

> **Correction from earlier docs:** Block size is **238 bytes** (not 290), giving
> 5 + 10×238 = 2385 bytes (file is 2387 bytes with 2-byte terminator).

### .dat Channel Block (238 bytes)

```
[0:30]   Routing matrix — 30 bytes (device read-format)   [USB: cd[1:31]]
[30:34]  float32  per-channel GAIN (dB)                    [USB: cd[31:35]]
[34:38]  float32  per-channel DELAY (ms)                   [USB: cd[35:39]]
[38:42]  float32  HPF frequency (Hz)                       [USB: cd[39:43]]
[42]     HPF slope code
[43]     HPF filter type (0=LR, 1=Bessel, 2=Butterworth)
[44:48]  float32  LPF frequency (Hz)   20600.0 = bypass    [USB: cd[45:49]]
[48]     LPF slope code
[49]     LPF filter type
[50]     unknown (0x00)
[51]     SPEAKER TYPE (1..6 = HF/MF/LF/MHF/MLF/FF)
[52:238] EQ data — 31 bands × 6 bytes each                 [USB: cd[53:239]]
```

So `.dat block = device block [1:239]`. `preset import` pushes gain/delay/HPF/LPF/
speaker-type/EQ via the write commands (routing excluded — historically because
the read format was thought not to map to the CMD 0x20 write; it does, see
"Routing matrix write", so routing could now be round-tripped); `preset export` reads the 10 device blocks and
writes `US002 + 10×[1:239] + 00 00`.

### EQ Band structure (6 bytes × 31 bands)

31 bands, 1/3-octave from 20 Hz to 20 kHz:

```
[0:4]   float32 LE  center frequency (Hz)
[4]     gain byte: (byte - 0x78) / 10.0 dB  (same encoding as GAIN command)
[5]     Q byte  (0x0a = default Q; first band may differ)
```

Band center frequencies (confirmed from readback):

| # | Hz   | # | Hz   | # | Hz    | # | Hz    |
|---|------|---|------|---|-------|---|-------|
| 1 | 20   | 9 | 125  |17 | 800   |25 | 5000  |
| 2 | 25   |10 | 160  |18 | 1000  |26 | 6300  |
| 3 | 31.5 |11 | 200  |19 | 1250  |27 | 8000  |
| 4 | 40   |12 | 250  |20 | 1600  |28 | 10000 |
| 5 | 50   |13 | 315  |21 | 2000  |29 | 12500 |
| 6 | 63   |14 | 400  |22 | 2500  |30 | 16000 |
| 7 | 80   |15 | 500  |23 | 3150  |31 | 20000 |
| 8 | 100  |16 | 630  |24 | 4000  |   |       |

### Channel layout (from dsp_m2.dat)

| CH | Role      | LPF     | Routing |
|----|-----------|---------|---------|
| 1  | Front L   | 20600   | Out1 |
| 2  | Front R   | 20600   | Out2 |
| 3  | Mid/Rear L| 20600   | Out3 |
| 4  | Mid/Rear R| 20600   | Out4 |
| 5  | Tweeter L | 3500    | Out5 |
| 6  | Tweeter R | 3500    | Out6 |
| 7  | Sub L     | 80      | Out1+2 |
| 8  | Sub R     | 80      | Out1+2 |
| 9  | Line Out 1| 20600   | Out1 |
| 10 | Line Out 2| 20600   | Out2 |

---

## Reference Client (pyusb)

hidapi **cannot** be used: the DSP interface (4) has no interrupt endpoints,
so the OS HID stack never exposes it (see *USB Transport*). This pyusb client
is verified against a live device:

```python
import struct
import usb.core, usb.util

VID, PID, INTERFACE = 0x8888, 0x1234, 4

def open_device():
    dev = usb.core.find(idVendor=VID, idProduct=PID)
    assert dev, "device not connected"
    try:
        if dev.is_kernel_driver_active(INTERFACE):
            dev.detach_kernel_driver(INTERFACE)     # Linux
    except NotImplementedError:
        pass                                        # macOS: unclaimed anyway
    usb.util.claim_interface(dev, INTERFACE)
    transact(dev, make_cmd(0x05, 0x00b7, 0x1103))   # mandatory session open
    return dev

def transact(dev, payload: bytes) -> bytes:
    assert len(payload) == 256
    dev.ctrl_transfer(0x21, 0x09, 0x0200, INTERFACE, payload, timeout=1000)
    return bytes(dev.ctrl_transfer(0xA1, 0x01, 0x0100, INTERFACE, 256, timeout=1000))

def checksum(pkt) -> int:
    return (sum(pkt[4:13]) - 0x20) & 0xFF

def make_cmd(cmd, addr, sub, csum=None):
    pkt = bytearray(256)
    pkt[0]=0xe0; pkt[1]=0xa2; pkt[2]=cmd; pkt[3]=0x00
    struct.pack_into('<H', pkt, 4, addr)
    struct.pack_into('<H', pkt, 6, sub)
    pkt[8] = checksum(pkt) if csum is None else csum
    return bytes(pkt)

def read_channel(dev, ch: int) -> bytes:
    # wire bytes [6:8] = 04 CH  ->  LE u16 sub = (CH << 8) | 0x04
    return transact(dev, make_cmd(0x05, 0x00b0, (ch << 8) | 0x04, csum=0x94+ch))

def get_firmware(dev) -> str:
    r = transact(dev, make_cmd(0x04, 0x00b0, 0x80f0))
    s = r[10:80]                      # printable ASCII banner starts at [10]
    end = next((i for i, b in enumerate(s) if not 0x20 <= b <= 0x7e), len(s))
    return s[:end].decode()

def write_hpf(dev, addr: int, freq_hz: float, slope_code: int = 0x05):
    """Write HPF frequency. slope_code 0x05 observed for 36dB/oct."""
    pkt = bytearray(256)
    pkt[0]=0xe0; pkt[1]=0xa2; pkt[2]=0x0a; pkt[3]=0x00
    struct.pack_into('<H', pkt, 4, addr)
    pkt[6] = 0x05   # sub
    struct.pack_into('<f', pkt, 7, freq_hz)
    pkt[11] = slope_code
    pkt[12] = 0x00
    pkt[13] = checksum(pkt)
    return transact(dev, bytes(pkt))

def write_gain(dev, addr: int, gain_db: float):
    """gain_db in range -12.8..+12.7 (limited by byte encoding)"""
    gain_byte = max(0, min(255, int(round(gain_db * 10)) + 0x78))
    pkt = bytearray(256)
    pkt[0]=0xe0; pkt[1]=0xa2; pkt[2]=0x0a; pkt[3]=0x00
    struct.pack_into('<H', pkt, 4, addr)
    pkt[6] = 0x26   # sub
    struct.pack_into('<f', pkt, 7, 20000.0)   # fixed reference
    pkt[11] = gain_byte
    pkt[12] = 0x0a
    pkt[13] = checksum(pkt)
    return transact(dev, bytes(pkt))

def keepalive(dev):
    transact(dev, make_cmd(0x04, 0x00b0, 0xa515, csum=0x94))

if __name__ == '__main__':
    dev = open_device()
    print(get_firmware(dev))
    for ch in range(11):
        d = read_channel(dev, ch)
        print(f'CH{ch}: {d[:16].hex()}')
    usb.util.release_interface(dev, INTERFACE)
    usb.util.dispose_resources(dev)
```

---

## CMD 0x05 — DSP Channel Trigger (addr=0xNNb7, sub=0x01)

Distinct from the channel readback command. Sends to per-channel DSP base addresses:

```
OUT: e0 a2 05 00  NNb7  01 00  CS  data...
```

Returns `02 00 ee bb 00...` (status=0x0002, magic=eebb, no payload).

**RETRACTED — there is no DSP commit.** This is the per-channel **mute**
selector (`0x01`, byte[7]=state); see "Mute write". The old
`build_dsp_commit` builder has been removed (2026-12-09): none of the app's
writes is followed by a commit, and at the master address (`0x00b7`) selector
`0x01` with byte[7]=`0xcc` is **factory reset**.

---

## IN Response Status Codes

| STATUS (LE) | magic  | Meaning / trigger command |
|-------------|--------|---------------------------|
| 0x0002      | `eebb` | Acknowledged, no data (CMD 0x08, 0x1c, CMD 0x05 DSP trigger) |
| 0x0002      | `ee55` | Refused — READ_BLOCK before session open, or malformed SUB bytes (live-verified) |
| 0x000f      | `e0a2` | Keepalive ack (CMD 0x04 reg=0xa515) |
| 0x002f      | `e0a2` | Short info response (CMD 0x04 reg=0x9909, dlen=43) |
| 0x006a      | `e0a2` | Firmware string response (CMD 0x04 reg=0x80f0, dlen=102) |
| 0x008d      | `e0a2` | Master channel (CH0) read (dlen=137) |
| 0x00f6      | `e0a2` | Full channel read (CMD 0x05 reg=0x04/CHn, dlen=242) |

Magic `eebb` (= 0xbbee LE) is returned for any command the device acknowledges
without returning a data payload. It does **not** mean "not connected" in all cases —
only the initial status check (`CMD 0x05 addr=0x00b7 sub=0x03`) uses it as a
disconnected-device indicator.

---

## Keepalive Echo Behaviour

After the first WRITE_DSP (0x0a) write, the keepalive payload `d[9:16]` echoes
the last written parameter's data bytes (same bytes as 0x0a `d[9:16]`). The echo
persists in every subsequent keepalive until the next write.

### Volume terminology

The device has **one master volume value (per input source)** with **two
controls** (RESOLVED 2026-07-05):
- **knob-vol** — the remote panel knob (0–35 steps), echoed in the keepalive.
  CLI: `read knob-vol`.
- **master** — the software "Main" fader (area C of the PC app) = **CH0**
  (addr `0x00b7`). CLI: `read master`.

Evidence that they are the same value:
1. Manual p.14 (Wire Controller): "the rotate button adjusts the **main
   volume (main volume 0-35)**" — the knob is explicitly the main volume.
2. Manual p.10 (Main volume adjustment): Main fader range **+6 ~ −60 dB** —
   exactly the live-calibrated knob endpoints.
3. Live: turning the knob moves the CH0 block float [9:13] byte-for-byte in
   step with the keepalive float.
4. The full 137-byte CH0 block from usb1.pcapng (vendor app running) differs
   from a live read only in the volume float and the [134] trailer byte —
   there is no second volume-like field anywhere in the readback.
5. Re-verified independently over **BLE** (2026-07-12, one-off BLE polling script, not kept in the repo — `octaproctl --transport ble read master` repeats it):
   polling CH0 [9:13] every 1.5s while turning the physical RC knob showed the
   decoded value step in real time (6.00 → 1.12 → −3.33 → −4.23 → −8.20 dB) —
   not just a static cross-check, but the register visibly tracking the knob
   live. And the reverse also holds: **writing** CH0 [9:13] via BLE
   (`build_write_master_volume`, CMD `0x08`) updates the **RC panel's displayed
   step**, not just the internal register — confirmed by the user reading the
   panel after a write to knob step 25 (target −3.33 dB, an exact
   `knob_vol.KNOB_CALIBRATION` anchor). This is new evidence beyond point 3:
   the link is bidirectional (knob→register *and* register→panel display),
   not just knob→register. See `docs/findings/BLE.md` "Master volume
   verification".

Nuance: the register holds the *current source's* level — each input source
remembers its own knob-vol (see *Input source readback* below).

The installer-style "set once" output limits are the **per-channel** gain
faders (0…−40/OFF, stored in each channel block), not the Main fader.

### knob-vol readback (LIVE-CONFIRMED 2026-07-04)

The keepalive response (status `0x000f`, dlen 11) carries **knob-vol**
as float32 LE dB at bytes **[12:16]** of the raw IN packet:

```
0f 00 e0 a2 0b 00 b0 00 | 15 00 01 02 | VV VV VV VV | CK | 00...
  status    dlen  addr    reg echo      float32 dB    trailer csum
```

Verified by stepping the physical remote knob across its range:

| Knob | dB | raw |
|------|--------|-------------|
| 0 | −60.00 | `00 00 70 c2` |
| 5 | −33.17 | `14 ae 04 c2` |
| 15 | −14.19 | `3d 0a 63 c1` |
| 25 | −3.33 | `b8 1e 55 c0` |
| 30 | +1.12 | `29 5c 8f 3f` |
| 34 | +5.11 | `1f 85 a3 40` |
| 35 | +6.00 | `00 00 c0 40` |

Endpoints are exactly the manual's −60/+6 dB; the interior is an audio-taper
lookup curve (≈1 dB/step near max, ≈1.9 dB/step near min), not a formula.
The **same float** appears in the master block (CH0 read) at data bytes [9:13] —
knob and Main fader are two controls for this one register (see *Volume
terminology* above).

**Trailer checksum** at [16]: `(sum(resp[8:16]) − 0x70) & 0xFF` — fits all
live samples (n=4: `0xa8`, `0xda`, `0x2f`, `0x72`); treat as hypothesis.
Different constant from the OUT checksum's `− 0x20`.

CLI: `octaproctl read knob-vol`.

### Master (CH0) block layout — status 0x008d, dlen 137

| Offset | Type | Field |
|---|---|---|
| `[0:7]` | bytes | prefix `00 55 55 55 55 55 00` |
| `[7]` | u8 | **active preset slot (1..6 = M1..M6)** — see below |
| `[8]` | u8 | `0x01` in every sample so far — unconfirmed constant |
| `[9:13]` | float32 LE | **main volume dB** — the shared master register |
| `[13:27]` | — | unknown (zeros in both dumps) |
| `[27:31]` | float32 LE | **noise gate threshold dB** — `−88.0`; matches the factory "Noise gate threshold" dialog (manual p.9, "factory set, do not operate by yourself") |
| `[31:94]` | — | unknown — two `01 00 02 00 04 00 … 80 00` bit patterns |
| `[94]` | u8 | firmware string length (`0x27` = 39) |
| `[95:134]` | ASCII | firmware banner |
| `[134]` | u8 | varies between reads — checksum-like, tracks `[7]` (see below) |
| `[135:137]` | — | zeros |

Cross-checked: live read 2026-07-05 vs usb1.pcapng frame 162 (vendor app on
Windows) — identical except the volume float and `[134]`.

**Active preset slot (LIVE-CONFIRMED 2026-08-24)**: byte `[7]` was previously
catalogued as part of a static 9-byte prefix, on the strength of a single
2026-07-04 dump that happened to be `0x02`. Re-tested live: captured a full
`read master` (raw, not just the decoded fields), asked the user to switch
the physical RC from M2 to M1 with **no other device command sent** in
between, then captured `read master` again and byte-diffed the two 137-byte
payloads. Only two bytes changed:

```
offset [7]:   0x02 -> 0x01   (M2 -> M1)
offset [134]: 0xe6 -> 0xe5   (trailer tracks it, consistent with a simple
                               additive checksum that includes [7])
```

The keepalive packet (separately captured in the same before/after pair) was
byte-identical both times — the slot number is **not** echoed there, only in
the CH0/master block. This resolves the original mystery of how the RC
displays "current preset" with no documented read-back command: it's reading
this same master block, at an offset nobody had previously varied while
sampling.

Caveats: this is a *live snapshot* of whichever slot was last **recalled**
(by the RC or `preset recall`) — it says nothing about slots recalled before
the device was last power-cycled if the register doesn't persist across
power loss (untested), and it does **not** confirm live state still matches
that slot's saved content if anything has been hand-edited since the recall
(recall pins state once, at the moment it fires; this byte doesn't track
drift afterward). `octaproctl read master` now decodes and displays it as
"Active preset slot". See `protocol/channel.py::MASTER_PRESET_SLOT_OFFSET`
and `tests/test_channel.py::TestMasterBlockPresetSlotLive` (real before/after
fixtures from this test).

CLI: `octaproctl read master`.

### Input source readback & per-source volume (LIVE-MAPPED 2026-07-05)

Keepalive response byte **[11]** is the current input source ID. Mapped by
cycling the remote panel's source menu (IDs follow the menu order):

| ID | Source | Stored knob-vol observed |
|----|--------|--------------------------|
| `0x00` | high level | 35 (+6.00 dB, max — likely pass-through default for head units) |
| `0x01` | low level | 29 (0.00 dB) |
| `0x02` | opt | 30 (+1.12 dB) |
| `0x03` | USB AUDIO | 18 (−10.00 dB) |

**Each source stores its own knob-vol level** — the keepalive float [12:16]
is the *current source's* volume and changes when the source switches.
(The panel's displayed knob step confirmed the taper table at two new
anchors: step 29 = 0.00 dB, step 18 = −10.00 dB.)

The PC-app source list also includes Bluetooth and U-disk (manual p.9); their
IDs are unmapped (not in this unit's panel menu; presumably `0x04`/`0x05`).

CLI: `octaproctl read knob-vol` shows the source name + ID.

### CMD 0x05 channel-flag family (mute, phase, …)

Live capture 2026-07-06 (uhid shim) revealed that several per-channel
boolean controls share one command shape:

```
e0 a2 05 00 b7 NN <selector> <state> <csum>
               (addr 0xNNb7 = channel_addr(ch); NN = channel number)
```

- **byte[6] = selector** picks the parameter
- **byte[7] = state** (1 = on, 0 = off)
- **byte[8] = checksum** — universal `(sum(pkt[4:13]) - 0x20) & 0xFF`

| selector (byte[6]) | control | verified |
|--------------------|---------|----------|
| `0x01` | per-channel mute | CH2/6/10 on, CH6 off |
| `0x02` | phase invert (1=180°, 0=0°) | CH6 on/off |
| `0x07` | EQ pass/bypass (1=bypass) | CH7 on/off |
| `0x0d` | **master** mute (ch0 only) | on/off |

Builders: `packet.build_channel_flag(ch, selector, on)`, with `build_mute`,
`build_phase`, `build_eq_pass` as named wrappers. More selectors likely
exist — capture them the same way. No commit packet follows any of these;
they apply immediately.

**EQ RST (reset) — SOLVED 2026-07-06.** The EQ "RST" button flattens a
channel's EQ. It shares selector `0x07` with EQ pass but is distinguished by
the address: RST uses the **fixed master address `0x00b7`** and puts the
**target channel in byte[7]**:

```
reset ch7: e0 a2 05 00 b7 00 07 07 a5
reset ch3: e0 a2 05 00 b7 00 07 03 a1
reset ALL: e0 a2 05 00 b7 00 07 ff 9d   (byte[7] = 0xff)
```

The device flattens the band gains itself (no 31-band write burst). Confirmed
on two channels (byte[7] = 0x07, 0x03) plus the **"reset all"** dialog option,
which is the same packet with **byte[7] = `0xff`** (all-channels sentinel;
`constants.EQ_RESET_ALL`) — live-captured 2026-07-06. Builder
`packet.build_eq_reset(ch)` (ch = 1..10 or `EQ_RESET_ALL`); CLI `write eq-reset
--channel N` or `write eq-reset --all`.

So selector `0x07` means two things by address: at `0xNNb7` → EQ pass toggle
(byte[7]=bool); at `0x00b7` → reset channel byte[7]'s EQ.

### Speaker type — SOLVED 2026-07-06 (CMD 0x05 selector 0x30, 1..6 enum)

Per-channel speaker type (HF/MF/LF/MHF/MLF/FF). Same opcode and addressing as
the channel-flag family, but with its **own selector byte[6]=`0x30`** and a
**1..6 enum in byte[7]** instead of a 0/1 bool:

```
e0 a2 05 00 b7 NN 30 <code> <csum>
```

| code (byte[7]) | type | verified |
|----------------|------|----------|
| `0x01` | HF (high freq)      | ✓ CH3 |
| `0x02` | MF (mid freq)       | interpolated |
| `0x03` | LF (low freq)       | ✓ CH3 |
| `0x04` | MHF (mid-high freq) | interpolated |
| `0x05` | MLF (mid-low freq)  | interpolated |
| `0x06` | FF (full freq)      | ✓ CH3 |

Codes follow the app's menu order; HF(1)/LF(3)/FF(6) captured byte-perfect on
CH3, the rest interpolated on that linear sequence. The app appends a fixed
5-byte trailer `a0 41 78 26 1f` at `[9:14]` that the checksum does **not**
cover (byte[8] = `(sum(pkt[4:8]) − 0x20)` — equivalently the universal checksum
with a zero trailer); it is stale app-buffer data the firmware ignores, so the
builder sends a clean zero trailer. Builder `packet.build_speaker_type(ch,
code)`; CLI `write speaker-type --channel N --type hf|mf|lf|mhf|mlf|ff`.

**What the original app shows (2026-12-14, behaviour report 2).** After this packet (the only one it
sends) the original's UI replaces the channel's HPF/LPF frequencies with a table, keeping each filter's
own slope and type, and its next filter edit sends the table value: HF 2200/OFF(20600), MF 300/2200,
LF OFF(19.6)/300, MHF 600/OFF, MLF OFF/1600, FF OFF/OFF. **Whether the amp itself applies the table
is unverified without hardware** (the original does not re-read the block): the emulator keeps only the
speaker byte, and the desktop app mirrors the original's display. Hardware check: `write speaker-type
-t hf`, then `read` the channel and look at the HPF frequency.

### Noise gate — SOLVED 2026-07-06 (get / set / on-off — FACTORY-LOCKED)

The noise-gate threshold lives in the app's Setting/Option dropdown, not the
main UI. The manual says **"do not operate by yourself (factory set)"**. Three
operations, all live-captured:

| op | packet | notes |
|----|--------|-------|
| **get** | `e0 a2 04 00 b0 00 12 a2 94` | CMD 0x04 WRITE_PARAM reg `0xa212` @ `0x00b0` (magic csum `0x94`). Triggers a floor re-measurement; the value returns on the read side (also CH0 block `[27:31]`, factory −88.0). |
| **set** | `e0 a2 08 00 b7 00 12 <f32 dB> <csum>` | CMD 0x08 **sub `0x12`** — the master-volume float-write family with a different sub-byte. Captured `-88.0` → `00 00 b0 c2`, csum `1b`. |
| **on/off** | `e0 a2 05 00 b7 00 29 <1|0> <csum>` | CMD 0x05 selector `0x29` @ `0x00b7`; byte[7]=1 on / 0 off. Captured off → `…29 00 c0`. |

Note: with the uhid shim (canned replies), "get" reads back the shim's canned
CH0 floor (−88.0), so "set" re-sends −88.0 regardless of the typed value — on
real hardware "get" measures the live floor. Builders `packet.
build_noise_gate_get()` / `build_noise_gate_set(db)` / `build_noise_gate_onoff
(on)`; CLI `write noise-gate get|set --db X|on|off` (warns it's factory-locked).

### Preset save / recall — SOLVED 2026-07-06 (CMD 0x08 sub 0x06, M1–M6)

The 6 preset slots (M1–M6) save/recall via **CMD 0x08, sub-byte `0x06`**, addr
`0x00b7` — the "0x06 sub-family" earlier notes left unidentified. **byte[7]
encodes both the operation and the slot:**

```
save   Ms:  e0 a2 08 00 b7 00 06 <0x80|s> 00 00 00 <csum>
recall Ms:  e0 a2 08 00 b7 00 06 <s>      00 00 00 <csum>
```

- **byte[7]** = `0x80 | slot` (save) or `slot` (recall) — the high bit is the
  save/recall discriminator. Verified saves M1/M2/M5/M6, recalls M3/M5.
- **byte[8:11]** are stale buffer bytes the device ignores (the app sends
  leftovers; the builder zeros them).
- **checksum** at byte[11] = `(sum(pkt[4:11]) − 0x20) & 0xFF`.
- ~~byte[12] trailer = `0x80` (save)~~ — corrected 2026-12-09: byte[12] is a
  stale buffer byte (the real device accepted a save with byte[12]=`0x00` in
  usb2.pcapng; the app sent `0x00` for a save under the shim). The builder now
  leaves it zero. byte[8:11] are stale too *but are inside the checksum*.

On recall the app additionally emits a `0x1c` walking-bit refresh packet (the
same companion seen with bridge) and then re-reads every channel to repaint its
UI — but the **device applies the preset on this single 0x08 packet**. Builders
`packet.build_preset_save(slot)` / `build_preset_recall(slot)`; CLI `preset
save --slot N` / `preset recall --slot N`.

**Scope of what recall restores (LIVE-CONFIRMED 2026-08-24): mute and EQ-pass
are NOT part of the preset — they're independent runtime toggles.** Test: with
CH1-4 muted and CH5-8 unmuted live (unrelated to either slot's saved content),
recalled M2 then M3 in sequence — gain, delay, HPF/LPF, speaker type, and EQ
band content all correctly switched to match each slot on every recall
(confirmed via full channel readback), but the **mute pattern from before the
first recall persisted unchanged through both recalls**. Same story for
EQ-pass: nothing in either recall re-engaged a channel that had been left
EQ-bypassed live. This matches `preset_io.py`'s existing note that `.dat`
import/export also excludes routing — the pattern holds more broadly: **only
per-channel gain/delay/HPF/LPF/speaker-type/EQ/phase round-trip through a
preset (file or M-slot); mute, EQ-pass, and routing are all live-only state
a recall does not touch.** Practical implication: after any `preset recall`,
explicitly re-set mute/EQ-pass to the desired state — don't assume the recalled
slot's channels come back unmuted/EQ-engaged just because that's how they were
when the slot was saved.

**Phase invert IS part of the preset (LIVE-CONFIRMED 2026-08-24).** This was
untestable until byte `[30]` was decoded (see "Phase readback" above) — with no
way to observe the flag after a recall, phase could only be assumed. It is
*not* live-only despite sharing a byte range with mute, so do not generalise
from the mute finding to phase. Confirmed twice, independently:

1. *Recall test.* CH3 was saved into M3 as normal; flipped it live to inverted,
   recalled M3, read back → **normal**. A genuine restore, not a no-op — the
   flag had actually been changed before the recall.
2. *Power-cycle test.* With CH3/CH4 saved as normal, the user power-cycled the
   DSP. On reconnect the device came up on M3 with **both rear channels still
   normal**, confirming the flag lives in non-volatile preset storage rather
   than merely being mirrored in RAM.

Note the power-cycle test also shows mute's *boot* default is independent of
the preset: CH1-8/CH10 came up unmuted and CH9 muted regardless of what M3
held. That is power-on behaviour, not preset restoration — do not rely on it.

### Routing matrix write — RE-DECODED 2026-12-09 (CMD 0x20, per output row)

> **The 2026-07-06 decode below this line in git history was wrong.** Diffing
> the vendor app (under wine, against the uhid shim) with our builder showed
> that the bytes it called "structural" are real crosspoints. See
> "Differential check against the vendor app" below.

The crosspoint mixer is opcode **`0x20`**, **one packet per output channel**
(addr `0x0Nb7`), carrying that output's whole routing row. **Crosspoint value**
= `0x80 + percent` (0..100): `0x80` = 0%, `0xe4` = 100%. **Checksum** at
byte[35] = `(sum(pkt[4:35]) − 0x20) & 0xFF`.

| bytes | crosspoints |
|-------|-------------|
| `[7:13]`  | IN-1 … IN-6 — **high-level** (speaker-level) input bank (`HL-1..6`) |
| `[15:21]` | IN-1 … IN-6 — **low-level** (RCA) input bank (`LL-1..6`) |
| `[23:29]` | BT-L, BT-R, UDISK-L, UDISK-R, OPT-L, OPT-R |
| `[31:33]` | USB-L, USB-R |
| `[29:31]`, `[33:35]` | not understood — values *without* the 0x80 bit (`64 00`, `32 32`); never changed by any UI edit |
| `[6]`, `[13:15]`, `[21:23]` | `0x00` |

The app's route grid shows one set of `IN-1..IN-6` columns; **which bank they
edit depends on the selected low source** — with *High Level* selected an
`IN-1` edit lands at byte[7], with *Low Level* at byte[15] (captured
2026-12-09). The old "one-hot `0xe4` self-marker" in `[15:21]` is simply the
factory-default low-level routing (`LL-n → CHn` at 100%; the CH7/CH8 "sub
template" `b2 b2 …` is `LL-1`/`LL-2` at 50%).

**The row is the channel READ_BLOCK's bytes `[0:29]`** (`pkt[k] = block[k−6]`),
so routing *can* be read back. The app writes back exactly the row it read with
only the edited crosspoint changed (verified CH3/CH7/CH9/CH10). Writes are
therefore **read-modify-write**; writing a template clobbers the other bank and
the unknown bytes (what the old builder did). Example, CH9 in Low-Level mode
with every column set to 11..24 in UI order:
```
e0 a2 20 00 b7 09 00 e4 80 80 80 80 80 00 00 8b 8c 8d 8e 8f 90 00 00 91 92 93 94 95 96 64 00 97 98 64 00 c1
                     HL-1..HL-6 (untouched)      LL-1..LL-6        BT/UDISK/OPT L,R   ??    USB L,R  ??
```
Builders `packet.routing_row_from_block(block)`, `routing_levels(row)`,
`build_routing_row(output_ch, current_row, {"LL-3": 40, ...})`; CLI
`write routing --output N --set LL-3=40 [--set BT-L=0 ...]` (or `--set IN-3=40
--bank low|high`) reads the current row first, also in dry-run.

### Channel link — NEW 2026-12-09 (CMD 0x1c sub 0x21)

The app's **Link>>** checkboxes (under each channel strip) send a
**channel-group table**: CMD `0x1c` @ `0x00b7`, byte[6]=`0x21`, then 12 u16 LE
entries at `[7:31]` (entry *n* at `7+2(n−1)`), each a bitmask of the channels
grouped with channel *n*; checksum at byte[31] = `(sum(pkt[4:31]) − 0x20)`.
Ungrouped entries hold their own bit (`0x0001, 0x0002, … 0x0800`). With CH1
selected, ticking CH2 then CH3 sent entry1 = `0x0003` then `0x0007`:
```
reset (identity): e0 a2 1c 00 b7 00 21 01 00 02 00 04 00 08 00 10 00 20 00 40 00 80 00 00 01 00 02 00 04 00 08 c6
CH1+CH2:          e0 a2 1c 00 b7 00 21 03 00 02 00 ...                                                         c8
```
This is the "companion sub-0x21 packet" earlier notes dismissed as a refresh.
The app sends the **identity table (link reset) before every bridge change**
(its Bridge dialog warns "Bridge will clear the existing Link"), after a
preset recall and after factory reset. When linking, it also copies the
selected channel's EQ-pass state to the newly linked channel (only when it
differs). A phase toggle on linked CH1 sent only CH1's packet, so propagation
looks device-side — **not yet verified on hardware.** Builders
`build_link(groups, leaders=None)`, `build_link_reset()`; CLI `write link --group 1,2
[--group 7,8]` / `--reset`.

**Leader entry (2026-12-14).** The mask of a group is stored in the entry of the
channel that was **selected when the group was last edited** (the "leader"), not
in the lowest channel's entry; all other entries keep only their own bit.
Examples (vendor app under emulation): CH1 selected, tick CH2 -> entry1 = `0x0003`;
group {1,2}, select CH4, tick CH5 -> entry1 = `0x0003`, entry4 = `0x0018`; then
tick CH1 -> entry1 = `0x0001`, entry4 = `0x0019` (the old group {1,2} is dissolved,
CH2 is free); group {1,2} led by CH1, select CH2, tick CH3 -> entry1 = `0x0001`,
entry2 = `0x0007`; untick CH1 (CH2 selected) -> entry2 = `0x0006`. Unticking the
selected channel's own box dissolves the whole group (identity table). Whether the
device cares which entry holds the mask is unverified.

### All-channel gain vector — NEW 2026-12-14 (CMD 0x2c)

While channel links exist, the app sends this after a gain change (also while a
fader is dragged, about 1.4-3 s late) in addition to the CMD 0x08 write of the edited
channel: CMD `0x2c` @ `0x00b7`, byte[6]=`0xc0`, then ten float32 LE dB values
CH1..CH10 at `[7:47]` (the mirrored gains of the linked channels, the other
channels' current values), checksum at byte[47] = `(sum(pkt[4:47]) − 0x20) & 0xff`:
```
e0 a2 2c 00 b7 00 c0 00 00 20 c1 cc cc cc c0 fa ff 9f c0 00 00 a0 c0 04 00 80 c0 04 00 80 c0 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 9c
= [-10.0, -6.4, -5.0, -5.0, -4.0, -4.0, 0, 0, 0, 0]
```
Unlinked gain edits never sent it. Reproduce: run the vendor app against the emulator
(see "Differential check"), link CH1+CH2, drag CH1's fader, find the `0x2c` packet in the
shim log (it shows as `ALL GAINS (CMD 0x2c)`). Builder `build_gain_vector(gains_db)`; the engine
method `channel.set_gains` (additive, api_version stays 1); the emulator's `AmpState` stores the
ten values. Device-side effect **not verified on hardware**.

Observed in the same session (UI behaviour, `specs/004-ui-behaviour-fixes/research.md`): the app
mirrors gain edits to the other members as a relative change, mirrors EQ band and HPF/LPF edits
in its UI only (one `0x0a` packet for the edited channel), and does not mirror mute, phase or
delay.

### Input sensitivity — NEW 2026-12-09 (CMD 0x05 selector 0x70)

Option > Sensitivity: CMD `0x05` @ `0x00b7`, byte[6]=`0x70`, byte[7] = `0` 6 V /
`1` 20 V / `2` 36 V, universal checksum at [8]:
`e0 a2 05 00 b7 00 70 00 07` / `…70 01 08` / `…70 02 09`.
Builder `build_sensitivity(code)`; CLI `write sensitivity 6v|20v|36v`.

### Delay unit — NEW 2026-12-09 (CMD 0x05 selector 0x0b)

The MS / CM / IN tick boxes store the delay *display* unit on the device:
`…b7 00 0b 00 a2` (ms) / `0b 01 a3` (cm) / `0b 02 a4` (inch). Delay writes
themselves stay float **milliseconds** (in CM mode the app converts at
34.0 cm/ms: typing 1.5 cm sent 0.0441 ms). Builder `build_delay_unit(code)`.
Observed in the original app under emulation (2026-12-11, feature 002): the ten value fields
beside the car outline write the delay of channels 1..10 in marker order (left column CH1, 3, 5,
7, 9, right column CH2, 4, 6, 8, 10), and typing 1 in IN mode sent 0.0747 ms, i.e. 13.386
inch/ms (34.0 cm/ms ÷ 2.54).

### Desktop app (feature 002) — engine method per command

The desktop app (`app/`) drives every command above through the engine sidecar (JSON-RPC, see
`specs/002-main-mixer-screen/contracts/engine-api.md`): `channel.set_gain/set_delay/set_mute/
set_phase/set_speaker_type/solo`, `master.set_volume/set_mute`, `eq.set_band/set_bypass/reset`,
`xover.set_hpf`/`xover.set_lpf`, `source.set_low/set_high`, `link.set`, `delay.set_unit`. Each uses the
builder named in this document; nothing in the app sends a packet the CLI cannot.

### Desktop app (feature 003) — engine method per command

The dialogs of the desktop app use only the packets documented above, through these engine methods
(`specs/003-app-dialogs/contracts/engine-api.md`): `routing.set` (CMD 0x20 read-modify-write row),
`bridge.set` (link reset + CMD 0x1c sub 0x28), `preset.save` / `preset.recall` (CMD 0x08 sub 0x06),
`preset.export` / `preset.import` (the `.dat` round trip of `preset export` / `preset import`),
`sensitivity.set` (selector 0x70), `noise_gate.measure` / `set_threshold` / `set_enabled` (the noise
gate get / set / on-off packets), and `eq.reset` with `{ch}` or `{all: true}`. Factory reset stays
shown but disabled; the app has no path to it. No new protocol claims.

### Factory reset — CAPTURED 2026-12-09 (DANGER: selector 0x01 at the master address)

Option > Factory Reset sends `e0 a2 05 00 b7 00 01 cc 64` (then re-reads every
block and sends a link reset). That is the per-channel **mute selector 0x01
sent to the master address `0x00b7`** with byte[7]=`0xcc`. Consequence for
clients: a channel flag (mute/phase/EQ-pass) must never be built for ch 0 —
`build_channel_flag` now refuses it (master mute uses its own selector 0x0d).
There is deliberately no builder or CLI command for factory reset. The old
`build_dsp_commit(0)` (`…b7 00 01 00`) was one byte away from this and has
been removed.

### Value ranges the app enforces (captured 2026-12-09)

Driving each control to both ends: channel fader `OFF` = **−60.0 dB** … top =
**0.0 dB** (no positive channel gain); Main **−60 … +6 dB**; EQ band gain
**±12 dB**; delay **0 … 20.01 ms** (typing 999 or −5 is clamped/ignored);
crossover **19.6 … 20600 Hz** (HPF "OFF" = 19.6, LPF "OFF" = 20600). The builders now raise
`ValueError` outside these (`constants.*_RANGE_*`) instead of letting the byte
encoders clamp or wrap silently.

**Corrected 2026-12-14 (feature 004, vendor app under emulation).** The first capture set the
crossover minimum to 20 Hz; the app's real end stop is **19.6 Hz** (`e0 a2 0a 00 b7 01 05 cd cc
9c 41 ..`; the HPF box shows "OFF" only at exactly 19.6, 20.0 is a normal value). The EQ band
frequency minimum is **19.7 Hz** (typing 10 sent `9a 99 9d 41`) and the EQ Q maximum is **15.0**
(typing 30 sent byte `0x96` = 150; the manual says 20). The HPF and LPF clamp against each other:
the app never sends an HPF above the LPF or an LPF below the HPF, and when an HPF edit pushes
into the LPF it sends the LPF packet again right after (HPF 12345.7 `.. 01 05 cd e6 40 46 07 00 dd`,
then LPF `.. 01 06 cd e6 40 46 03 01 db`). Constants `FREQ_RANGE_HZ` (crossover),
`EQ_FREQ_RANGE_HZ`, `Q_RANGE`.

### Input source select — SOLVED 2026-07-06 (CMD 0x05, TWO registers)

The app exposes **two independent source dropdowns**, matching the device's two
priority tiers — not one "source" enum. Both are CMD 0x05 at the **global addr
`0x00b7`**, channel-flag shape (byte[6]=selector, byte[7]=code, byte[8]=checksum,
plus the same fixed `a0 41 78 26 1f` stale trailer the checksum ignores):

```
e0 a2 05 00 b7 00 <selector> <code> <csum>
```

**LOW source** (normal priority) — selector `0x26`. byte[7] is the same enum as
the keepalive-read source ID (`SOURCE_NAMES`):

| code | source | verified |
|------|--------|----------|
| `0x00` | high level | ✓ |
| `0x01` | low level  | ✓ |
| `0x02` | opt        | (read ID) |
| `0x03` | USB audio  | (read ID) |

**HIGH source** (high-priority auto-switch: BT / U-disk) — selector `0x0e`:

| code | source | verified |
|------|--------|----------|
| `0x00` | BT       | ✓ |
| `0x01` | USB disk | ✓ |

Live captures (byte-perfect): low `…26 00 bd` / `…26 01 be`, high `…0e 00 a5`
/ `…0e 01 a6`. Builders `packet.build_source_low(code)` /
`build_source_high(code)`; CLI `write source --tier low --to high-level|low-level|opt|
usb-audio` and `write source --tier high --to bt|usb-disk`. Note: when the shim (or a
real device that rejects the change) keeps echoing the old source in its
keepalive reply, the app's dropdown snaps back — the write packet is still sent.

### Solo — SOLVED 2026-07-06 (client-side macro, NOT a device command)

Solo has **no wire command of its own**. Live capture 2026-07-06 (uhid shim)
proved the vendor app implements it entirely on the host as *"mute every other
channel"*, reusing the per-channel mute above:

```
solo CH3 ON  → build_mute(ch, on)  for ch in 1..10, ch ≠ 3
solo CH3 OFF → build_mute(ch, off) for ch in 1..10, ch ≠ 3
```

Captured: pressing solo on CH3 sent nine `sub 0x0101` mutes (CH1,2,4,5,6,7,8,
9,10); releasing it sent nine `sub 0x0001` unmutes to the same set. The soloed
channel receives nothing. The app does **not** remember which channels were
already muted — solo-off blindly unmutes all others. CLI `write solo
--channel N --on/--off` reproduces the macro; helper `commands.write.
solo_packets(ch, on)` returns the `[(ch, packet), …]` list.

### Mute write — SOLVED 2026-07-06 (CMD 0x05; master and channel differ)

Mute toggle, live-captured 2026-07-06 via the uhid shim
(docs/LINUX_UHID_SHIM_PLAN.md) by toggling the app's mute buttons. Reuses
opcode `0x05`. **The master and per-channel forms use different sub-bytes**
— an asymmetry in the firmware, but both directly verified:

```
master  MUTE ON:   e0 a2 05 00 b7 00 0d 01 a5     byte[6]=0x0d
master  MUTE OFF:  e0 a2 05 00 b7 00 0d 00 a4
CH2     MUTE ON:   e0 a2 05 00 b7 02 01 01 9b     byte[6]=0x01
CH6     MUTE ON:   e0 a2 05 00 b7 06 01 01 9f
CH10    MUTE ON:   e0 a2 05 00 b7 0a 01 01 a3
CH6     MUTE OFF:  e0 a2 05 00 b7 06 01 00 9e
```

| Field | Bytes | Meaning |
|-------|-------|---------|
| magic | `e0 a2` | |
| CMD | `05` | same opcode as read/commit |
| — | `00` | |
| ADDR | `b7 NN` | LE `0xNNb7` = `channel_addr(ch)` (`00b7`=master, `0Nb7`=CH N) |
| sub-byte | `0d` / `01` | byte [6]: **0x0d for master, 0x01 for CH1–10** |
| state | `01`/`00` | byte [7]: 1 = mute, 0 = unmute |
| checksum | | byte [8]: `(sum(pkt[4:13]) - 0x20) & 0xFF` (universal formula) |

All samples byte-perfect including checksum (verified: master on/off,
CH2/6/10 mute, CH6 unmute). No commit packet follows; applies immediately.

**Note on the per-channel form:** byte[6]=0x01 makes the LE u16 sub read
`0x0101` (mute) / `0x0001` (unmute) — the exact signature earlier notes
guessed was a "DSP commit trigger" (see below). That guess was wrong; those
captures were mute toggles.

**Caveat:** the master captures had `5e c2 8f` trailing at bytes [9:12] —
stale buffer bleed (the vendor app reuses one HID buffer that still held the
last keepalive volume float), **not** part of the command. A clean packet
zero-fills the tail; the device ignores it.

CLI: `write mute --channel <n> --on|--off --commit` (master by default).
Builder: `packet.build_mute(ch, mute)`.

**Solo is not a distinct command.** Toggling a channel's Solo in the app
(tested on CH4, 2026-07-06) emits bytes **byte-identical to a per-channel
mute** of that channel (selector `0x01`) — and nothing on the other
channels. Solo is handled app-side; there is no separate protocol command to
add, and `write mute` already covers the wire traffic.

### Phase invert — SOLVED 2026-07-06 (CMD 0x05 selector 0x02)

A member of the channel-flag family above. Live-captured by toggling
channel 6's phase invert in the app:

```
180° (invert): e0 a2 05 00 b7 06 02 01 a0
  0° (normal): e0 a2 05 00 b7 06 02 00 9f
```

byte[6]=`0x02`, byte[7]=`01` (180°) / `00` (0°). Both byte-perfect incl.
checksum. Only channel 6 live-verified; other channels follow from the
shared `channel_addr` addressing.

CLI: `write phase --channel <n> --invert|--normal --commit`. Builder:
`packet.build_phase(ch, invert)`.

#### Phase readback — SOLVED 2026-08-24 (channel block byte [30])

Until now phase was write-only from the CLI's point of view: you could set it
but not ask the device what it was. It is readable — the flag lives at **byte
[30] of the 242-byte channel block**, the last byte of the range previously
catalogued wholesale as "routing matrix", exactly mirroring the mute flag at
[29].

Method (same before/after byte-diff used for the master preset slot at [7]):
capture a raw READ_BLOCK payload, send *only* `write phase --invert`, capture
again, diff. Confirmed independently on CH7 and CH8:

```
CH7  --invert → --normal :  [30] 01 → 00 ,  [239] d2 → d1
CH8  --invert → --normal :  [30] 01 → 00 ,  [239] d3 → d2
```

Exactly two bytes move on each channel; everything else — routing, gain, delay,
HPF/LPF, speaker type, all 31 EQ bands — is byte-identical. `0x01` = 180°
(inverted), `0x00` = 0° (normal).

The [239] trailer tracks the flag additively (+1 when the flag sets), and is
*also* channel-dependent: CH7-normal and CH8-normal hold the same 242 bytes
apart from [239] (0xd1 vs 0xd2), so [239] is not a pure checksum over the block
contents — the channel index feeds into it. Still not decoded; not needed for
readback.

Decoder: `ChannelBlock.phase_inverted` (`PHASE_INVERT_OFFSET = 30` in
`protocol/channel.py`). Surfaced as the "Phase" row of `read channel <n>`.
Regression fixtures: `TestChannelPhaseInvertLive` in `tests/test_channel.py`
holds all four real captures.

### Bridge CH7+CH8 — SOLVED 2026-07-06 (CMD 0x1c, not a channel flag)

Bridging is only available for the CH7+CH8 pair on this hardware. Unlike
mute/phase, it is **not** a channel-flag; it's **CMD 0x1c** with a fixed
23-byte "walking-bit" payload, live-captured by toggling the bridge:

```
bridged:   e0 a2 1c 00 b7 00 28 01 00 02 00 04 00 08 00 10 00 20 00 c0 00 80 00 00 01 00 02 00 04 00 08 4d
unbridged: e0 a2 1c 00 b7 00 28 01 00 02 00 04 00 08 00 10 00 20 00 40 00 80 00 00 01 00 02 00 04 00 08 cd
                                                             ↑byte[19]                                  ↑csum[31]
```

- addr `0x00b7`, byte[6]=`0x28`, byte[7]=`0x01`
- **only byte[19] changes**: bit `0x80` set = bridged (`0x40`→`0xc0`)
- checksum at byte[31] = `(sum(pkt[4:31]) - 0x20) & 0xFF` — spans a wider
  range than the short commands' `[4:13]`
- the app first sends a **sub-`0x21`** CMD 0x1c packet — the **channel link
  table reset** (see "Channel link" above), because bridging clears links;
  `write bridge` now sends the same two-packet sequence

The "walking-bit" payload is the same 12-entry channel-group table as the link
packet (decoded 2026-12-09): u16 LE per channel at `[7:31]`, bridged = group
{7, 8}, so entry 7 (byte[19]) = `0x00c0`. CLI: `write bridge --on|--off
--commit`. Builder: `packet.build_bridge(on)`.

### CMD 0x08 float-write family (volume, faders, delay) — SOLVED (not WRITE_DSP)

**CMD `0x08` is a general float32-parameter write** — a float at [7:11] with
the checksum at [11], no commit. The sub-byte at [6] + the address select
which parameter:

| Control | addr | sub [6] | value | verified |
|---------|------|---------|-------|----------|
| Master (Main) volume | `0x00b7` | `0x0c` | dB | 17 samples + blind −20.0 dB check |
| Channel N fader/gain | `0xNNb7` | `0x03` | dB | CH3 → −6.00 dB (2026-07-06) |
| Channel N delay | `0xNNb7` | `0x04` | ms | CH2 → 1.512 ms (2026-07-06) |

All are float32 at [7:11], checksum `(sum(pkt[4:11]) - 0x20) & 0xFF` at [11],
applied immediately. Distinct DSP parameters likely occupy further sub-bytes
on this same command — a fast thing to sweep.

> ⚠️ Neither uses `WRITE_DSP` (CMD `0x0a`). The old `write gain` built a
> `0x0a` sub `0x26` packet (inferred from pcaps, byte-encoded gain) that
> **never matched app fader traffic** — `write gain` now emits CMD `0x08`
> sub `0x03`. And **CH0 `WRITE_DSP` is still DANGEROUS**: it force-switches
> the input source, it is not a volume write (see the retraction below).

**Channel fader** (live CH3 → −6.0 dB): `e0 a2 08 00 b7 03 03 00 00 c0 c0 1d`
— `0000c0c0` = −6.00 dB, checksum `1d` = `(sum(pkt[4:11]) - 0x20) & 0xFF`.
Builder `packet.build_channel_gain(ch, db)`; CLI `write gain --channel N --db F`.

**Channel delay** (live CH2 → 1.512 ms): `e0 a2 08 00 b7 02 04 37 89 c1 3f 5d`
— `3789c13f` = 1.512 ms (plain milliseconds; the app's cm/inch modes convert
to ms before sending). Builder `packet.build_channel_delay(ch, ms)`; CLI
`write delay --channel N --ms F`.

**Master volume** — the previously-uncataloged **CMD `0x08` sub `0x0c`**:

**How it was found.** Probing the live device to guess this write was ruled
out after the 2026-07-04 misattribution below — instead we built a Linux
`/dev/uhid` virtual-amplifier shim (`scripts/uhid_shim.py`,
docs/LINUX_UHID_SHIM_PLAN.md) that impersonates the real device (VID/PID +
interface-4 report descriptor) and replays known request/response pairs
built from `usb1.pcapng`/`usb2.pcapng` (`scripts/build_replay_table.py` →
`docs/replay_table.json`). Running the vendor Windows app under `wine` and
dragging the Main fader against this fake device surfaced its actual write
packet directly — no guessing, no live-device risk.

**Wire format** (256-byte OUT payload):

```
[0:2]  e0 a2       magic
[2]    08          CMD — new, distinct from WRITE_DSP (0x0a)
[3]    00
[4:6]  b7 00       ADDR LE = channel_addr(0) = 0x00b7 (CH0/master)
[6]    0c          sub-byte (constant)
[7:11] <float32 LE> target volume in dB
[11]   <checksum>  (sum(payload[4:11]) - 0x20) & 0xFF — universal formula,
                    just at a new offset (right after the float, not [8]/[13])
[12:]  00 ...       zero padding; no [14:16] trailer like WRITE_DSP has
```

Verified byte-perfect across 17 live samples spanning −35.9…−0.98 dB
(6 from an exploratory drag, 11 from a live sweep), each independently
checksum-matched. A final blind check — asked the user to drag the fader to
"−20.0 dB" on the app's own UI without telling them the decode formula —
landed on **−20.02 dB**, confirming the float offset and sign convention.

Unlike `WRITE_DSP` (which stages a value and needs a `CMD 0x05` commit
trigger), **no separate commit packet was observed** after any of the 17
master-volume writes — this command applies immediately.

CLI: `write master --db <value> --commit`. Builder:
`packet.build_write_master_volume(volume_db)`.

Positive dB values (0…+6, the top of the Main range) are untested live —
expected to work symmetrically given plain IEEE-754 float encoding, but
unconfirmed.

#### CH0 `WRITE_DSP` misattribution (retracted 2026-07-05, kept for history)

The 2026-07-04 claim that `WRITE_DSP sub 0x26` to CH0 writes the master
volume is **wrong**. Live re-testing 2026-07-05 showed:

```
OUT: e0 a2 0a 00 b7 00 26 00 40 9c 46 3c 0a 25 00 10   (WRITE_DSP CH0 "GAIN")
IN:  02 00 ee bb ...                                    (ack)
```

The write's actual effect: it **force-switches the input source to
high level** (keepalive [11]: `0x02` → `0x00`, confirmed on the panel),
which *looks* like a volume jump because high level's stored knob-vol is
max (see per-source volume above). The payload is ignored:

| Variant tested | Result |
|---|---|
| byte `0x3c`, `0x3f`, `0x19`, `0x01` (from opt) | source → high level, every time |
| byte `0x02` (= opt ID, from high level) | no effect |
| float `2.0` instead of `20000.0` | no effect |

The 2026-07-04 "byte 0x3c → −4.23 dB master write" was misattributed: the
write switched the source, and −4.23 dB was the user's rescue knob-turn.
The "staging semantics" and "byte→dB scale" conclusions from that run are
retracted with it.

**Do not send `CMD 0x0a` writes to `addr 0x00b7` (CH0)** — use `write
master` instead. `write gain --channel 0` still builds the packet for
research but must not be committed against a live device.

---

### HPF / LPF crossover — SOLVED 2026-07-06 (CMD 0x0a, sub 0x05 / 0x06)

High- and low-pass filters are written with `WRITE_DSP` (CMD `0x0a`), same
shape, distinguished by sub-byte: **HPF = `0x05`, LPF = `0x06`**. One packet
carries frequency + slope + filter type. Live-captured on ch8:

```
HPF 22 Hz, 30 dB/oct, Bessel: e0 a2 0a 00 b7 08 05 00 00 b0 41 04 01 9a
LPF 85 Hz, 48 dB/oct, Bessel: e0 a2 0a 00 b7 08 06 00 00 aa 42 07 01 99
```

| Field | Bytes | Meaning |
|-------|-------|---------|
| sub | [6] | `0x05` HPF / `0x06` LPF |
| freq | [7:11] | float32 cutoff Hz |
| slope | [11] | `dB/oct = (code+1)*6`; `0x00`=6 … `0x07`=48 (8-value sweep verified) |
| type | [12] | `0x00`=Linkwitz-Riley, `0x01`=Bessel, `0x02`=Butterworth |
| csum | [13] | `(sum(pkt[4:13]) - 0x20) & 0xFF` |

`[14:16]` = `00 00` (the current app sends no trailer; an older pcap had
`00 10`, ignored by the device). **No commit** — applies immediately.

The slope encoding **corrects** the earlier guess (`0x03` was mislabelled
12 dB — it's 24 dB; dsp_m2.dat's "unknown `0x01`" is just 12 dB). The old
`TYPE_HPF=0x00` was actually the Linkwitz-Riley type code.

Builders: `packet.build_hpf(ch, freq, slope_db, filter_type)` /
`build_lpf(...)` (shared `build_crossover`); slope via
`constants.slope_db_to_byte`, type via `constants.filter_type_code`.
CLI: `write hpf` / `write lpf --channel N --freq Hz --slope-db D --type T`.

### EQ band (gain + freq + Q) — SOLVED 2026-07-06 (CMD 0x0a, sub = band slot)

The 31-band parametric EQ is written with `WRITE_DSP` (CMD `0x0a`). **One
packet sets a whole band atomically — center frequency, gain, and Q** — and
the **sub-byte at [6] selects which band**: `sub = 0x08 + (band-1)`, so band
1..31 → sub `0x08`..`0x26`. Live-captured:

```
ch1 band 18 (1 kHz) +6.0 dB:    e0 a2 0a 00 b7 01 19 00 00 7a 44 b4 0a 2d
ch1 band  8 (100 Hz) −5.0 dB:   e0 a2 0a 00 b7 01 0f 00 00 c8 42 46 0a 01
ch3 band 15 → 520 Hz, Q 2.9:    e0 a2 0a 00 b7 03 16 ec ff 01 44 78 1d 75
```

| Field | Bytes | Meaning |
|-------|-------|---------|
| CMD | `0a` | WRITE_DSP |
| ADDR | `b7 NN` | `channel_addr(ch)` |
| sub | `08+band-1` | band slot (`0x19`=band 18, `0x0f`=band 8, `0x16`=band 15) |
| freq | [7:11] | float32 center Hz — settable (500 → 520 verified) |
| gain | [11] | `db_to_byte(dB)` = `round(dB×10)+0x78` |
| Q | [12] | `q_to_byte(Q)` = `round(Q×10)` (`0x0a`=Q 1.0 default, `0x1d`=Q 2.9) |
| csum | [13] | `(sum(pkt[4:13]) - 0x20) & 0xFF` |

No `[14:16]` trailer (HPF's `00 10`), **no commit** — applies immediately.
All three parameters live-verified (gain on 2 bands, freq 500→520, Q 1.0→2.9).

Because the write is atomic, changing one parameter against the live device
means re-sending the band's current freq/gain/Q (read them from the channel
block, `parse_eq_block`). This also explains the old `sub 0x26` "GAIN" from
pcaps — that was EQ **band 31** (20 kHz), not a channel gain.

CLI: `write eq --channel N --band B [--db F] [--freq Hz] [--q Q]`. Builder:
`packet.build_eq_band(ch, band, gain_db=0, freq_hz=None, q=1.0)`; band→sub via
`constants.eq_band_sub(band)`; Q via `eq.q_to_byte` / `eq.byte_to_q`.

---

## Differential check against the vendor app (2026-12-09)

`scripts/diff_app_capture.py <shim log>` decodes every packet the vendor app
sent to the uhid shim (`scripts/uhid_shim.py`), rebuilds it with the matching
`octapro.protocol.packet` builder and diffs the two byte-for-byte (bytes past
each command's checksum are reported separately as stale app buffer data).
Run the app in an isolated VM (Debian + wine + Xvfb, shim as root inside the
VM; drive it with `xdotool`, mark each action in the log with a `### label`
line). The 2026-12-09 session (530 packets: connect, mute/solo/phase/EQ-pass,
EQ bands, faders and Main to both ends, HPF/LPF, speaker type, both source
selectors, bridge, link, save/recall, RST current/all, routing, delay + units,
sensitivity, factory reset) ends with **every packet matching** after the
fixes above, except factory reset, which deliberately has no builder.

**Emulator state (2026-12-11).** The shim is stateful: it feeds every write to
`octapro.transport.amp_state.AmpState` (the same model behind `--transport fake`), which
patches the CH0..CH10 READ_BLOCK responses and the keepalive echo, so the app (or CLI) reads
back what it wrote. It models only what the real amp reports: routing row, mute, phase,
fader, delay, HPF/LPF, speaker type, 31 EQ bands, active preset slot, master volume, noise-gate
threshold (blocks) and input source / per-source volume (keepalive). EQ pass, master mute, high
source, link/bridge groups, delay unit, sensitivity and noise-gate on/off are accepted and kept
internally (tests only), like the hardware gives no read-back for them. CMD `0x0a` at CH0
switches the source to high level (payload ignored); factory reset restores the seed state.
The block trailer ([239] / master [134]) is `sum(resp[0:247]) - 138` / `sum(resp[0:142]) - 0xb8`
(mod 256), fitted to the 11 captured blocks. `uhid_shim.py --stateless` restores the old static
replay (only master volume patched). Scenario `app/vm/scenarios/emulator-state.sh` checks it.

Findings it produced: routing bank layout (builder bug), channel link and its
role in bridge/recall, input sensitivity, delay unit, factory reset address,
app value ranges, CMD 0x04 has no checksum, preset byte[12] is stale.

## Still Unknown

**Most items below are now solved** — see CLAUDE.md "What Is Still Unknown"
for current status and the relevant sections of this document; this list is
kept for research history and the handful of sub-items (e.g. cmd `0x1c` sub
`0x21` purpose) that may still be open. See `docs/findings/MANUAL_GAP.md` for
the original manual-vs-known gap and priority capture plan. Original
high-level outstanding items:

- LPF write command (expected: addr=0xNNb7, sub=?, TYPE_BYTE=?)
- EQ band gain/Q write addresses and TYPE_BYTE values
- MUTE, SOLO, phase invert, bridge commands
- Delay (time alignment) commands
- Preset save/load (M1..M6) commands — app has 16 scene slots, device manual says 6
- Routing matrix write commands
- Speaker-type write (candidate: application-level type enum 0x1a, count=6, payload 0x01..0x06 for HF/MF/LF/MHF/MLF/FF — see EXE static analysis)
- Exact meaning of cmd 0x08 (sub=0x0206 vs 0x8206 — two variants, both carry a bit-doubling data pattern)
- cmd 0x1c is **partly solved**: sub=0x28 is the CH7+CH8 bridge write (see *Bridge CH7+CH8*). sub=0x21 is a constant companion/UI-sync packet (also seen at enumeration, previously guessed to be "handshake") — its full purpose and whether the device requires it is still open
- Master volume write is solved (CMD 0x08 sub 0x0c, direct float32 dB — see *Master volume write*); positive dB range (0…+6) untested live. Note: CMD 0x04 SUB 0xa515 with a float in the data slot was tested live and is **ignored** by the device (keepalive data is inert)
- Routing matrix byte layout (32 bytes, signed int8 per output, but exact input/output mapping unclear)
- Q byte encoding (0x0a default; first EQ band uses different value e.g. 0x2b, 0x15)

### Confirmed response status codes (from `scripts/pair_pcap_requests_responses.py`)

| Status (LE, bytes 0..1 of IN payload) | `dlen` | Returned for |
|---------------------------------------|--------|--------------|
| `0f 00` (0x000f) | 11 B  | keepalive (CMD 0x04 SUB 0xa515) — payload echoes knob-vol float32 |
| `2f 00` (0x002f) | 43 B  | handshake init (CMD 0x04 SUB 0x9909) — short firmware string |
| `6a 00` (0x006a) | 102 B | firmware query (CMD 0x04 SUB 0x80f0) |
| `8d 00` (0x008d) | 137 B | master-channel read (CMD 0x05 SUB 0x0004) |
| `f6 00` (0x00f6) | 242 B | per-channel read (CMD 0x05 SUB 0xNN04) |

`dlen` is the header's declared length (addr + block). The channel *block* the
parser sees is **240 bytes** (`channel.BLOCK_WIRE_LEN`); over USB the fixed
256-byte GET_REPORT pads it with zeros, over BLE it arrives at exactly 240.
`BLOCK_LEN` (242) is the padded layout used by fixtures/tooling. (Resolved
2026-09-03 — the `short_block=240` research-log entries on every BLE read
were this padding difference, not a truncated response.)

### CMD 0x05 sub 0x0101 / 0x0001 — RECLASSIFIED as per-channel mute (2026-07-06)

**Superseded.** These were previously believed to be a "DSP commit trigger"
in two flavors. Live capture 2026-07-06 (uhid shim, toggling the app's
per-channel mute buttons) showed they are **per-channel mute/unmute**:
`0x0101` = mute (byte[7]=0x01), `0x0001` = unmute (byte[7]=0x00), addr
`0xNNb7` selects the channel. See *Mute write* above.

This explains the old puzzle — usb2 sending `0x0001` on channels that had
**not** been written was the app unmuting them, unrelated to any DSP write.
It also means **WRITE_DSP (HPF/gain) may not need a separate commit at all**
(master volume, CMD 0x08, applies immediately with no commit). `build_dsp_commit`
still emits `sub 0x0001`, which is now known to be an *unmute* of that channel;
the HPF/gain write path should be re-examined against a live device to confirm
whether any commit is required — treat the current commit step as suspect.

### Full unique command catalog from captures

See `docs/findings/MANUAL_GAP.md` → "Pcap findings" for the table of all 55 unique
(CMD, ADDR, SUB) signatures seen across `usb1.pcapng` + `usb2.pcapng`.
