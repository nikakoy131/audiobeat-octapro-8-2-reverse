#!/usr/bin/env python3
"""Smoke client for the octapro engine (stdlib only, so it runs next to a frozen engine).

    smoke_client.py [--transport usb|hid|fake] [--script default|metrics|mixer] [--mixer] [--json-out F]
                    [--engine CMD ...]          (--engine consumes the rest of the line)

Starts the engine, runs a short scripted conversation, prints one line per step
(`ok|FAIL <step> <ms> ms <detail>`), optionally writes a JSON report and exits 0 only if every
step succeeded.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from queue import Empty, Queue
from typing import Any

TIMEOUT_S = 15.0

SCRIPTS: dict[str, list[tuple[str, str, dict[str, Any]]]] = {
    "default": [
        ("hello", "engine.hello", {}),
        ("connect", "device.connect", {}),
        ("channel.read", "channel.read", {"ch": 1}),
        ("eq.set_band", "eq.set_band",
         {"ch": 1, "band": 12, "freq_hz": 1000.0, "gain_db": 3.0, "q": 1.0}),
        ("channel.set_mute", "channel.set_mute", {"ch": 3, "on": True}),
        ("shutdown", "engine.shutdown", {}),
    ],
    "metrics": [
        ("hello", "engine.hello", {}),
        ("connect", "device.connect", {}),
        ("channel.read", "channel.read", {"ch": 1}),
        ("shutdown", "engine.shutdown", {}),
    ],
    # feature 002: every method of the main mixer window, dry-run (nothing is sent)
    "mixer": [
        ("hello", "engine.hello", {}),
        ("connect", "device.connect", {}),
        ("channel.read_all", "channel.read_all", {}),
        ("channel.set_delay", "channel.set_delay", {"ch": 2, "ms": 1.5, "dry_run": True}),
        ("channel.set_speaker_type", "channel.set_speaker_type",
         {"ch": 5, "type": "mhf", "dry_run": True}),
        ("channel.solo", "channel.solo", {"ch": 3, "on": True, "dry_run": True}),
        ("master.set_mute", "master.set_mute", {"on": True, "dry_run": True}),
        ("source.set_low", "source.set_low", {"source": "optical", "dry_run": True}),
        ("source.set_high", "source.set_high", {"source": "usb_disk", "dry_run": True}),
        ("link.set", "link.set", {"groups": [[1, 2, 3]], "dry_run": True}),
        ("delay.set_unit", "delay.set_unit", {"unit": "cm", "dry_run": True}),
        ("shutdown", "engine.shutdown", {}),
    ],
    # feature 003: every method of the dialogs, dry-run (the file round trip uses a temp folder)
    "dialogs": [
        ("hello", "engine.hello", {}),
        ("connect", "device.connect", {}),
        ("channel.read", "channel.read", {"ch": 3}),
        ("routing.set", "routing.set", {"ch": 3, "changes": {"HL-3": 40}, "dry_run": True}),
        ("bridge.set", "bridge.set", {"on": True, "dry_run": True}),
        ("preset.save", "preset.save", {"slot": 3, "dry_run": True}),
        ("preset.recall", "preset.recall", {"slot": 3, "dry_run": True}),
        ("sensitivity.set", "sensitivity.set", {"level": "20v", "dry_run": True}),
        ("noise_gate.measure", "noise_gate.measure", {"dry_run": True}),
        ("noise_gate.set_threshold", "noise_gate.set_threshold", {"db": -80, "dry_run": True}),
        ("noise_gate.set_enabled", "noise_gate.set_enabled", {"on": False, "dry_run": True}),
        ("eq.reset", "eq.reset", {"all": True, "dry_run": True}),
        ("preset.export", "preset.export", {"path": "<TMP>/smoke.dat"}),
        ("preset.import", "preset.import", {"path": "<TMP>/smoke.dat", "dry_run": True}),
        ("shutdown", "engine.shutdown", {}),
    ],
}

MIXER_METHODS = ("channel.read_all", "channel.set_delay", "channel.set_speaker_type",
                 "channel.solo", "master.set_mute", "source.set_low", "source.set_high",
                 "link.set", "delay.set_unit")


def check(script: str, step: str, result: dict[str, Any]) -> None:
    """Extra assertions of the mixer script (raise on failure)."""
    if script == "dialogs":
        if step == "channel.read":
            if len(result["routing"]["row_hex"]) != 58:
                raise AssertionError("channel.read must carry the routing row")
        elif step == "preset.export":
            if result["bytes"] != 2387:
                raise AssertionError("export must write 2387 bytes")
        elif step == "preset.import":
            if result["sent"] is not False or result["packet_count"] < 300:
                raise AssertionError("import dry run must send nothing and count packets")
        elif step not in ("hello", "connect", "shutdown"):
            if result.get("sent") is not False or len(result.get("packet_hex", "")) != 512:
                raise AssertionError("dry run must send nothing and return a 256-byte packet")
        return
    if script != "mixer":
        return
    if step == "hello":
        missing = [m for m in MIXER_METHODS if m not in result["methods"]]
        if missing:
            raise AssertionError(f"engine.hello lacks {missing}")
    elif step == "channel.read_all":
        if [c["ch"] for c in result["channels"]] != list(range(1, 11)):
            raise AssertionError("read_all must return CH1..CH10")
    elif step != "connect" and step != "shutdown":
        if result.get("sent") is not False or len(result.get("packet_hex", "")) != 512:
            raise AssertionError("dry run must send nothing and return a 256-byte packet")
        if step == "channel.solo" and len(result.get("packets_hex", [])) != 9:
            raise AssertionError("solo must return nine packets")


class Engine:
    def __init__(self, cmd: list[str]) -> None:
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1,
        )
        self.lines: Queue[str | None] = Queue()
        self.events: list[dict[str, Any]] = []
        self._next_id = 1
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def call(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        rid, self._next_id = self._next_id, self._next_id + 1
        assert self.proc.stdin is not None
        msg = {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}
        self.proc.stdin.write(json.dumps(msg, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()
        end = time.monotonic() + TIMEOUT_S
        while True:
            try:
                line = self.lines.get(timeout=max(0.01, end - time.monotonic()))
            except Empty:
                raise TimeoutError(f"no reply to {method} within {TIMEOUT_S} s") from None
            if line is None:
                raise EOFError("engine closed stdout")
            try:
                obj = json.loads(line)
            except ValueError:
                raise ValueError(f"engine wrote a non-JSON line: {line.strip()[:80]!r}") from None
            if obj.get("id") == rid:
                return dict(obj)
            if "id" not in obj:
                self.events.append(obj)

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def detail(step: str, result: dict[str, Any]) -> str:
    if step == "hello":
        return f"api_version={result['api_version']} engine={result['engine_version']}"
    if step == "connect":
        return f"{result['state']} firmware={result['firmware']}"
    if step == "channel.read":
        eq = result["eq"][11]
        return f"ch={result['ch']} band12 {eq['freq_hz']} Hz {eq['gain_db']} dB q={eq['q']}"
    if step == "channel.read_all":
        return f"{len(result['channels'])} channels"
    if step == "preset.export":
        return f"{result['bytes']} bytes"
    if step == "preset.import":
        return f"sent={result['sent']} packets={result['packet_count']}"
    if step in ("eq.set_band", "channel.set_mute") or "packet_hex" in result:
        return f"sent={result['sent']} {json.dumps(result['applied'], separators=(',', ':'))}"
    return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--transport", default="fake", choices=["usb", "hid", "fake"])
    ap.add_argument("--script", default="default", choices=sorted(SCRIPTS))
    ap.add_argument("--mixer", action="store_true", help="same as --script mixer")
    ap.add_argument("--dialogs", action="store_true", help="same as --script dialogs")
    ap.add_argument("--json-out")
    ap.add_argument("--engine", nargs=argparse.REMAINDER,
                    help="engine command line (default: python -m octapro.engine)")
    args = ap.parse_args(argv)
    if args.mixer:
        args.script = "mixer"
    if args.dialogs:
        args.script = "dialogs"
    tmp = tempfile.TemporaryDirectory()
    cmd = args.engine or [sys.executable, "-m", "octapro.engine"]

    report: list[dict[str, Any]] = []
    ok_all = True
    try:
        eng = Engine(cmd)
    except OSError as exc:
        print(f"FAIL start 0 ms {exc}")
        return 1
    try:
        for step, method, params in SCRIPTS[args.script]:
            if method == "device.connect":
                params = {"transport": args.transport}
            params = {k: v.replace("<TMP>", tmp.name) if isinstance(v, str) else v
                      for k, v in params.items()}
            t0 = time.monotonic()
            try:
                reply = eng.call(method, params)
                ms = (time.monotonic() - t0) * 1000
                if "error" in reply:
                    raise RuntimeError(json.dumps(reply["error"], separators=(",", ":")))
                check(args.script, step, reply["result"])
                info = detail(step, reply["result"])
                ok = True
            except Exception as exc:
                ms = (time.monotonic() - t0) * 1000
                info, ok = f"{type(exc).__name__}: {exc}", False
            print(f"{'ok' if ok else 'FAIL'} {step} {ms:.1f} ms {info}".rstrip(), flush=True)
            report.append({"step": step, "ok": ok, "ms": round(ms, 1), "detail": info})
            if not ok:
                ok_all = False
                break
    finally:
        eng.close()
        tmp.cleanup()
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"ok": ok_all, "transport": args.transport, "steps": report}, f, indent=2)
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
