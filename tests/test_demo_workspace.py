"""Unit tests for the 100% synthetic demo workspace generator."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from core.engine import OfferPilotEngine
from core.models import JD_STATUSES, MAIN_STATES
from examples.demo_loader import seed_demo_workspace


class DemoWorkspaceTests(unittest.TestCase):
    def test_seed_demo_covers_all_states_jd_statuses_and_proposals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "demo"
            summary = seed_demo_workspace(ws)
            self.assertEqual(summary["job_count"], 36)
            for state in MAIN_STATES:
                self.assertGreaterEqual(summary["states"].get(state, 0), 1, f"Missing state: {state}")
            for jd_st in JD_STATUSES:
                self.assertGreaterEqual(summary["jd_statuses"].get(jd_st, 0), 1, f"Missing jd_status: {jd_st}")
            self.assertGreaterEqual(summary["open_todos"], 4)
            self.assertGreaterEqual(summary["sync_pending_count"], 1)

            engine = OfferPilotEngine(ws)
            board = engine.list_board()
            high_risk = [t for t in board["todos"] if t["priority"] == "high" and t["target"] == "confirm"]
            self.assertGreaterEqual(len(high_risk), 2)
            self.assertTrue((ws / "resumes" / "master_resume_demo_v1.md").is_file())


if __name__ == "__main__":
    unittest.main()
