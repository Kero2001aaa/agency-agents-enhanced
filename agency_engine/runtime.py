"""Bounded multi-agent orchestration primitives.

The runtime deliberately separates orchestration from model inference. A caller
must inject an adapter; the included deterministic adapter is for offline tests
and demos only. No network or paid provider is contacted by default.
"""

from __future__ import annotations

import concurrent.futures
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Callable, Mapping, Protocol, Sequence

from .registry import Agent, AgentRegistry, RegistryError


class RunError(RuntimeError):
    """Raised for invalid or unsuccessful orchestration runs."""


class RunStatus(StrEnum):
    ACCEPTED = "accepted"
    RUNNING = "running"
    REVIEWING = "reviewing"
    REVISING = "revising"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class AgentResponse:
    output: str
    decision: str = "accept"
    findings: tuple[str, ...] = ()
    confidence: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.output, str) or not self.output.strip():
            raise ValueError("AgentResponse.output must be non-empty text")
        if self.decision not in {"accept", "revise", "reject"}:
            raise ValueError("decision must be accept, revise, or reject")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class AgentInvocation:
    run_id: str
    stage: str
    iteration: int
    agent: Agent
    task: str
    original_request: str
    context: Mapping[str, Any]


class ModelAdapter(Protocol):
    """Implement this interface to connect a real model provider."""

    def invoke(self, invocation: AgentInvocation) -> AgentResponse:
        ...


@dataclass(frozen=True, slots=True)
class RunPolicy:
    max_parallel: int = 5
    max_workers: int = 12
    max_reviewers: int = 8
    max_review_cycles: int = 1
    max_model_calls: int = 40
    require_review: bool = True
    fail_on_reject: bool = True

    def __post_init__(self) -> None:
        if not 1 <= self.max_parallel <= 20:
            raise ValueError("max_parallel must be between 1 and 20")
        if not 1 <= self.max_workers <= 40:
            raise ValueError("max_workers must be between 1 and 40")
        if not 1 <= self.max_reviewers <= 12:
            raise ValueError("max_reviewers must be between 1 and 12")
        if not 0 <= self.max_review_cycles <= 3:
            raise ValueError("max_review_cycles must be between 0 and 3")
        if not 1 <= self.max_model_calls <= 100:
            raise ValueError("max_model_calls must be between 1 and 100")


@dataclass(frozen=True, slots=True)
class RunEvent:
    sequence: int
    timestamp: str
    run_id: str
    event_type: str
    stage: str
    agent_slug: str | None
    iteration: int
    message: str
    data: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AgentOutput:
    agent_slug: str
    agent_name: str
    stage: str
    iteration: int
    response: AgentResponse
    elapsed_seconds: float


@dataclass(frozen=True, slots=True)
class RunReport:
    run_id: str
    status: RunStatus
    request: str
    workers: tuple[AgentOutput, ...]
    reviews: tuple[AgentOutput, ...]
    revisions: tuple[AgentOutput, ...]
    synthesis: AgentOutput | None
    events: tuple[RunEvent, ...]
    started_at: str
    finished_at: str
    model_calls: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        def output(item: AgentOutput | None) -> dict[str, Any] | None:
            if item is None:
                return None
            return {
                "agent_slug": item.agent_slug,
                "agent_name": item.agent_name,
                "stage": item.stage,
                "iteration": item.iteration,
                "response": {
                    "output": item.response.output,
                    "decision": item.response.decision,
                    "findings": list(item.response.findings),
                    "confidence": item.response.confidence,
                    "metadata": dict(item.response.metadata),
                },
                "elapsed_seconds": item.elapsed_seconds,
            }

        return {
            "run_id": self.run_id,
            "status": self.status.value,
            "request": self.request,
            "workers": [output(x) for x in self.workers],
            "reviews": [output(x) for x in self.reviews],
            "revisions": [output(x) for x in self.revisions],
            "synthesis": output(self.synthesis),
            "events": [
                {
                    "sequence": e.sequence,
                    "timestamp": e.timestamp,
                    "event_type": e.event_type,
                    "stage": e.stage,
                    "agent_slug": e.agent_slug,
                    "iteration": e.iteration,
                    "message": e.message,
                    "data": dict(e.data),
                }
                for e in self.events
            ],
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "model_calls": self.model_calls,
            "error": self.error,
        }


