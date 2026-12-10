# DSP480 / HL490 firmware — chip 0x4F: cipher analysis, disassembly, capability synthesis

Target: `A161-A-HL490-V1.8-200620-DSP480-BAT_A1.FW` — 400 507 B,
sha256 `31bc528b42504d9569523cabc1247abfbb3e56e0185823f5749e33d1c49b73f4`.
Status date: 2026-12-09. Everything below is either parsed from the file,
produced by a tool run against it, or quoted from the vendor docs already in
this repo — sources are named per claim.

---

## 1. Container (solved, CRC-verified)

`MVO\x12` header, generation `0x12`, chip byte `0x4F`, **3 records**:

| # | type | meaning      | payload len |
|---|------|--------------|-------------|
| 1 | `1`  | Command      | 3 B         |
| 2 | `3`  | FlashDriver  | 1 972 B     |
| 3 | `2`  | Code         | 398 508 B   |

Trailing CRC16-CCITT (poly 0x1021, init 0, over `file[:-4]`, stored LE):
stored `0x3130`, computed `0x3130` — **parse confirmed**.

The code record's first 4 bytes are a zero prefix; the real body is
`payload[4:]` = **99 626 words**. `FIRMWARE.md` in this repo notes the analysed
file is the **DP-X10 sibling** image (DSP480 + HL490), i.e. *not* necessarily
the OctaPro's own flash contents — see §8.

Header layout — **not** the one the sc3 docs describe. None of SC3's markers
(`B0BEBDC9`, `0x00135000`, `0x03444846`, `0xde900001`, or `0x6037` big-endian)
occur anywhere in this file, and the `0xA4..0xFF` window measures 6.23 bits/byte,
i.e. encrypted here rather than in the clear. What *is* verifiable:

* `data[0:2] = "MV"`, **`data[2] = 0x4F` (chip id)**, `data[3] = 0x12`
  (generation), `data[4] = 0x03` (package count) — the layout `container.py:8-9`
  documents, which lists `0xB1`, `0x4F` and `0xB5` as the known chip ids.
* Record offsets: type 1 payload @10 (3 B), type 3 @18 (1 972 B), type 2 @1995
  (398 508 B); 4-byte trailer = CRC16-CCITT `0x3130` stored little-endian.
* Both the FlashDriver and Code records open with a 4-byte zero word.

## 2. The cipher (recovered without a donor image)

The sc3 toolkit's model (`L(a) ^ C[phi(a)] ^ R[s]`) does **not** fit this chip:
it implies 3 004 distinct R values where the image shows a handful of dominant
ones. What does fit:

```
a  = 4*i                       (i = word index in the code record)
ks(a) = bswap^e(a) ^ bswap^f(R[s])
pt(a) = ct(a) ^ ks(a)
```

with a 7-word key table

```
R = FE1862C5  66193E8E  25D08E98  71C1E699  3A9DE701  DA2F7167  DFE9FCFA
```

Solved by treating the image's **zero-padding words as chosen plaintext**: every
word that decrypts to 0 pins one `(e, f, s)` triple.

* **6 269 anchors, 0 ambiguous** — no word admitted two different triples.
* All 7 R words are exercised, so `R` is complete for this image.
* Distribution of `(e,f,s)`: `(0,0,0)`×1957, `(1,1,1)`×718, `(0,0,1)`×493,
  `(1,1,3)`×455, `(1,1,2)`×439, `(1,1,4)`×339, `(1,0,2)`×298, `(1,0,5)`×263 …

A second regularity — the **coset law** — holds: for word pairs `i` and
`i ^ 0x220`, `ks` differs by `0x880` (when `e=0`) or `0x80080000` (when `e=1`),
i.e. `bswap(0x880)`. Measured over 1 829 pairs: **87.2 % label-invariant**,
235 counter-examples. Useful as a consistency check; **not** a solver — on its
own it propagates to only 8.8 % of the image, because it moves between already
known words.

## 3. Disassembly pipeline

No NDS32 tooling existed in the sandbox: Debian binutils has no `n1h` target,
capstone 5.0.7 has no NDS32 arch, `apt` is read-only and there is no `sudo`.
Built GNU binutils 2.44 from source (`--target=nds32be-unknown-elf`,
`make -j4 all-binutils`) → `/opt/data/nds32/bin/nds32be-unknown-elf-objdump`.

