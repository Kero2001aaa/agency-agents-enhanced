"""CLI for inspecting and running the Agency Agents enhanced engine."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .providers import OpenAICompatibleAdapter, ProviderConfig, ProviderConfigurationError
from .registry import AgentRegistry, RegistryError
from .runtime import AgentOrchestrator, OfflineDemoAdapter, RunPolicy, RunStatus
from .store import SQLiteRunStore


def _default_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "divisions.json").is_file():
            return parent
    return Path.cwd()


def _print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agency-engine", description="Query and run the Agency Agents team")
    parser.add_argument("--root", type=Path, default=_default_root(), help="repository root (default: auto-detect)")
    sub = parser.add_subparsers(dest="command", required=True)

    registry = sub.add_parser("registry", help="query the read-only source registry")
    reg_sub = registry.add_subparsers(dest="action", required=True)
    p_summary = reg_sub.add_parser("summary", help="show total agents and counts by division")
    p_summary.add_argument("--json", action="store_true")
    p_list = reg_sub.add_parser("list", help="list agents")
    p_list.add_argument("--division")
    p_list.add_argument("--limit", type=int, default=100)
    p_list.add_argument("--json", action="store_true")
    p_show = reg_sub.add_parser("show", help="show one agent")
    p_show.add_argument("slug")
    p_show.add_argument("--include-prompt", action="store_true")
    p_search = reg_sub.add_parser("search", help="search agent metadata")
    p_search.add_argument("query")
    p_search.add_argument("--division")
    p_search.add_argument("--limit", type=int, default=20)
    p_search.add_argument("--json", action="store_true")

    run = sub.add_parser("run", help="run a multi-agent team with review and synthesis")
    run.add_argument("--request", required=True, help="the original project request")
    run.add_argument("--worker", action="append", required=True, help="worker agent slug (repeatable)")
    run.add_argument("--reviewer", action="append", required=True, help="independent reviewer slug (repeatable)")
    run.add_argument("--director", help="director agent slug; defaults to first worker")
    run.add_argument("--max-parallel", type=int, default=5)
    run.add_argument("--review-cycles", type=int, default=1)
    run.add_argument("--max-model-calls", type=int, default=40)
    run.add_argument("--database", type=Path, default=Path(".cache/agency-engine/run-state.sqlite3"))
    run.add_argument("--offline", action="store_true", help="use deterministic test adapter; no model inference")

    args = parser.parse_args(argv)
    try:
        loaded = AgentRegistry.load(args.root)
        if args.command == "registry":
            if args.action == "summary":
                result = loaded.summary()
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else "\n".join(
                    [f"Agents: {result['agent_count']}", f"Divisions: {result['division_count']}"]
                    + [f"  {name}: {count}" for name, count in result["counts_by_division"].items()]
                ))
            elif args.action == "list":
                if args.limit < 1:
                    raise RegistryError("limit must be at least 1")
                agents = loaded.list_agents(args.division)[: min(args.limit, 1000)]
                if args.json:
                    _print_json([agent.to_dict() for agent in agents])
                else:
                    for agent in agents:
                        print(f"{agent.slug:42} {agent.division:20} {agent.name}")
            elif args.action == "show":
                _print_json(loaded.get(args.slug).to_dict(include_prompt=args.include_prompt))
            elif args.action == "search":
                agents = loaded.search(args.query, division=args.division, limit=args.limit)
                if args.json:
                    _print_json([agent.to_dict() for agent in agents])
                else:
                    for agent in agents:
                        print(f"{agent.slug:42} {agent.division:20} {agent.name}")
            return 0

        if args.command == "run":
            if args.offline:
                adapter = OfflineDemoAdapter()
            else:
                adapter = OpenAICompatibleAdapter(ProviderConfig.from_env())
            args.database.parent.mkdir(parents=True, exist_ok=True)
            store = SQLiteRunStore(args.database)
            try:
                engine = AgentOrchestrator(
                    loaded,
                    adapter,
                    policy=RunPolicy(
                        max_parallel=args.max_parallel,
                        max_review_cycles=args.review_cycles,
                        max_model_calls=args.max_model_calls,
                        require_review=True,
                    ),
                    event_sink=store,
                )
                report = engine.run(
                    args.request,
                    args.worker,
                    reviewer_slugs=args.reviewer,
                    director_slug=args.director,
                )
                _print_json(report.to_dict())
                return 0 if report.status == RunStatus.COMPLETED else 1
            finally:
                store.close()
        return 2
    except (RegistryError, ProviderConfigurationError, ValueError) as exc:
        print(f"agency-engine: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
