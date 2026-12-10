#!/usr/bin/env python3
"""
mvo_0x4f_decrypt.py — decrypt and disassemble MVsilicon "MVO" firmware, chip 0x4F family.

WHY THIS EXISTS
---------------
MVO containers store the code record under an address-keyed XOR stream cipher.
Recovering it normally needs known plaintext: an unencrypted sibling firmware from
the same SDK, or a dump read off the device.  Neither existed for chip 0x4F, so
this script recovers the key from the image's own zero padding, then bootstraps an
NDS32 opcode model from its own output.  No donor corpus, no device dump.

PIPELINE
--------
1. parse_container  MVO header + [type u8][len u32 LE][payload] records + CRC16 trailer.
2. derive_R         Histogram of (ct_word ^ a) over the code record.  The dominant
                    values ARE the key words, because a padding word with e=f=0
                    satisfies ct = a ^ R[s] — so the padding hands us R for free.
3. solve_anchors    ks(a) = bswap^e(a) ^ bswap^f(R[s]).  For every word, test all
                    (e,f,s); a word whose plaintext is 0 pins exactly one triple.
4. opcode bootstrap Score each unsolved word by log P(b0) + log P(b1|b0), where b0 is
                    the opcode byte (high byte of the big-endian word), plus an
                    all-printable-ASCII tiebreak.  Re-solve, rebuild the model, repeat.
5. emit             <name>_code.bin, <name>_code.asm, <name>_strings.txt, <name>.labels.pkl.

CHIP-ID CHECK — READ BEFORE TRUSTING THE OUTPUT
-----------------------------------------------
The cipher above is specific to the 0x4F family.  The sc3 toolkit documents the
MVO header as:

    offset 0   2 bytes   magic, ascii "MV"
    offset 2   1 byte    chip id      (0xB1 = FIFINE SC3 family; 0x4F and 0xB5 also exist)
    offset 3   1 byte    generation   (0x58 for SC3, 0x12 for this family)
    offset 4   1 byte    package count

check_chip() therefore requires data[2] == 0x4F.  Verifying it from a raw SPI
flash dump off the board's MCU:

  * Dump contains the container -> just read those bytes.  The first three must be
    4D 56 4F and byte 3 the generation.  Nothing else is needed.
  * Bare flash image, no container -> locate the code record first: it is the
    high-entropy region (~7.9 bits/byte) that opens with a 4-byte zero word and is
    studded with long zero runs.  Pass its offset as --raw-offset, or read the
    chip-ID register over JTAG (AICE-MINI + nds32le-elf-gdb) if the SoC exposes one.
  * Free structural confirmation: derive_R() must return a short list of heavily
    repeated values (top value should show 1000+ hits on a real image).  A wrong
    chip family or a wrong region gives a flat histogram, and solve_anchors() then
    reports ~0 anchors instead of thousands.  That failure mode is the check.

USAGE
-----
    python3 mvo_0x4f_decrypt.py IMAGE.FW -o out/
    python3 mvo_0x4f_decrypt.py bare_dump.bin --raw-offset 0x400
    python3 mvo_0x4f_decrypt.py IMAGE.FW --record 3 --no-asm --iterations 1

objdump is optional: when present the model is learned from the disassembly and
quality is reported as real-mnemonic percentage; when absent it falls back to raw
byte bigrams and reports printable coverage instead.
"""
from __future__ import annotations

import argparse
import math
import os
import pickle
import shutil
import struct
import subprocess
from collections import Counter, defaultdict

MVO_MAGIC = b"MV"
CHIP_0x4F = 0x4F
KNOWN_CHIPS = {0xB1: "FIFINE SC3 family", 0x4F: "DSP480/HL490 family", 0xB5: "other MVsilicon"}
OD_CANDIDATES = ["/opt/data/nds32/bin/nds32be-unknown-elf-objdump",
                 "nds32be-unknown-elf-objdump", "nds32-elf-objdump"]
READABLE = set(" _.,%:/-[]()=;+*#")


# ---------------------------------------------------------------- primitives
def bswap(x: int) -> int:
    return struct.unpack("<I", struct.pack(">I", x))[0]


def _bs(x: int, e: int) -> int:
    return bswap(x) if e else x


def ks(a: int, e: int, f: int, s: int, R) -> int:
    """Keystream word at byte address a for label (e, f, s)."""
    return _bs(a, e) ^ _bs(R[s], f)


def crc16(data: bytes, poly: int = 0x1021, init: int = 0) -> int:
    c = init
    for x in data:
        c ^= x << 8
        for _ in range(8):
            c = ((c << 1) ^ poly) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def entropy(b: bytes) -> float:
    if not b:
        return 0.0
    n = len(b)
    return -sum(v / n * math.log2(v / n) for v in Counter(b).values())


