# Firmware update & custom-firmware feasibility (2026-12-09)

Question behind this work: can we build custom firmware for the OctaPro 8.2 /
Sennuopu HIFI-X12 (e.g. to add loudness / tone compensation, which the device
does not have), and how would it be flashed?

**Short answer: not without opening the amp.** The update path over USB is now
fully understood, but the firmware is encrypted, the key and the MCU's identity
are hidden, and no firmware file for this unit exists. The next step needs the
amp enclosure open (see [Next steps](#next-steps-needs-the-amp-open)).

Nothing in this work was sent to the real amplifier. Everything below comes
from static analysis of the vendor apps, public sources, and an emulator run
in an isolated VM. Vendor binaries, firmware files and photos are **not** in
this repository; sources are linked instead.

---

## Hardware

From a public teardown of a Sennuopu X12 (drive2.ru post
[681027057957734444](https://www.drive2.ru/l/681027057957734444/), plus the
YouTube video [`vd-DiC2IPKU`](https://www.youtube.com/watch?v=vd-DiC2IPKU)):

- Main board silkscreen `SP603 V3.42`; plug-in daughterboard `DSP1452 V2.3`.
- **DSP: `ADAU1462WBCPZ`** (marking legible in the high-res photo) — not the
  ADAU1452 the board label suggests. The 1462 is the larger-memory sibling.
  Does not change the USB protocol (the MCU proxies all DSP writes).
- **MCU: LQFP44/48 with the top deliberately sanded blank.** Part number
  unknown — this is what blocks the SDK, boot protocol and decryption key.
- **25-series SPI NOR flash (SOIC-8)** top-left on the daughterboard. On an
  ADAU146x design this typically holds the DSP self-boot image and/or MCU data.
- DAC marked `4438` (AK4438); unidentified ADC; Bluetooth listed by the
  Russian distributor as "Qualcomm 5125".
- Two unpopulated-looking headers (2x3 + 1x4) near the centre — possibly
  UART/SWD/SPI debug, unverified.

Our unit's banner: `A239-A-DP603-U5.6-250110-DSP1452-BMP885B`. The Sennuopu
X12 app reads field 4 (`U5.6` → 5.6) as the firmware version and treats ≥ 5.0
as "new firmware" (only to show two extra noise-gate controls).

## The updater in the PC apps

All seven vendor PC apps checked (Audiobeat OctaPro V1.0.2/V1.0.7, AAC OctaPro
V1.0.1, Sennuopu X12 V1.2.1, X14, M10-Pro, DP-X680) contain the same Qt
`DialogUpgrade` ("固件升级", firmware upgrade):

- In the OctaPro apps the menu item is created and then hidden with
  `QAction::setVisible(false)`; nothing re-shows it. In the X12/X14 apps it is
  not built at all (dead code).
- No online update check; the apps contain no URLs of their own.
- None of the apps (or the Android APKs) embeds a firmware image.
- The vendor (Guangzhou NISSON) download pages (via the Internet Archive) list
  manuals and apps only — no firmware, no update instructions. The manual
  mentions the firmware version but describes no update procedure.

## `.FW` file format

Confirmed against a real Nisson firmware file for a sibling product (DP-X10,
`A161-A-HL490-V1.8-200620-DSP480-BAT_A1.FW`, shared publicly in the [drive2.ru
DP-X10 review](https://www.drive2.ru/c/563050010053194536/) comments together with the standalone `DSP升级工具V1.1.0.exe`).
**That file is for different hardware (DSP480 + HL490) — never flash it on an
OctaPro.**

```
[0..1]  'M' 'V'               magic
[2]     chip id (0x4F = 'O')  -> the "MVO" in the magic is MV + chip 0x4F
[3]     generation (0x12)
[4]     package count
then per package: [type u8][len u32 LE][payload len bytes]
  type 1, 3  -> skipped by the updater (Command 3 B, FlashDriver 1972 B in the DP-X10 file)
  type 2     -> code package, code_len = len - 4
  type 4     -> const package, const_len = len - 4
code_len must be > 0x10000
file[-4:-2] = "FileCrc" = CRC16-CCITT (poly 0x1021, init 0) over file[:-4], stored LE
```

The code package (and FlashDriver) are encrypted with an address-keyed XOR
cipher — **reverse-engineered for chip `0x4F`** in [`FW0x4F_CIPHER.md`](FW0x4F_CIPHER.md),
which also confirms an MVsilicon SoC with an NDS32 core. That is verified for
the DP-X10 sibling file only; whether *our* amp's sanded MCU is the same chip
is still a hypothesis.

## Update protocol (confirmed in an emulator)

The standalone DP-X10 flasher was run end-to-end under wine in an isolated
QEMU VM against a fake HID device (`scripts/uhid_upgrade_shim.py`, a Linux
`/dev/uhid` device), fed the DP-X10 `.FW`. It reached 100% and logged
`code upgrade ok / const upgrade ok / upgrade ok`. No hardware involved.

**Entering update mode.** The tool walks every HID interface with usage page
`0xFF00`. For one at **usage `0x01`** (the amp's normal interface, see
`docs/HID_DESCRIPTORS.md`) it sends a 2-byte HID **Feature report `00 55`**
(report ID 0, value `0x55`) via `HidD_SetFeature`, then re-scans. The device
is expected to re-enumerate as an interface at **usage page `0xFF00`, usage
`0xAA55`**, which is the one the transfer talks to. (Verified in the DP-X10
tool; the OctaPro/X12 `DialogUpgrade` uses the same usage constants.)

**Transfer** (OUT = 256-byte output reports; IN = 256-byte input reports):

1. `cxxx` header: `63 78 78 78 00 00 00 00`, then u32 LE `code_len − 0x10000`,
   u32 LE `const_len`, u32 `0`, byte `0x55`.
2. Read the reply. `reply[0] == 0x55` → send the code; else `reply[1] == 0x55`
   → send the const data; else finish.
3. `codedata` header, then the code payload as 256-byte reports grouped in
   **4 KB chunks (16 reports)**, padded to a 0x1000 boundary. After **each
   chunk** the tool reads one status report and expects `0x55`.
4. `constdat` header, then the const payload the same way.
5. `upinfo` header + `ok` (or `er`).

For the DP-X10 file (code_len 398 504, const_len 0) this was exactly 1316
output reports (1 `cxxx` + 1 `codedata` + 1312 data + 1 `constdat` + 1
`upinfo`) and 83 status reads.

**The firmware is sent verbatim.** The bytes streamed after `codedata` are the
code package body from offset `0x10004` onward, byte-for-byte (4096/4096 match
on the dumped chunk) — no PC-side transform. So the amp's bootloader decrypts
(and/or decompresses) the image itself; the PC never sees plaintext and never
holds a key.

Not answered by the emulator: what a real amp returns to `cxxx` (the shim
forces `0x55`; a real bootloader may return version/handshake data there), and
the encryption itself.

**Emulation note (wine):** `HidD_GetInputReport` is not forwarded to uhid as a
GET_REPORT; wine answers it from its cached last input report. The shim
therefore streams an all-`0x55` status as input reports continuously (a
`55 55` prefix alone is not enough — wine's framing shifts which byte lands at
`reply[0]`).

## Why custom firmware is blocked

- The image is encrypted; decryption happens on the amp. No key, no bootloader
  dump, no SDK. **Update:** the cipher for one MVsilicon chip family (`0x4F`)
  has since been reverse-engineered from a public sibling-device `.FW` file alone, no
  donor needed — see `docs/findings/FW0x4F_CIPHER.md`. It only applies here if
  our amp's sanded MCU turns out to be that same chip family; unconfirmed.
- The MCU marking was removed on purpose, so the chip family (and its boot ROM
  / debug interface) is unknown.
- No `.FW` for this hardware (DP603 / DSP1452) exists publicly; the vendor has
  not published any.
- There is no app-level path to load custom DSP code: the USB protocol only
  writes parameters (see `PROTOCOL.md`).

## Next steps (needs the amp open)

The amp enclosure has to be opened on a bench (no car disassembly beyond
removing the amp). In priority order:

1. **Read the SPI flash** — the cheapest way in. CH341A programmer + SOIC-8
   test clip, amp **unpowered**:
   `flashrom -p ch341a_spi -r dump1.bin`, read 2–3 times and `cmp` the dumps
   (in-circuit clip reads can be flaky; lift the chip if they disagree).
   Then: entropy map; look for an ADAU146x self-boot image (SigmaStudio export),
   the banner string, the `MVO` container, and whether contents are plaintext.
   This is the most likely way to get readable DSP code for this unit. If the
   dump turns out to be an `MVO` container with chip id `0x4F`, run
   `scripts/mvo_0x4f_decrypt.py` on it directly — see
   `docs/findings/FW0x4F_CIPHER.md` §9.
2. **Photograph** (well-lit, magnified): the sanded MCU (package/pin count),
   the flash marking, the Bluetooth module, the main board, and both headers;
   probe the headers with a multimeter for GND / 3V3 / TX / RX.
3. **Optional, over USB without opening anything — low but non-zero risk:**
   send Feature report `00 55` to the real amp and watch whether it
   re-enumerates at usage `0xAA55`. That would prove update mode is reachable
   over the normal cable. The captured protocol waits for `cxxx` before
   writing anything, so entry alone *should* not erase the firmware — but with
   no recovery `.FW` for this unit, a bootloader that behaves otherwise could
   brick it. Only do this once a recovery file exists or the risk is accepted.

## Tools in this repo

- `scripts/uhid_upgrade_shim.py` — fake update-mode device (usage `0xAA55`)
  for running a vendor flasher against, inside a VM. Logs every report and
  acknowledges everything with `0x55`.
- `scripts/uhid_shim.py` — fake normal-mode device (usage `0x01`) used for
  protocol captures from the configuration app.
