#!/usr/bin/env python3
"""One-command synthetic demo launcher for OfferPilot (zero dependencies)."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.server import run_server  # noqa: E402
from examples.demo_loader import seed_demo_workspace  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch OfferPilot with a 100% synthetic demo workspace.")
    parser.add_argument("--workspace", default=None, help="External directory for demo data (defaults to temp dir).")
    parser.add_argument("--port", type=int, default=19626, help="Loopback port (127.0.0.1 only).")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the default browser automatically.")
    parser.add_argument("--seed-only", action="store_true", help="Generate demo workspace and exit without serving.")
    args = parser.parse_args(argv)

    ephemeral = args.workspace is None
    ws = Path(tempfile.mkdtemp(prefix="offer-pilot-demo-")) if ephemeral else Path(args.workspace).expanduser().resolve()
    try:
        summary = seed_demo_workspace(ws, reset_config=ephemeral)
        print(
            f"[offer-pilot demo] Seeded {summary['job_count']} synthetic jobs "
            f"(todos={summary['open_todos']}, sync_pending={summary['sync_pending_count']}) -> {summary['workspace']}",
            flush=True,
        )
        if args.seed_only:
            return 0
        return run_server(ws, port=args.port, open_browser=not args.no_browser)
    finally:
        if ephemeral and not args.seed_only:
            shutil.rmtree(ws, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