# ---------------------------------------------------------------- 1. container
def parse_container(data: bytes):
    """-> (chip, generation, records[(type,len,payload)], crc_ok, crc_stored, crc_calc)"""
    if data[:2] != MVO_MAGIC:
        raise ValueError("bad magic %r, expected %r" % (data[:2], MVO_MAGIC))
    chip, generation, count = data[2], data[3], data[4]
    off, records = 5, []
    for _ in range(count):
        t = data[off]
        ln = struct.unpack("<I", data[off + 1:off + 5])[0]
        off += 5
        records.append((t, ln, data[off:off + ln]))
        off += ln
    trailer = data[off:]
    stored = struct.unpack("<H", trailer[:2])[0] if len(trailer) >= 2 else None
    calc = crc16(data[:off])
    return chip, generation, records, stored == calc, stored, calc


def check_chip(chip: int, generation: int):
    """-> (ok, message).  The whole pipeline is only valid for the 0x4F family."""
    if chip == CHIP_0x4F:
        return True, ("chip 0x%02X (gen 0x%02X) = 0x4F family — cipher + anchor solve apply"
                      % (chip, generation))
    return False, ("chip 0x%02X (%s), gen 0x%02X — NOT 0x4F. Expect few/no anchors; "
                   "re-derive R for this family before trusting output."
                   % (chip, KNOWN_CHIPS.get(chip, "unknown chip id"), generation))


# ---------------------------------------------------------------- 2. R table
def derive_R(words, topk: int = 32, min_count: int = 8, max_words: int = 0):
    """Histogram of ct ^ a; dominant values are the key words R[s].  -> [(Rword, count)]

    The result is a SUPERSET of the true key, deliberately: a word labelled
    (e=0, f=1) contributes bswap(R[s]) instead of R[s], so both forms land in the
    histogram as separate buckets.  On the DSP480 image 0x988ED025 and 0x8E3E1966
    are the byte-swapped forms of key words 0x25D08E98 and 0x66193E8E.  Keeping
    the superset gives the solver more capacity and measured better — 94.4% real
    mnemonics uncapped vs 91.8% when capped to the top 7.  Pass max_words > 0 to
    tighten the table if a specific key size is wanted.
    """
    h = Counter(w ^ (4 * i) for i, w in enumerate(words))
    out = [(v, c) for v, c in h.most_common(topk) if c >= min_count]
    return out[:max_words] if max_words else out


# ---------------------------------------------------------------- 3. anchors
def solve_anchors(words, R):
    """-> (labels{word:(e,f,s)}, ambiguous{word:[(e,f,s),...]}) for words that decrypt to 0."""
    labels, ambiguous = {}, {}
    nR = len(R)
    for i, ct in enumerate(words):
        a = 4 * i
        hits = [(e, f, s) for e in (0, 1) for f in (0, 1) for s in range(nR)
                if (ct ^ _bs(a, e) ^ _bs(R[s], f)) == 0]
        if len(hits) == 1:
            labels[i] = hits[0]
        elif len(hits) > 1:
            ambiguous[i] = hits
    return labels, ambiguous


# ---------------------------------------------------------------- 4. model
def _logp(P0, P1):
    tot0 = sum(P0.values()) or 1
    LOGP = [[0.0] * 256 for _ in range(256)]
    for b0 in range(256):
        d = P1[b0]
        t = sum(d.values())
        l0 = math.log((P0[b0] + 0.5) / (tot0 + 128.0))
        for b1 in range(256):
            LOGP[b0][b1] = l0 + math.log((d[b1] + 0.3) / (t + 76.8))
    return LOGP


def model_from_words(words):
    """Byte-bigram opcode model straight from decrypted words (no objdump needed)."""
    P0, P1 = Counter(), defaultdict(Counter)
    for w in words:
        b0, b1 = (w >> 24) & 0xFF, (w >> 16) & 0xFF
        P0[b0] += 1
        P1[b0][b1] += 1
    return _logp(P0, P1), sum(P0.values())


def find_objdump(explicit=None):
    if explicit:
        return explicit if os.path.exists(explicit) else None
    for c in OD_CANDIDATES:
        if os.path.exists(c):
            return c
        p = shutil.which(c)
        if p:
            return p
    return None


def _instr_lines(text):
    out = []
    for line in text.splitlines():
        p = line.split("\t")
        if len(p) < 3 or ":" not in p[0]:
            continue
        try:
            int(p[0].strip().rstrip(":"), 16)
        except ValueError:
            continue
        out.append(p)
    return out


