from __future__ import annotations

import threading
import time
import unittest

from agency_engine.registry import AgentRegistry
from agency_engine.runtime import (
    AgentInvocation,
    AgentOrchestrator,
    AgentResponse,
    RunError,
    RunPolicy,
    RunStatus,
)

ROOT = __import__("pathlib").Path(__file__).resolve().parents[3]


class ScriptedAdapter:
    def __init__(self, *, revise_once: bool = False, reject: bool = False, fail: bool = False):
        self.revise_once = revise_once
        self.reject = reject
        self.fail = fail
        self.calls: list[AgentInvocation] = []
        self.review_calls = 0
        self.lock = threading.Lock()

    def invoke(self, invocation: AgentInvocation) -> AgentResponse:
        with self.lock:
            self.calls.append(invocation)
            if invocation.stage == "review":
                self.review_calls += 1
                review_call = self.review_calls
            else:
                review_call = 0
        if self.fail and invocation.stage == "worker":
            raise RuntimeError("simulated provider outage")
        if invocation.stage == "review":
            if self.reject:
                return AgentResponse("Blocking review", decision="reject", findings=("missing evidence",))
            if self.revise_once and review_call == 1:
                return AgentResponse("Needs correction", decision="revise", findings=("fix the API contract",))
            return AgentResponse("Accepted after review", decision="accept")
        if invocation.stage == "revision":
            self.revision_context = dict(invocation.context)
            return AgentResponse("Revised deliverable", decision="accept")
        if invocation.stage == "synthesis":
            return AgentResponse("Director synthesis", decision="accept")
        return AgentResponse("Initial deliverable", decision="accept")


class ConcurrencyAdapter:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = 0
        self.peak = 0
        self.worker_invocations = 0
        self.first_two = threading.Barrier(2, timeout=3)

    def invoke(self, invocation: AgentInvocation) -> AgentResponse:
        if invocation.stage == "worker":
            with self.lock:
                self.active += 1
                self.worker_invocations += 1
                ordinal = self.worker_invocations
                self.peak = max(self.peak, self.active)
            try:
                # Synchronize only the first pair; subsequent tasks use the
                # next available executor slot without waiting at the barrier.
                if ordinal <= 2:
                    self.first_two.wait()
                time.sleep(0.02)
            finally:
                with self.lock:
                    self.active -= 1
        return AgentResponse(f"{invocation.stage}:{invocation.agent.slug}")


class RuntimeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = AgentRegistry.load(ROOT, expected_count=283)

    def make_engine(self, adapter, *, cycles=1, calls=20, parallel=3):
        return AgentOrchestrator(
            self.registry,
            adapter,
            policy=RunPolicy(
                max_parallel=parallel,
                max_review_cycles=cycles,
                max_model_calls=calls,
                require_review=True,
            ),
        )

    def test_review_revision_second_review_and_director_synthesis(self):
        adapter = ScriptedAdapter(revise_once=True)
        report = self.make_engine(adapter).run(
            "Design a stable API",
            ["backend-architect"],
            reviewer_slugs=["code-reviewer"],
            director_slug="chief-of-staff",
        )
        self.assertEqual(report.status, RunStatus.COMPLETED)
        self.assertEqual(report.model_calls, 5)
        self.assertEqual(len(report.revisions), 1)
        self.assertEqual(report.workers[0].response.output, "Revised deliverable")
        self.assertIn("review_feedback", adapter.revision_context)
        self.assertEqual(report.synthesis.response.output, "Director synthesis")
        self.assertEqual([event.sequence for event in report.events], list(range(1, len(report.events) + 1)))

    def test_review_rejection_fails_closed_without_synthesis(self):
        adapter = ScriptedAdapter(reject=True)
        report = self.make_engine(adapter, cycles=0).run(
            "Audit a design",
            ["backend-architect"],
            reviewer_slugs=["code-reviewer"],
            director_slug="chief-of-staff",
        )
        self.assertEqual(report.status, RunStatus.FAILED)
        self.assertIsNone(report.synthesis)
        self.assertIn("did not accept", report.error)

    def test_adapter_failure_is_recorded_as_failed_run(self):
        report = self.make_engine(ScriptedAdapter(fail=True)).run(
            "Build a test plan",
            ["backend-architect"],
            reviewer_slugs=["code-reviewer"],
            director_slug="chief-of-staff",
        )
        self.assertEqual(report.status, RunStatus.FAILED)
        self.assertIn("simulated provider outage", report.error)
        self.assertEqual(report.events[-1].event_type, "run_failed")

    def test_team_calls_are_parallel_and_obey_parallel_ceiling(self):
        adapter = ConcurrencyAdapter()
        report = self.make_engine(adapter, cycles=0, calls=10, parallel=2).run(
            "Compare implementation paths",
            ["backend-architect", "frontend-developer", "software-architect"],
            reviewer_slugs=["code-reviewer"],
            director_slug="chief-of-staff",
        )
        self.assertEqual(report.status, RunStatus.COMPLETED)
        self.assertGreaterEqual(adapter.peak, 2)
        self.assertLessEqual(adapter.peak, 2)

    def test_call_budget_is_rejected_before_any_provider_call(self):
        adapter = ScriptedAdapter()
        engine = self.make_engine(adapter, cycles=1, calls=4)
        with self.assertRaisesRegex(RunError, "may require up to"):
            engine.run(
                "Over-budget run",
                ["backend-architect"],
                reviewer_slugs=["code-reviewer"],
                director_slug="chief-of-staff",
            )
        self.assertEqual(adapter.calls, [])

    def test_invalid_team_combinations_are_rejected_before_execution(self):
        adapter = ScriptedAdapter()
        engine = self.make_engine(adapter)
        with self.assertRaisesRegex(RunError, "cannot be both"):
            engine.run(
                "Invalid team",
                ["backend-architect"],
                reviewer_slugs=["backend-architect"],
            )
        with self.assertRaisesRegex(RunError, "non-empty"):
            engine.run("  ", ["backend-architect"], reviewer_slugs=["code-reviewer"])
        self.assertEqual(adapter.calls, [])


if __name__ == "__main__":
    unittest.main()
