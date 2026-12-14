#!/usr/bin/env python3
"""Pack the frozen one-dir engine into a deterministic zip (same input, same bytes).

Entries are relative to the engine directory, sorted, with a fixed timestamp; the executable
bit is kept (Unix mode in external_attr). Stdlib only.
"""

from __future__ import annotations

import stat
import sys
import zipfile
from pathlib import Path

FIXED_DATE = (1980, 1, 1, 0, 0, 0)
EXE_NAMES = ("octapro-engine", "octapro-engine.exe")


def pack(src_dir: Path, zip_path: Path) -> None:
    src_dir = Path(src_dir)
    files = sorted(p for p in src_dir.rglob("*") if p.is_file())
    if not files:
        raise ValueError(f"{src_dir} holds no files")
    rels = [p.relative_to(src_dir).as_posix() for p in files]
    if not any(r in EXE_NAMES for r in rels):
        raise ValueError(f"{src_dir} has no {' or '.join(EXE_NAMES)}")
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p, rel in sorted(zip(files, rels, strict=True), key=lambda t: t[1]):
            info = zipfile.ZipInfo(rel, FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            is_exec = bool(p.stat().st_mode & stat.S_IXUSR) or rel in EXE_NAMES
            info.external_attr = (stat.S_IFREG | (0o755 if is_exec else 0o644)) << 16
            zf.writestr(info, p.read_bytes(), compresslevel=9)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: pack_engine.py <engine-dir> <out.zip>", file=sys.stderr)
        return 2
    try:
        pack(Path(args[0]), Path(args[1]))
    except (ValueError, OSError) as exc:
        print(f"pack_engine: {exc}", file=sys.stderr)
        return 2
    print(f"packed {args[0]} -> {args[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