def model_from_disasm(od, path):
    """Opcode model from the disassembly, filtered to real mnemonics.  -> (LOGP, nreal, total)"""
    r = subprocess.run([od, "-D", "-b", "binary", "-m", "n1h", "-EB", path],
                       capture_output=True, text=True)
    P0, P1, nreal, tot = Counter(), defaultdict(Counter), 0, 0
    for p in _instr_lines(r.stdout):
        tot += 1
        m = p[2].strip()
        if not m or "*unknown*" in m:
            continue
        nreal += 1
        b = [int(x, 16) for x in p[1].split()]
        if len(b) >= 2:
            P0[b[0]] += 1
            P1[b[0]][b[1]] += 1
    return _logp(P0, P1), nreal, tot


def ascii_sc(pt: int) -> float:
    by = [(pt >> 24) & 0xFF, (pt >> 16) & 0xFF, (pt >> 8) & 0xFF, pt & 0xFF]
    pr = sum(1 for x in by if 32 <= x <= 126)
    return 2.0 if pr == 4 else (1.0 if pr == 3 else 0.0)


def resolve(words, R, anchors, LOGP):
    """Assign a label to every word: anchors kept, the rest scored by the model."""
    lab = dict(anchors)
    C = [(e, f, s) for e in (0, 1) for f in (0, 1) for s in range(len(R))]
    for i, ct in enumerate(words):
        if i in lab:
            continue
        best, bsc = None, -1e18
        for (e, f, s) in C:
            pt = ct ^ ks(4 * i, e, f, s, R)
            sc = LOGP[(pt >> 24) & 0xFF][(pt >> 16) & 0xFF] + ascii_sc(pt)
            if sc > bsc:
                bsc, best = sc, (e, f, s)
        lab[i] = best
    return lab


def decrypt(words, R, lab, default=(0, 0, 0)):
    """Decrypt; words with no label yet fall back to (0,0,0) so the first
    bootstrap iteration can seed the opcode model."""
    out = []
    for i, ct in enumerate(words):
        e, f, s = lab.get(i, default)
        out.append(ct ^ ks(4 * i, e, f, s, R))
    return out


# ---------------------------------------------------------------- 5. emit
def be_bytes(words):
    return b"".join(struct.pack(">I", w) for w in words)


