"""Allow invoking the CLI via `python -m core`."""
from __future__ import annotations

from core.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
