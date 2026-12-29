"""Helper loader exposing examples/demo-workspace/seed_demo.py as an importable module."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

_SEED_FILE = Path(__file__).resolve().parent / "demo-workspace" / "seed_demo.py"


def seed_demo_workspace(workspace: str | Path, *, reset_config: bool = False) -> dict[str, Any]:
    spec = importlib.util.spec_from_file_location("offer_pilot_seed_demo", _SEED_FILE)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load demo seeder: {_SEED_FILE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.seed_demo_workspace(workspace, reset_config=reset_config)
