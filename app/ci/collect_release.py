#!/usr/bin/env python3
"""Copy the Tauri build outputs to release-files/ under uniform names.

Name: OctaPro_<version>_<os>-<arch>.<ext>. The version comes from tauri.conf.json, os and arch
from the arguments (CI feeds runner.os / runner.arch), never from Tauri's own file names.
Stdlib only. Exit 2 with one clear line on any inconsistency.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

# kind -> (glob under the build dir, extension)
KINDS: dict[str, tuple[str, str]] = {
    "appimage": ("bundle/appimage/*.AppImage", "AppImage"),
    "deb": ("bundle/deb/*.deb", "deb"),
    "rpm": ("bundle/rpm/*.rpm", "rpm"),
    "dmg": ("bundle/dmg/*.dmg", "dmg"),
    "exe": ("octapro-tauri.exe", "exe"),
}
EXPECTED: dict[str, tuple[str, ...]] = {
    "linux": ("appimage", "deb", "rpm"),
    "macos": ("dmg",),
    "windows": ("exe",),
}
FORBIDDEN = ("bundle/msi/*", "bundle/nsis/*")
ARCHES = ("x64", "arm64")
DEFAULT_CONF = Path(__file__).resolve().parents[1] / "tauri" / "src-tauri" / "tauri.conf.json"


class CollectError(Exception):
    pass


def release_name(kind: str, version: str, os_name: str, arch: str) -> str:
    return f"OctaPro_{version}_{os_name}-{arch}.{KINDS[kind][1]}"


def tag_version(tag: str) -> str:
    m = re.fullmatch(r"app-v(\d+\.\d+\.\d+)(?:-[0-9A-Za-z.]+)?", tag)
    if not m:
        raise ValueError(f"malformed tag {tag!r} (expected app-vX.Y.Z[-suffix])")
    return m.group(1)


def read_version(conf_path: Path) -> str:
    return str(json.loads(conf_path.read_text(encoding="utf-8"))["version"])


def plan(build_dir: Path, os_name: str, arch: str, version: str) -> list[tuple[Path, str]]:
    if os_name not in EXPECTED:
        raise CollectError(f"unknown os {os_name!r}")
    if arch not in ARCHES:
        raise CollectError(f"unknown arch {arch!r}")
    for pattern in FORBIDDEN:
        found = sorted(build_dir.glob(pattern))
        if found:
            raise CollectError(f"unexpected installer kind: {found[0]}")
    out: list[tuple[Path, str]] = []
    seen: dict[str, Path] = {}
    for kind in EXPECTED[os_name]:
        files = sorted(p for p in build_dir.glob(KINDS[kind][0]) if p.is_file())
        if not files:
            raise CollectError(f"missing {kind} in {build_dir}")
        for f in files:
            name = release_name(kind, version, os_name, arch)
            if name in seen:
                raise CollectError(f"duplicate target {name}: {seen[name]} and {f}")
            seen[name] = f
            out.append((f, name))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build-dir", type=Path, required=True)
    ap.add_argument("--os", dest="os_name", required=True)
    ap.add_argument("--arch", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tag")
    ap.add_argument("--conf", type=Path, default=DEFAULT_CONF)
    args = ap.parse_args(argv)
    try:
        version = read_version(args.conf)
        if args.tag is not None and tag_version(args.tag) != version:
            raise CollectError(f"tag {args.tag} does not match version {version}")
        items = plan(args.build_dir, args.os_name, args.arch, version)
    except (CollectError, ValueError, OSError, KeyError) as exc:
        print(f"collect_release: {exc}", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    for src, name in items:
        shutil.copy2(src, args.out / name)
        print(f"{src} -> {args.out / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
