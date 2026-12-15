#!/usr/bin/env python3
"""Ad-hoc sign a macOS .app bundle from the inside out, then optionally build the dmg.

Why: Tauri leaves the bundle with only a linker-signed main binary, no sealed resources and an
unbound Info.plist, around ~60 nested Mach-O files (the frozen engine) that nothing seals. On
Apple silicon a quarantined download of that bundle is reported as "damaged" (specs/008-macos-
signing/research.md). This script signs every nested Mach-O first (deepest first), then the
bundle itself (which seals Info.plist and every resource), and verifies the result with
`codesign --verify --deep --strict`. Identity `-` = ad hoc: no certificate, no secret, no
notarisation, so Gatekeeper still asks the user to approve the first start.

Stdlib only. `--dry-run` prints the commands instead of running them (any OS, used by tests).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

IDENTIFIER = "dev.octapro.desktop"
VOLNAME = "OctaPro"
# 64-bit Mach-O (both byte orders) and fat/universal binaries
MACHO_MAGICS = (
    bytes.fromhex("feedfacf"),
    bytes.fromhex("cffaedfe"),
    bytes.fromhex("cafebabe"),
    bytes.fromhex("bebafeca"),
)


class SignError(Exception):
    pass


def is_macho(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as fh:
        return fh.read(4) in MACHO_MAGICS


def find_macho(app: Path) -> list[Path]:
    """Every Mach-O file below the bundle, deepest paths first (inner code before outer)."""
    found = [p for p in app.rglob("*") if is_macho(p)]
    return sorted(found, key=lambda p: (-len(p.relative_to(app).parts), str(p)))


def sign_commands(app: Path, identifier: str = IDENTIFIER) -> list[list[str]]:
    cmds = [
        ["codesign", "--force", "--sign", "-", "--timestamp=none", str(p)] for p in find_macho(app)
    ]
    cmds.append(
        [
            "codesign", "--force", "--sign", "-", "--timestamp=none",
            "--identifier", identifier, str(app),
        ]
    )
    return cmds


def verify_commands(app: Path) -> list[list[str]]:
    return [["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)]]


def dmg_commands(app: Path, dmg: Path, stage: Path) -> list[list[str]]:
    return [
        ["ditto", str(app), str(stage / app.name)],
        ["ln", "-s", "/Applications", str(stage / "Applications")],
        [
            "hdiutil", "create", "-volname", VOLNAME, "-srcfolder", str(stage),
            "-ov", "-format", "UDZO", str(dmg),
        ],
    ]


def run(cmds: list[list[str]], dry_run: bool) -> None:
    for cmd in cmds:
        print("+", " ".join(cmd), flush=True)
        if not dry_run:
            subprocess.run(cmd, check=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app", type=Path, required=True, help="path of OctaPro.app")
    ap.add_argument("--dmg", type=Path, help="also build this dmg from the signed app")
    ap.add_argument("--stage", type=Path, help="scratch dir for the dmg contents (must not exist)")
    ap.add_argument("--identifier", default=IDENTIFIER)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    try:
        if not (args.app / "Contents" / "Info.plist").is_file():
            raise SignError(f"{args.app} is not an app bundle (no Contents/Info.plist)")
        if args.dmg is not None and args.stage is None:
            raise SignError("--dmg needs --stage")
        run(sign_commands(args.app, args.identifier), args.dry_run)
        run(verify_commands(args.app), args.dry_run)
        if args.dmg is not None:
            assert args.stage is not None
            if args.stage.exists():
                raise SignError(f"stage dir {args.stage} already exists")
            args.dmg.parent.mkdir(parents=True, exist_ok=True)
            if not args.dry_run:
                args.stage.mkdir(parents=True)
            run(dmg_commands(args.app, args.dmg, args.stage), args.dry_run)
    except (SignError, subprocess.CalledProcessError, OSError) as exc:
        print(f"sign_macos: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
