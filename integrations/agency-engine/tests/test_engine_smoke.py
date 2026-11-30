from __future__ import annotations
import tempfile
import unittest
from pathlib import Path

from agency_engine.registry import AgentRegistry
from agency_engine.runtime import AgentOrchestrator, OfflineDemoAdapter, RunPolicy, RunStatus
from agency_engine.store import SQLiteRunStore

ROOT = Path(__file__).resolve().parents[1]

class EngineSmokeTests(unittest.TestCase):
    def test_registry_indexes_pinned_roster(self):
        registry = AgentRegistry.load(ROOT, expected_count=283)
        self.assertEqual(registry.division_count, 18)
        self.assertEqual(registry.get("frontend-developer").division, "engineering")

    def test_parallel_team_review_and_synthesis(self):
        registry = AgentRegistry.load(ROOT, expected_count=283)
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteRunStore(Path(directory) / "run.sqlite3")
            try:
                engine = AgentOrchestrator(
                    registry, OfflineDemoAdapter(),
                    policy=RunPolicy(max_parallel=3, max_review_cycles=1, max_model_calls=10),
                    event_sink=store,
                )
                report = engine.run(
                    "Review a sample API design",
                    ["backend-architect", "software-architect"],
                    reviewer_slugs=["code-reviewer", "reality-checker"],
                    director_slug="chief-of-staff",
                )
                self.assertEqual(report.status, RunStatus.COMPLETED)
                self.assertEqual(len(report.workers), 2)
                self.assertEqual(len(report.reviews), 2)
                self.assertIsNotNone(report.synthesis)
                self.assertEqual(report.model_calls, 5)
                self.assertEqual(store.get_run(report.run_id)["status"], "completed")
                self.assertGreaterEqual(len(store.list_events(report.run_id)), 1)
            finally:
                store.close()

if __name__ == "__main__":
    unittest.main()