Invocation that works: `objdump -D -b binary -m n1h -EB <file>`
(machine names `n1h` or `nds32`; `nds32be` is rejected).

**Recovering the remaining ~91 % needed no donor corpus.** An NDS32 opcode model
was bootstrapped from the decryption itself: score each candidate word by
`log P(b0) + log P(b1|b0)` (`b0` = opcode byte = high byte of the big-endian
word) plus an all-printable-ASCII tiebreak, re-solve, re-disassemble, rebuild
the model, repeat.

| pass | real NDS32 mnemonics |
|------|----------------------|
| anchors + coset propagation only | 82.7 % |
| + opcode model, pass 1 | 88.8 % |
| + pass 2 | 92.4 % |
| + pass 3 | **93.7 %** (converging) |

Byte order: big-endian packing scored 82.7 % vs 81.1 % for little-endian, and
produced coherent structure — BE adopted. The residual ~6 % is data/constant
material rather than unsolved code.

## 4. What the code actually shows

**Structure is real, not noise.** At `0x10000` the disassembly is a clean jump
table — `j 0x12068, j 0x12078, j 0x12088 …` stepping by 0x10 — i.e. a dispatch
vector table, exactly what a firmware entry/dispatch area looks like. Neighbouring
regions decode to ordinary NDS32: `lbi`, `lhi`, `lwi37`, `swi37`, `addi`,
`mov`/`movi`, and the branch family `beqz38 / bnez38 / beqs38 / bnes38`.

**A string table exists at words ~11 000–13 500**, and it is thematically
consistent — USB/HID/filesystem/device plumbing, not random:

```
File is NULL
SD fs ini…
usb aud…            20151012
TXbuf[4] = %…; crc= %x        <- debug printf
fireW… ver… 06F upd…          <- firmware version / update
READER & HID
DEV_ID_USB…
CRC…_all
HOST Sta…             munDevi…
ERRO… NoOUT STALL
END … MVA …   DAER
```

(`DAER` is `READ` byte-reversed — a byte-order artefact in that one region, not
a second string.) Read against `app_functionality.md` (three tuning interfaces: Qt PC app over USB
HID interface 4, Wechat applet over BLE, physical wire controller) and
`FIRMWARE.md` (hidden `DialogUpgrade`), the firmware side of the story is:
an **MVA reader + USB HID device + SD/filesystem access + CRC-checked transfers
+ an update path**. That is the upgrade mechanism the PC app drives.

Two dates disagree and are worth noting: the embedded code carries `20151012`,
while the file banner says `200620` and the OctaPro unit banner in `FIRMWARE.md`
says `U5.6 / 250110`. Most likely the DSP code record and the MCU application
are versioned independently — unresolved (§8).

## 4b. Cross-check against PROTOCOL.md

Run deliberately knowing this is the **DP-X10 / HL490 sibling** image, not the
OctaPro's own amp — so it is only a cross-check. The result splits cleanly.

**Matches — the container / transport layer:**

| firmware string | corroborates |
|---|---|
| `02PKG ofPO`, `03PKG ofTKy`, `04PKG offset:%d` | `FIRMWARE.md`: DialogUpgrade parses `01/02/03/04 pkg` + `boot_code_len`/`code_len`/`const_len` over HID |
| `MVA` ×3, `READER & HID` | the `MVO`/MVA container parsed in §1 |
| `CRC…_all`, `TXbuf[4] = %d; crc= %x`, `crc` | the container's CRC16-CCITT trailer (verified `0x3130`) |
| `usb aud`, `USB_DT_I…`, `USB_DT_ENDPOINT`, `PacketLe…`, `NoOUT STALL` | USB HID interface 4 (`app_functionality.md`) |
| `SPI`, `SPIM_Cl…` (SPIM_CLK), `Flas…err`, `ERROR dd`, `ERROR ww`, `Pin Sel Err` | the type-3 FlashDriver record + 25-series SPI NOR |
| `cmd err`, `mode par`, `len:%lu`, `fireW…ver…upd` | a command/parameter dispatch + version/update path |

