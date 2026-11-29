# Agency Agents Enhanced

This repository is being assembled as a **Full Clone + Enhanced Engine** of [msitarzewski/agency-agents](https://github.com/msitarzewski/agency-agents).

## Source import

The upstream source is pinned to:

- Repository: https://github.com/msitarzewski/agency-agents
- Commit: `8ae6164602c95ca78828b148b9052460ee426885`
- License: MIT (upstream license is retained in the imported source)

The workflow `.github/workflows/import-agency-agents.yml` imports the exact upstream snapshot. It is a manual workflow so no code is copied or overwritten without an explicit run.

## Enhanced Engine

The orchestration engine will be added separately from the upstream agent definitions. Original agent prompts, categories, conversion scripts, and integration files are not to be rewritten as part of the engine.

## Status

- [x] Phase 0: upstream source audit
- [ ] Phase 1: exact upstream import and integrity checks
- [ ] Phase 2+: enhanced engine implementation and tests

The runtime will use an offline/mock adapter by default. Real model inference requires an explicitly configured provider; no paid fallback is enabled by default.
