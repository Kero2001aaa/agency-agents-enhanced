# Agency Agents Enhanced — Build and Acceptance Status

Date: 2026-11-30 (acceptance status checked against GitHub Actions run 46360548662)

## Source pin

- Upstream: `https://github.com/msitarzewski/agency-agents`
- Pinned commit: `8ae6164602c95ca78828b148b9052460ee426885`
- Original source files: 384
- Original source bytes: 4,919,006
- Agent Markdown files: 283
- Divisions: 18
- Tool integrations: 17
- Runbooks: 4 (64 agent references)
- License: MIT; original `LICENSE` retained.

`source-integrity.sha256` records SHA-256 and byte size for all upstream files.

## Completed locally and verified

### Phase 0 — Source audit: PASS
Pinned and audited the upstream source, division index, tool catalog, runbooks, scripts, integration docs, CI workflows, and license.

### Phase 1 — Exact clone: PASS
- Verified the supplied archive and checked path safety.
- Verified all 384 source files against the SHA-256 manifest.
- Compared the upstream Git tree with the destination GitHub repository: all 384 upstream blob SHAs match; no upstream file was missing or changed.
- GitHub also contains `SOURCE_PINNED.json`, `source-integrity.sha256`, and an importer workflow. The six original upstream CI workflows were restored separately because the GitHub Actions token could not push workflow files.

### Phase 2 — Agent registry: PASS
`AgentRegistry` indexes all 283 agent definitions across 18 divisions and preserves the original prompt text read-only.

### Phase 3 — Local orchestration core: PASS (offline/mock acceptance)
`AgentOrchestrator` runs bounded parallel workers, independent reviewers, a bounded revision cycle, and Director synthesis. Events are ordered and can be persisted in SQLite. The smoke test used the deterministic offline adapter; this is not real model inference.

### Tests completed
- Python unit tests: 13 passed (2 smoke + 6 runtime contract + 5 provider contract tests) on commit `877f78e0f4ca23fe0daf3716aae0441a9aebeeda`.
- Cloudflare policy tests: 6 passed, including the 50-query D1 safety ceiling.
- Official TypeScript type-check against installed npm packages: PASS in GitHub Actions.
- Source integrity: 384 files and 4,919,006 bytes verified.
- Registry: 283 agents in 18 divisions.
- Offline smoke: 2 workers, 2 reviewers, 1 Director synthesis, 5 mock calls.
- Selected upstream division/runbook/tool consistency, shell syntax, Hermes rewrite, and convert/install failure-path tests passed.

Some longer whole-roster/lint/convert tests exceeded the execution environment time limit and are not marked passed. The latest enhanced-engine CI on commit `877f78e0f4ca23fe0daf3716aae0441a9aebeeda` passes source-integrity verification, all 13 Python tests, catalog generation, official npm dependency installation, TypeScript type-check, Wrangler deploy dry-run, distributable ZIP build, and artifact upload. Policy tests also pass. The upstream divisions, runbook, and Hermes checks pass on the same commit. The Tools consistency and macOS/Linux installer checks were still running at the last status check and must not be reported as passed until their final results are available. The generated ZIP was downloaded and locally checked: 415 entries, CRC PASS, all 384 source files match their SHA-256 and size manifest (4,919,006 source bytes).

## Prepared but not deployed

### Phase 4 — Cloudflare remote MCP backend: implementation prepared
`integrations/agency-engine/cloudflare-worker/` contains a Streamable HTTP MCP Worker, catalog builder, D1 schema, bearer authentication, bounded multi-agent execution, event history, and app-side inference quotas. Tools: `search_agents`, `get_agent`, `start_agency_run`, `get_agency_run`, `list_agency_run_events`.

Policy tests pass, including a D1 query-budget test: the maximum supported team (5 workers, 3 reviewers, 1 revision cycle) projects 17 model calls and 40 D1 statements, below the Workers Free 50-statement invocation ceiling. Official dependency installation, TypeScript type-check, and Wrangler dry-run pass in GitHub Actions. The Worker uses GLM-4.7-Flash without JSON Mode because Cloudflare's current JSON Mode supported-model list does not include GLM-4.7-Flash; response parsing remains strict and fails closed when the returned envelope is malformed. The service has not been deployed or exercised against a live Cloudflare account.

### Phase 5 — Cloud deployment: NOT DONE
A manual GitHub Actions workflow is now prepared. It expects GitHub Actions secret `CLOUDFLARE_API_TOKEN`, repository variable `CLOUDFLARE_ACCOUNT_ID`, and secret `MCP_BEARER_TOKEN`. It provisions/reuses D1 and deploys, but it has not been run because no Cloudflare integration/credentials are currently connected.
No Cloudflare account connection, D1 database, bearer secret, or deployed Worker URL is available. `wrangler.jsonc` still has a placeholder database ID. Do not treat the Worker as live.

### ChatGPT custom MCP connection: BLOCKED BY CURRENT PLAN
OpenAI's current help article lists custom MCP server connections for ChatGPT Business and Enterprise/Edu. ChatGPT Free is not supported for custom MCP connections. Personal Free accounts also cannot create new GPTs, so GPT Actions are not a viable new-account workaround. This repository cannot currently be attached to the current Free chat.

## Free-use controls
- No paid inference fallback.
- Fixed Worker model: `@cf/zai-org/glm-4.7-flash`.
- Defaults: 8,000 estimated Neurons/day, 40 model calls/day, 1,024 output tokens/call, 5 workers, 3 reviewers, one revision cycle.
- App-side limits do not account for other Cloudflare Workers AI usage in the same account. Keep the Cloudflare account on Workers Free and monitor shared usage.
- No API keys, bearer secrets, or Cloudflare tokens are packaged.

## Next acceptance gates
1. Finish the still-running upstream Tools consistency and cross-platform installer jobs on the latest PR head.
2. Merge PR #1 only after all required CI gates are green.
3. Add GitHub Actions secret `CLOUDFLARE_API_TOKEN`, repository variable `CLOUDFLARE_ACCOUNT_ID`, and secret `MCP_BEARER_TOKEN`.
4. Run the manual `Deploy Agency Agents Enhanced MCP (Workers Free)` workflow.
5. Verify `/health`, unauthorized `/mcp` rejection, MCP initialize/tool listing, agent search, a complete team run, and persisted D1 events against the deployed endpoint.
6. To invoke the deployed MCP server inside ChatGPT, use a plan/workspace that supports custom MCP apps; ChatGPT Free cannot currently connect it.