class EventSink(Protocol):
    def append(self, event: RunEvent) -> None:
        ...


class MemoryEventSink:
    def __init__(self) -> None:
        self._events: list[RunEvent] = []
        self._lock = threading.Lock()

    def append(self, event: RunEvent) -> None:
        with self._lock:
            self._events.append(event)

    def events(self) -> tuple[RunEvent, ...]:
        with self._lock:
            return tuple(self._events)


class OfflineDemoAdapter:
    """Deterministic adapter for tests; it does not call an LLM."""

    def invoke(self, invocation: AgentInvocation) -> AgentResponse:
        if invocation.stage == "review":
            reviewed = len(invocation.context.get("worker_outputs", {}))
            return AgentResponse(
                output=f"Offline review by {invocation.agent.name}: inspected {reviewed} worker output(s).",
                decision="accept",
                findings=(),
                confidence=0.5,
                metadata={"offline_demo": True},
            )
        if invocation.stage == "synthesis":
            return AgentResponse(
                output=(
                    "Offline demonstration only. No real model inference occurred.\n\n"
                    f"Request: {invocation.original_request}\n"
                    f"Worker outputs available: {len(invocation.context.get('worker_outputs', {}))}"
                ),
                metadata={"offline_demo": True},
            )
        return AgentResponse(
            output=(
                f"Offline demonstration output from {invocation.agent.name}.\n"
                "This is a test stub, not an AI-generated implementation.\n"
                f"Assigned task: {invocation.task}"
            ),
            metadata={"offline_demo": True},
        )