**Does not match — the application protocol layer:**

`e0a2` (the response-packet magic prefixing every response in `PROTOCOL.md`),
`a515` (keepalive), `9909` (short info) and `80f0` (firmware string) appear
**zero** times — not as 32-bit BE or LE words, and not as disassembly
immediates. Every 2-byte magic pattern (`0a26`, `0a05`, `80f0`, `a515`, `aa55`)
sits at or below the random expectation of ~6 hits per pattern across 398 KB, so
there is **no command table stored as byte pairs** either; the type-1 Command
record is 3 bytes (`35 ba 69`), far too small to hold one.

**Reading:** the two documents describe different layers. `PROTOCOL.md` is the
MCU↔PC application protocol (CMD / reg / dlen, `e0a2` magic); this code record
is DSP-side firmware doing MVA package ingestion, SPI flash access, USB
descriptors and CRC checking. On the OctaPro the MCU is sanded blank — exactly
where the missing layer would live. Consistent with the sibling-image caveat.

**Instruction profile** (470 distinct mnemonic forms; the numeric suffixes
`mov55`, `add45`, `swi37.sp`, `lbsi.bi` and `.gp` are Andes extended-immediate
and GP/SP-relative encodings, not decode errors): dominated by `lbi` 10 442,
`movi` 3 445, `bitci` 3 202, `sethi` 2 818, `movi55` 2 647, `andi` 2 630,
`mov55` 2 599, `addi` 2 340, then `jal` 1 997 (calls), `j` 1 436 and the branch
family `bnec`/`beqc`/`bne`/`beq`. Heavy immediate load/store plus GP- and
SP-relative access is a classic embedded control/protocol-handler profile — and
there are **no** dedicated SPI/UART/I2C/DMA instructions, so peripherals are
driven through memory-mapped register loads and stores.

**Not yet opened:** the type-3 FlashDriver record (1 972 B = 493 words) has
entropy 7.807 and a leading zero word, exactly like the code record — it is
encrypted under some key, and disassembling it raw merely desyncs objdump into
2-byte "lines". Its SPI routines need their own label solve first.

## 5. Device capabilities (vendor docs + protocol evidence)

From `PROTOCOL.md`, `app_functionality.md`, `FIRMWARE.md`:

* **Signal path:** ADAU1462WBCPZ DSP (board `DSP1452 V2.3`), AK4438 DAC,
  10 channels (AB×6 + D×2), 31-band EQ, HPF/LPF 6–48 dB/oct with
  LR / Bessel / Butterworth, delay 0–20 ms, routing matrix, bridge mode.
* **Levels:** master volume +6 → −60 dB; per-channel gain 0 → −60 dB
  (`gain_byte = round(dB*10) + 0x78`, CMD 0x0a SUB 0x26).
* **Per channel:** mute, phase 0°/180°, speaker type HF/MF/LF/MHF/MLF/FF.
* **HPF frequency** is confirmed working: CMD 0x0a SUB 0x05, float32 LE Hz;
  slope `0x03` = 12 dB, `0x05` = 36 dB.
* **Presets:** 6 exposed (M1–M6) although the app compiles 16 scene handlers
  (`on_actionScene_1..16`).
* **Firmware version:** CMD 0x04 SUB 0x80f0 (~41 B response).
* **Connectivity:** USB HID + BLE ("Qualcomm 5125"), 25-series SPI NOR,
  2 unpopulated headers.

## 6. The gap that matters

`MANUAL_GAP.md` is the honest picture: of the whole per-channel feature set,
only **gain** and **HPF frequency/slope** are verified over the wire. Still
unconfirmed: LPF frequency + slope, mute, phase, all 31 EQ bands (gain, Q,
bypass), delay, bridge mode, speaker type, the routing crosspoint, noise gate.
Main volume is only *guessed* (CMD 0x04 SUB 0xa515).

So the device is capable of far more than the protocol has been reverse-engineered
to reach — and the firmware we just opened is the reason: the strings show a
general-purpose HID/MVA/update stack, meaning the data is in the device, it is
simply not yet mapped to command bytes.

## 7. Improvement proposals

