"""Read-only registry for the unmodified Agency Agents source catalog."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import yaml


class RegistryError(RuntimeError):
    """Raised when the source catalog cannot be loaded without ambiguity."""


@dataclass(frozen=True, slots=True)
class Agent:
    slug: str
    name: str
    description: str
    color: str
    division: str
    path: str
    prompt: str
    emoji: str | None = None
    vibe: str | None = None

    def to_dict(self, *, include_prompt: bool = False) -> dict[str, object]:
        result = asdict(self)
        if not include_prompt:
            result.pop("prompt", None)
        return result


def slugify(value: str) -> str:
    """Match the upstream script convention: lowercase alphanumeric words."""
    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def _read_frontmatter(path: Path) -> tuple[dict[str, object], str]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise RegistryError(f"{path}: missing YAML frontmatter opener")

    closing = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if closing is None:
        raise RegistryError(f"{path}: missing YAML frontmatter closer")

    try:
        metadata = yaml.safe_load("".join(lines[1:closing]))
    except yaml.YAMLError as exc:
        raise RegistryError(f"{path}: invalid YAML frontmatter: {exc}") from exc

    if not isinstance(metadata, dict):
        raise RegistryError(f"{path}: YAML frontmatter must be a mapping")

    required = ("name", "description", "color")
    missing = [key for key in required if not isinstance(metadata.get(key), str) or not metadata[key].strip()]
    if missing:
        raise RegistryError(f"{path}: missing or empty required fields: {', '.join(missing)}")

    return metadata, "".join(lines[closing + 1 :])


class AgentRegistry:
    """Immutable in-memory index of the original agent definitions.

    The registry does not edit agent files. All paths are resolved beneath the
    selected repository root and all agent IDs are derived from upstream
    frontmatter names, matching scripts/lib.sh's slugify convention.
    """

    def __init__(self, root: Path, agents: Iterable[Agent], divisions: dict[str, object]):
        self.root = root.resolve()
        self.divisions = dict(divisions)
        by_slug: dict[str, Agent] = {}
        for agent in agents:
            if agent.slug in by_slug:
                previous = by_slug[agent.slug]
                raise RegistryError(
                    f"duplicate agent slug '{agent.slug}': {previous.path} and {agent.path}"
                )
            by_slug[agent.slug] = agent
        self._agents = by_slug

    @classmethod
    def load(cls, root: str | Path, *, expected_count: int | None = None) -> "AgentRegistry":
        repo_root = Path(root).resolve()
        divisions_file = repo_root / "divisions.json"
        if not divisions_file.is_file():
            raise RegistryError(f"{repo_root} is not an Agency Agents root (divisions.json not found)")

        try:
            catalog = json.loads(divisions_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"cannot read {divisions_file}: {exc}") from exc

        divisions = catalog.get("divisions")
        if not isinstance(divisions, dict) or not divisions:
            raise RegistryError("divisions.json must contain a non-empty 'divisions' object")

        agents: list[Agent] = []
        for division in sorted(divisions):
            division_root = (repo_root / division).resolve()
            if repo_root not in division_root.parents or not division_root.is_dir():
                raise RegistryError(f"division directory is missing or escapes source root: {division}")

            for path in sorted(division_root.rglob("*.md")):
                if not path.is_file():
                    continue
                metadata, prompt = _read_frontmatter(path)
                name = str(metadata["name"]).strip()
                slug = slugify(name)
                if not slug:
                    raise RegistryError(f"{path}: agent name produces an empty slug")
                relative = path.relative_to(repo_root).as_posix()
                agents.append(
                    Agent(
                        slug=slug,
                        name=name,
                        description=str(metadata["description"]).strip(),
                        color=str(metadata["color"]).strip(),
                        division=division,
                        path=relative,
                        prompt=prompt,
                        emoji=metadata.get("emoji") if isinstance(metadata.get("emoji"), str) else None,
                        vibe=metadata.get("vibe") if isinstance(metadata.get("vibe"), str) else None,
                    )
                )

        registry = cls(repo_root, agents, divisions)
        if expected_count is not None and registry.count != expected_count:
            raise RegistryError(f"expected {expected_count} agents but found {registry.count}")
        return registry

    @property
    def count(self) -> int:
        return len(self._agents)

    @property
    def division_count(self) -> int:
        return len(self.divisions)

    def list_agents(self, division: str | None = None) -> list[Agent]:
        items = self._agents.values()
        if division is not None:
            if division not in self.divisions:
                raise RegistryError(f"unknown division: {division}")
            items = (agent for agent in items if agent.division == division)
        return sorted(items, key=lambda item: (item.division, item.name.casefold()))

    def get(self, slug: str) -> Agent:
        try:
            return self._agents[slugify(slug)]
        except KeyError as exc:
            raise RegistryError(f"unknown agent: {slug}") from exc

    def search(self, query: str, *, division: str | None = None, limit: int = 20) -> list[Agent]:
        if limit < 1 or limit > 100:
            raise RegistryError("limit must be between 1 and 100")
        terms = [part for part in re.split(r"\s+", query.casefold().strip()) if part]
        if not terms:
            return self.list_agents(division)[:limit]
        haystacked: list[tuple[int, Agent]] = []
        for agent in self.list_agents(division):
            haystack = " ".join((agent.name, agent.description, agent.division, agent.path, agent.vibe or "")).casefold()
            score = sum(3 if term in agent.name.casefold() else 1 for term in terms if term in haystack)
            if score:
                haystacked.append((score, agent))
        haystacked.sort(key=lambda pair: (-pair[0], pair[1].name.casefold()))
        return [agent for _, agent in haystacked[:limit]]

    def counts_by_division(self) -> dict[str, int]:
        return {
            division: sum(1 for agent in self._agents.values() if agent.division == division)
            for division in sorted(self.divisions)
        }

    def summary(self) -> dict[str, object]:
        return {
            "agent_count": self.count,
            "division_count": self.division_count,
            "counts_by_division": self.counts_by_division(),
        }