class AgentOrchestrator:
    """Run specialist work in parallel, collect reviews, and synthesize results."""

    def __init__(
        self,
        registry: AgentRegistry,
        adapter: ModelAdapter,
        *,
        policy: RunPolicy | None = None,
        event_sink: EventSink | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.registry = registry
        self.adapter = adapter
        self.policy = policy or RunPolicy()
        self.event_sink = event_sink or MemoryEventSink()
        self.clock = clock

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def run(
        self,
        request: str,
        worker_slugs: Sequence[str],
        *,
        reviewer_slugs: Sequence[str] = (),
        director_slug: str | None = None,
        task_by_agent: Mapping[str, str] | None = None,
        shared_context: Mapping[str, Any] | None = None,
        run_id: str | None = None,
    ) -> RunReport:
        if not isinstance(request, str) or not request.strip():
            raise RunError("request must be non-empty text")
        if not worker_slugs:
            raise RunError("at least one worker agent is required")
        if len(worker_slugs) > self.policy.max_workers:
            raise RunError(f"worker count exceeds policy maximum ({self.policy.max_workers})")
        if len(set(worker_slugs)) != len(worker_slugs):
            raise RunError("worker_slugs contains duplicates")
        if len(set(reviewer_slugs)) != len(reviewer_slugs):
            raise RunError("reviewer_slugs contains duplicates")
        if set(worker_slugs) & set(reviewer_slugs):
            raise RunError("an agent cannot be both worker and reviewer in the same run")
        if len(reviewer_slugs) > self.policy.max_reviewers:
            raise RunError(f"reviewer count exceeds policy maximum ({self.policy.max_reviewers})")
        if self.policy.require_review and not reviewer_slugs:
            raise RunError("at least one reviewer is required by policy")
        projected_calls = (
            len(worker_slugs) * (1 + self.policy.max_review_cycles)
            + len(reviewer_slugs) * (1 + self.policy.max_review_cycles)
            + 1
        )
        if projected_calls > self.policy.max_model_calls:
            raise RunError(
                f"run may require up to {projected_calls} model calls; policy maximum is "
                f"{self.policy.max_model_calls}"
            )

        try:
            workers = [self.registry.get(slug) for slug in worker_slugs]
            reviewers = [self.registry.get(slug) for slug in reviewer_slugs]
            director = self.registry.get(director_slug) if director_slug else workers[0]
        except RegistryError as exc:
            raise RunError(str(exc)) from exc

        identifier = run_id or str(uuid.uuid4())
        started_at = self._now()
        event_log: list[RunEvent] = []
        event_lock = threading.Lock()
        base_context = dict(shared_context or {})
        worker_outputs: dict[str, AgentOutput] = {}
        review_outputs: list[AgentOutput] = []
        revision_outputs: list[AgentOutput] = []
        synthesis: AgentOutput | None = None
        status = RunStatus.RUNNING
        error: str | None = None
        sequence = 0
        model_calls = 0
        call_lock = threading.Lock()

        def emit(event_type: str, stage: str, message: str, *, agent: Agent | None = None,
                 iteration: int = 0, data: Mapping[str, Any] | None = None) -> None:
            nonlocal sequence
            with event_lock:
                sequence += 1
                item = RunEvent(
                    sequence=sequence,
                    timestamp=self._now(),
                    run_id=identifier,
                    event_type=event_type,
                    stage=stage,
                    agent_slug=agent.slug if agent else None,
                    iteration=iteration,
                    message=message,
                    data=dict(data or {}),
                )
                event_log.append(item)
                self.event_sink.append(item)

        def invoke(agent: Agent, stage: str, task: str, iteration: int,
                   context: Mapping[str, Any]) -> AgentOutput:
            nonlocal model_calls
            with call_lock:
                model_calls += 1
                call_number = model_calls
            if call_number > self.policy.max_model_calls:
                raise RunError("model-call budget exceeded; refusing additional provider calls")
            started = self.clock()
            emit("agent_started", stage, f"{agent.name} started {stage}", agent=agent, iteration=iteration,
                 data={"model_call": call_number, "model_call_limit": self.policy.max_model_calls})
            invocation = AgentInvocation(
                run_id=identifier,
                stage=stage,
                iteration=iteration,
                agent=agent,
                task=task,
                original_request=request,
                context=MappingProxyType(dict(context)),
            )
            response = self.adapter.invoke(invocation)
            if not isinstance(response, AgentResponse):
                raise RunError(f"adapter returned an invalid response for {agent.slug}")
            elapsed = max(0.0, self.clock() - started)
            output = AgentOutput(agent.slug, agent.name, stage, iteration, response, elapsed)
            emit("agent_completed", stage, f"{agent.name} completed {stage}", agent=agent,
                 iteration=iteration, data={"decision": response.decision, "elapsed_seconds": elapsed})
            return output

        def parallel(stage: str, agents: Sequence[Agent], task_fn: Callable[[Agent], str], iteration: int,
                     context_fn: Callable[[], Mapping[str, Any]]) -> list[AgentOutput]:
            if not agents:
                return []
            results: dict[str, AgentOutput] = {}
            failures: list[tuple[str, BaseException]] = []
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(self.policy.max_parallel, len(agents)),
                thread_name_prefix=f"agency-{stage}",
            ) as pool:
                future_map = {
                    pool.submit(invoke, agent, stage, task_fn(agent), iteration, context_fn()): agent
                    for agent in agents
                }
                for future in concurrent.futures.as_completed(future_map):
                    agent = future_map[future]
                    try:
                        results[agent.slug] = future.result()
                    except Exception as exc:
                        failures.append((agent.slug, exc))
            if failures:
                summary = "; ".join(f"{slug}: {exc}" for slug, exc in failures)
                raise RunError(f"{stage} stage failed: {summary}")
            return [results[agent.slug] for agent in agents]

        def context_snapshot() -> dict[str, Any]:
            return {
                **base_context,
                "worker_outputs": {
                    slug: output.response.output for slug, output in worker_outputs.items()
                },
                "review_outputs": [output.response.output for output in review_outputs],
                "revision_outputs": [output.response.output for output in revision_outputs],
            }

        create_run = getattr(self.event_sink, "create_run", None)
        if callable(create_run):
            create_run(identifier, request, started_at)
        emit("run_started", "director", "Agency Director accepted the request", agent=director,
             data={"workers": list(worker_slugs), "reviewers": list(reviewer_slugs)})
        try:
            tasks = task_by_agent or {}
            initial = parallel(
                "worker", workers,
                lambda agent: tasks.get(agent.slug, request),
                0,
                context_snapshot,
            )
            worker_outputs.update({item.agent_slug: item for item in initial})

            accepted = not self.policy.require_review
            for cycle in range(self.policy.max_review_cycles + 1):
                if not reviewers:
                    accepted = True
                    break
                status = RunStatus.REVIEWING
                emit("review_started", "review", f"Review cycle {cycle + 1} started", iteration=cycle + 1)
                review_context = context_snapshot()
                current_reviews = parallel(
                    "review", reviewers,
                    lambda agent: (
                        "Independently review the original request and all worker outputs. "
                        "Identify concrete defects, risks, missing evidence and proposed corrections. "
                        "Return decision=accept only when the work is adequate; otherwise decision=revise."
                    ),
                    cycle + 1,
                    lambda: review_context,
                )
                review_outputs.extend(current_reviews)
                rejected = [x for x in current_reviews if x.response.decision in {"revise", "reject"}]
                if not rejected:
                    accepted = True
                    break
                if cycle >= self.policy.max_review_cycles:
                    accepted = False
                    break
                status = RunStatus.REVISING
                feedback = "\n\n".join(
                    f"Reviewer {x.agent_name} ({x.response.decision}):\n{x.response.output}\nFindings: "
                    + "; ".join(x.response.findings)
                    for x in rejected
                )
                emit("revision_started", "revision", "Workers are revising based on reviewer feedback",
                     iteration=cycle + 1, data={"reviewers": [x.agent_slug for x in rejected]})
                revision_context = context_snapshot() | {"review_feedback": feedback}
                revised = parallel(
                    "revision", workers,
                    lambda agent: f"Revise your prior output for this request. Address this review feedback:\n{feedback}",
                    cycle + 1,
                    lambda: revision_context,
                )
                revision_outputs.extend(revised)
                worker_outputs.update({item.agent_slug: item for item in revised})

            if not accepted and self.policy.fail_on_reject:
                raise RunError("reviewers did not accept the deliverables within the configured review-cycle limit")

            status = RunStatus.RUNNING
            final_context = context_snapshot() | {"review_accepted": accepted}
            synthesis = invoke(
                director,
                "synthesis",
                "Synthesize the worker outputs and independent reviews into one coherent deliverable. "
                "Separate verified facts, assumptions, unresolved issues, and recommended next actions.",
                0,
                final_context,
            )
            status = RunStatus.COMPLETED
            emit("run_completed", "director", "Agency Director completed synthesis", agent=director,
                 data={"review_accepted": accepted})
        except Exception as exc:
            status = RunStatus.FAILED
            error = str(exc)
            emit("run_failed", "director", error, agent=director)

        return RunReport(
            run_id=identifier,
            status=status,
            request=request,
            workers=tuple(worker_outputs[x.slug] for x in workers if x.slug in worker_outputs),
            reviews=tuple(review_outputs),
            revisions=tuple(revision_outputs),
            synthesis=synthesis,
            events=tuple(event_log),
            started_at=started_at,
            finished_at=self._now(),
            model_calls=model_calls,
            error=error,
        )
