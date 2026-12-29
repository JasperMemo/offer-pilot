#!/usr/bin/env python3
"""Windowless portable launcher entrypoint for PyInstaller --onedir releases.

Double-click to start OfferPilot locally on 127.0.0.1 (auto-selecting a free
port if 19626 is busy) and open the default browser straight into the 3-step
onboarding wizard or existing workspace.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.server import run_server  # noqa: E402


def _pick_port(preferred: int = 19626) -> int:
    for candidate in (preferred, preferred + 1, preferred + 2, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OfferPilot portable launcher")
    parser.add_argument("--workspace", default=None, help="Optional workspace directory")
    parser.add_argument("--port", type=int, default=19626, help="Preferred loopback port")
    parser.add_argument("--no-browser", action="store_true", help="Do not launch browser")
    args = parser.parse_args(argv)

    ws = Path(args.workspace).expanduser().resolve() if args.workspace else None
    port = _pick_port(args.port)
    bundle_root = getattr(sys, "_MEIPASS", None)
    static_dir = (Path(bundle_root) / "dashboard" / "static") if bundle_root else None
    return run_server(ws, port=port, static_dir=static_dir, open_browser=not args.no_browser)


if __name__ == "__main__":
    raise SystemExit(main())