def find_strings(words, minlen: int = 6, min_readable: float = 0.72):
    blob = be_bytes(words)
    runs, i, L = [], 0, len(blob)
    while i < L:
        if 32 <= blob[i] <= 126:
            j = i
            while j < L and 32 <= blob[j] <= 126:
                j += 1
            if j - i >= minlen:
                s = blob[i:j].decode("latin1")
                good = sum(1 for c in s if c.isalnum() or c in READABLE)
                if good / len(s) >= min_readable:
                    runs.append((i // 4, s))
            i = j
        else:
            i += 1
    return runs


def printable_coverage(words):
    blob = be_bytes(words)
    return sum(1 for x in blob if 32 <= x <= 126) / len(blob) if blob else 0.0


# ---------------------------------------------------------------- driver
def run(path, outdir=None, record=2, raw_offset=None, iterations=3,
        od=None, asm=True, quiet=False, min_count=8, rwords=0):
    data = open(path, "rb").read()
    name = os.path.splitext(os.path.basename(path))[0]
    outdir = outdir or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    log = (lambda *a: None) if quiet else (lambda *a: print(*a))

    # --- container or bare blob
    if raw_offset is None and data[:2] == MVO_MAGIC:
        chip, gen, records, crc_ok, stored, calc = parse_container(data)
        ok, msg = check_chip(chip, gen)
        log("container: chip 0x%02X gen 0x%02X, %d records, CRC16 %s (stored 0x%04X calc 0x%04X)"
            % (chip, gen, len(records), "OK" if crc_ok else "MISMATCH", stored or 0, calc))
        log("  chip check: %s" % msg)
        cand = [r for r in records if r[0] == record]
        if not cand:
            raise SystemExit("no record of type %d (have %s)"
                             % (record, [r[0] for r in records]))
        payload = cand[0][2]
        off = data.index(payload[:16]) if len(payload) >= 16 else 0
    else:
        off = raw_offset or 0
        payload = data[off:]
        log("bare blob: no MVO container — treating bytes at 0x%X as the code record" % off)
        log("  (chip id unverifiable from a bare dump; see the docstring)")

    # --- code record body: skip the leading zero word, same as the .FW layout
    n_pre = 4 if payload[:4] == b"\0\0\0\0" else 0
    body = payload[n_pre:]
    body = body[:len(body) // 4 * 4]
    words = list(struct.unpack("<%dI" % (len(body) // 4), body))
    n = len(words)
    log("code record: %d B -> %d words (skipped %d-byte zero prefix), entropy %.3f"
        % (len(payload), n, n_pre, entropy(payload)))

    # --- R table + anchors
    Rtab = derive_R(words, min_count=min_count, max_words=rwords)
    R = [v for v, c in Rtab]
    log("derive_R: %d key words — %s"
        % (len(R), ", ".join("0x%08X(×%d)" % (v, c) for v, c in Rtab[:8])))
    if not R:
        raise SystemExit("no dominant keystream values — wrong chip family or wrong region")
    anchors, ambig = solve_anchors(words, R)
    log("solve_anchors: %d anchors, %d ambiguous" % (len(anchors), len(ambig)))
    if len(anchors) < 50:
        log("  WARNING: very few anchors — the 0x4F cipher probably does not apply here")

    # --- opcode-model bootstrap
    odpath = find_objdump(od) if (asm or od) else None
    plain_path = os.path.join(outdir, name + "_code.bin")
    lab = dict(anchors)
    for it in range(iterations):
        pt = decrypt(words, R, lab)
        open(plain_path, "wb").write(be_bytes(pt))
        if odpath:
            LOGP, nreal, tot = model_from_disasm(odpath, plain_path)
            log("  iter %d: model from disasm, corpus %d, real %.1f%%"
                % (it + 1, nreal, 100.0 * nreal / max(1, tot)))
        else:
            LOGP, ncorpus = model_from_words(pt)
            log("  iter %d: model from byte bigrams (no objdump), corpus %d, printable %.1f%%"
                % (it + 1, ncorpus, 100 * printable_coverage(pt)))
        lab = resolve(words, R, anchors, LOGP)
    pt = decrypt(words, R, lab)
    open(plain_path, "wb").write(be_bytes(pt))

    # --- strings + asm + labels
    runs = find_strings(pt)
    spath = os.path.join(outdir, name + "_strings.txt")
    with open(spath, "w") as fh:
        for w, s in runs:
            fh.write("@w%-7d %s\n" % (w, s))
    log("strings: %d readable runs -> %s" % (len(runs), spath))

    if odpath and asm:
        apath = os.path.join(outdir, name + "_code.asm")
        with open(apath, "w") as fh:
            subprocess.run([odpath, "-D", "-b", "binary", "-m", "n1h", "-EB", plain_path],
                           stdout=fh)
        r = subprocess.run([odpath, "-D", "-b", "binary", "-m", "n1h", "-EB", plain_path],
                           capture_output=True, text=True)
        lines = _instr_lines(r.stdout)
        real = sum(1 for p in lines if p[2].strip() and "*unknown*" not in p[2])
        log("disasm: %s — %d/%d real (%.1f%%)"
            % (apath, real, len(lines), 100.0 * real / max(1, len(lines))))

    lpath = os.path.join(outdir, name + ".labels.pkl")
    pickle.dump({"words": words, "R": R, "anchors": anchors, "labels": lab,
                 "n": n, "source": os.path.abspath(path)}, open(lpath, "wb"))
    log("labels: %s" % lpath)
    log("plaintext: %s" % plain_path)
    return {"n": n, "R": R, "anchors": len(anchors), "ambiguous": len(ambig),
            "plain": plain_path, "labels": lpath, "strings": spath}


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Decrypt + disassemble MVsilicon MVO firmware (chip 0x4F).")
    ap.add_argument("image")
    ap.add_argument("-o", "--outdir")
    ap.add_argument("--record", type=int, default=2,
                    help="record type to decrypt (default 2 = Code)")
    ap.add_argument("--raw-offset", help="bare blob: byte offset of the code record (hex ok)")
    ap.add_argument("--iterations", type=int, default=3)
    ap.add_argument("--objdump")
    ap.add_argument("--no-asm", action="store_true")
    ap.add_argument("--min-count", type=int, default=8,
                    help="derive_R: min histogram count to accept a key word")
    ap.add_argument("--rwords", type=int, default=0,
                    help="derive_R: cap the key table. 0 = uncapped (recommended; "
                         "the histogram is a bswap superset and uncapped measured "
                         "best on the DSP480 image).")
    ap.add_argument("-q", "--quiet", action="store_true")
    a = ap.parse_args(argv)
    ro = None
    if a.raw_offset is not None:
        ro = int(a.raw_offset, 0)
    run(a.image, outdir=a.outdir, record=a.record, raw_offset=ro,
        iterations=a.iterations, od=a.objdump, asm=not a.no_asm,
        quiet=a.quiet, min_count=a.min_count, rwords=a.rwords)


if __name__ == "__main__":
    main()