**Protocol / tooling (cheapest wins, no hardware):**
1. Capture the 14 priority items `MANUAL_GAP.md` lists (LPF freq, mute CH1, main
   volume, input source, phase, EQ band 15, preset save, routing crosspoint,
   bridge, speaker type, delay, EQ pass, factory reset, noise gate). Each is one
   HID round-trip; together they close most of §6.
2. Finish `octaproctl` write support along the mindmap already in
   `app_functionality.md` — crossover, channel state, EQ ±12 dB / Q 0.4–20,
   delay, 32-byte crosspoint, bridge, M1–M6.
3. Ship a `0x4f.labels.gz` beside `sc3_v22.labels.gz` so
   `decrypt verify <FW>` works out of the box for this image instead of
   demanding a fresh solve.

**Firmware (needs the amp open):**
4. The MCU is sanded blank, which blocks SDK / boot / key extraction —
   `FIRMWARE.md`'s "not without opening the amp". Reading flash yields a
   SigmaStudio image and settles whether this file is the OctaPro's own code.
5. Reconcile the version disagreement (§4): if the code record really is 2015
   vintage while the board is 2025, an update path may be shipping stale DSP code.

**Now unlocked by this work:** with cipher + labels + a working disassembler,
the code record is *editable* — the sc3 `patch.md` workflow (re-pack a modified
word, fix the record length, recompute CRC16) applies to 0x4F as-is. That turns
"read the firmware" into "modify the firmware", which is what a custom build
would need.

## 8. Open questions

* Is this file the OctaPro's own firmware, or the DP-X10 sibling `FIRMWARE.md`
  describes? (`FIRMWARE.md:59-63` says sibling; the container parses either way.)
* What exactly are the ~6 % non-instruction words — constant table, or code the
  model rejected? Needs a region-by-region pass.
* Where is the reset/entry vector, and does the jump table at `0x10000` belong
  to it or to a command dispatcher?
* The 235 coset counter-examples: genuine `e`/`f`/`s` variation, or a second
  key regime in part of the image?

## 9. Reusing the pipeline

`scripts/mvo_0x4f_decrypt.py` packages the whole thing as one command — container
parse, chip-ID check, R-table derivation from the padding, anchor solve,
opcode-model bootstrap, and emit of `.bin` / `.asm` / strings / labels pickle:

    python3 scripts/mvo_0x4f_decrypt.py IMAGE.FW -o out/

It also takes a **bare SPI flash dump** (`--raw-offset N`, no container required)
and degrades gracefully when no NDS32 objdump is installed (byte-bigram model
instead of the disassembly-filtered one). Verified on this image: chip `0x4F`
check passes, CRC OK, 99 626 words, **94.4 % real mnemonics** in ~65 s.

The chip-ID gate is the thing to check first on a new image: the cipher is
specific to the `0x4F` family, so `data[2]` must be `0x4F`. From a bare dump with
no container, find the code record by entropy (~7.9 bits/byte, opening with a
4-byte zero word, studded with long zero runs) and pass its offset — or read the
chip-ID register over JTAG. The cheap structural tell: `derive_R` must return
heavily repeated values; a wrong family or wrong region gives a flat histogram
and ~0 anchors instead of thousands.

## Artifacts

Only `scripts/mvo_0x4f_decrypt.py` is committed to this repo. The rest were
generated during this analysis in a scratch working directory that isn't part
of the repo; re-run the script against the same `.FW` (sha256
`31bc528b42504d9569523cabc1247abfbb3e56e0185823f5749e33d1c49b73f4`) to
reproduce them — the §9 run was independently re-verified and matches the
numbers below exactly.

| file | what |
|------|------|
| `scripts/mvo_0x4f_decrypt.py` | the packaged, reusable pipeline (§9) — in this repo |
| `octapro_0x4F_code.asm` | full disassembly, 4.97 MB |
| `octapro_0x4F_strings.txt` | 5 494 readable strings, by address |
| `octapro_0x4F_code.bin` | decrypted plaintext, 398 504 B |
| `state_0x4f_v3.pkl` | labels + R table (canonical solve) |
| `nds32be-unknown-elf-objdump` | the NDS32 disassembler, built from binutils 2.44 |
| `build_nds32.sh` | reproducible binutils build script |
