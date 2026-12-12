"""`python -m octapro.engine` / `octapro-engine`: the sidecar entry point."""

import argparse
import logging
import sys
from pathlib import Path

from octapro.engine import rpc
from octapro.engine.methods import EngineCore


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="octapro-engine", description=__doc__)
    ap.add_argument("--log-level", choices=["debug", "info", "warning"], default="warning")
    ap.add_argument("--research-log", type=Path, default=None)
    args = ap.parse_args(argv)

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
    engine = EngineCore(writer)
    try:
        rpc.serve(stdin, writer, engine)
    finally:
        engine.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
