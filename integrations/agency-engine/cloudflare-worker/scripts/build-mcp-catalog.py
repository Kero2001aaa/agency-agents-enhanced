#!/usr/bin/env python3
"""Build the static Worker catalog from the original read-only Agent Registry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
WORKER_SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(ROOT / "integrations" / "agency-engine"))
from agency_engine.registry import AgentRegistry  # noqa: E402


def main() -> int:
    registry = AgentRegistry.load(ROOT, expected_count=283)
    agents = [agent.to_dict(include_prompt=True) for agent in registry.list_agents()]
    payload = {
        "source_repository": "https://github.com/msitarzewski/agency-agents",
        "source_commit": "8ae6164602c95ca78828b148b9052460ee426885",
        "divisions": registry.divisions,
        "agents": agents,
    }
    WORKER_SRC.mkdir(parents=True, exist_ok=True)
    path = WORKER_SRC / "catalog.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Generated {path.relative_to(ROOT)} with {len(agents)} agents")
    print(f"Catalog size: {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
