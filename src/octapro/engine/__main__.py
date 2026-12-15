"""`python -m octapro.engine` / `octapro-engine`: the sidecar entry point."""

import argparse
import logging
import os
import sys
from pathlib import Path

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.transport.linksim import BleSimScan, LinkProfile


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="octapro-engine", description=__doc__)
    ap.add_argument("--log-level", choices=["debug", "info", "warning"], default="warning")
    ap.add_argument("--research-log", type=Path, default=None)
    ap.add_argument(
        "--link-sim", default=None, metavar="PROFILE",
        help="simulate a slow/lossy link (fake, hid and ble-sim only), e.g. "
             "latency_ms=3000,jitter_ms=500,drop=0.05,seed=7; also OCTAPRO_LINK_SIM",
    )
    ap.add_argument(
        "--ble-sim-scan", default=None, metavar="MODE",
        help="what the ble-sim scan/connect answer (VM and tests): list, crowded, others, "
             "empty, adapter_off, no_adapter, permission_denied, restricted, unavailable; "
             "optional ,prompt_ms=N; also OCTAPRO_BLE_SIM_SCAN",
    )
    args = ap.parse_args(argv)
    link_sim = None
    profile_text = args.link_sim
    if profile_text is None:
        profile_text = os.environ.get("OCTAPRO_LINK_SIM")
    if profile_text:
        try:
            link_sim = LinkProfile.parse(profile_text)
        except ValueError as exc:
            print(f"octapro-engine: invalid link simulation profile: {exc}", file=sys.stderr)
            return 2
    scan_text = args.ble_sim_scan
    if scan_text is None:
        scan_text = os.environ.get("OCTAPRO_BLE_SIM_SCAN")
    try:
        ble_sim_scan = BleSimScan.parse(scan_text or "")
    except ValueError as exc:
        print(f"octapro-engine: invalid --ble-sim-scan / OCTAPRO_BLE_SIM_SCAN: {exc}",
              file=sys.stderr)
        return 2

    # stdout carries nothing but protocol messages: UTF-8, "\n" line ends, logs to stderr.
    stdin, stdout = sys.stdin, sys.stdout
    stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    logging.basicConfig(
        stream=sys.stderr,
        level=args.log_level.upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )
    if args.research_log is not None:
        from octapro.logging import setup_logging

        setup_logging(log_file=args.research_log)
        logging.getLogger().setLevel(args.log_level.upper())

    writer = rpc.MessageWriter(stdout)
    engine = EngineCore(writer, link_sim=link_sim, ble_sim_scan=ble_sim_scan)
    log_path = os.environ.get("OCTAPRO_LINK_LOG")
    if log_path:  # VM scenarios: every link-log line (packets, events) also goes to this file
        engine.link_log.set_sink(log_path)
    try:
        rpc.serve(stdin, writer, engine)
    finally:
        engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
