"""PyInstaller entry point of `octapro-engine` (same as `python -m octapro.engine`)."""

import sys

from octapro.engine.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
