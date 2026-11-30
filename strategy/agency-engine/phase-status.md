# Agency Agents Enhanced — Build and Acceptance Status

Date: 2026-11-30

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
- Python unit tests: the initial CI suite had 2 smoke tests; 11 additional runtime/provider contract tests were added in PR #1 and are awaiting CI confirmation.
- Cloudflare policy tests: 6 passed, including the 50-query D1 safety ceiling.
- Strict TypeScript static check: passed against temporary Worker API/type shims; not a substitute for checking against the installed official SDK packages.
- Source integrity: 384 files and 4,919,006 bytes verified.
- Registry: 283 agents in 18 divisions.
- Offline smoke: 2 workers, 2 reviewers, 1 Director synthesis, 5 mock calls.
- Selected upstream division/runbook/tool consistency, shell syntax, Hermes rewrite, and convert/install failure-path tests passed.

Some longer whole-roster/lint/convert tests exceeded the execution environment time limit and are not marked passed. The latest full-roster CI on PR #1 passes source integrity, Python engine tests, official npm install, TypeScript, Wrangler dry-run, divisions, runbooks, and Hermes checks. The Tools consistency and cross-platform installer workflows are still running on the newest revision; their terminal results must be recorded separately. The added runtime/provider contract tests are also pending on the newest commit.

## Prepared but not deployed

### Phase 4 — Cloudflare remote MCP backend: implementation prepared
`integrations/agency-engine/cloudflare-worker/` contains a Streamable HTTP MCP Worker, catalog builder, D1 schema, bearer authentication, bounded multi-agent execution, event history, and app-side inference quotas. Tools: `search_agents`, `get_agent`, `start_agency_run`, `get_agency_run`, `list_agency_run_events`.

Policy tests pass, including a D1 query-budget test: the maximum supported team (5 workers, 3 reviewers, 1 revision cycle) projects 17 model calls and 40 D1 statements, below the Workers Free 50-statement invocation ceiling. The first GitHub Actions attempt exposed a peer-dependency conflict: `agents@0.34.1` requires `@modelcontextprotocol/server@2.4.0`, while the first pin was 2.3.1. The package is now pinned to 2.4.0 and a new CI run is queued. Official dependency installation, TypeScript, and Wrangler dry-run remain pending until that run completes; the local static TypeScript check used temporary shims only.

### Phase 5 — Cloud deployment: NOT DONE
A manual GitHub Actions workflow is now prepared. It expects GitHub Actions secret `CLOUDFLARE_API_TOKEN`, repository variable `CLOUDFLARE_ACCOUNT_ID`, and secret `MCP_BEARER_TOKEN`. It provisions/reuses D1 and deploys, but it has not been run because no Cloudflare integration/credentials are currently connected.
No Cloudflare account connection, D1 database, bearer secret, or deployed Worker URL is available. `wrangler.jsonc` still has a placeholder database ID. Do not treat the Worker as live.

### ChatGPT custom MCP connection: BLOCKED BY CURRENT PLAN
OpenAI currently lists custom MCP connections and full write-capable MCP for Business and Enterprise/Edu. Pro custom MCP is read/fetch only. ChatGPT Free is not listed as supporting custom MCP connections. This repository cannot currently be attached as a write-capable MCP app to the current Free account.

## Free-use controls
- No paid inference fallback.
- Fixed Worker model: `@cf/zai-org/glm-4.7-flash`.
- Defaults: 8,000 estimated Neurons/day, 40 model calls/day, 1,024 output tokens/call, 5 workers, 3 reviewers, one revision cycle.
- App-side limits do not account for other Cloudflare Workers AI usage in the same account. Keep the Cloudflare account on Workers Free and monitor shared usage.
- No API keys, bearer secrets, or Cloudflare tokens are packaged.

## Next acceptance gates
1. Install dependencies with network access and run the official TypeScript/Wrangler build.
2. Create D1 and replace the database ID in `wrangler.jsonc`.
3. Set `MCP_BEARER_TOKEN` as a Cloudflare secret and deploy on Workers Free.
4. Verify `/health`, auth rejection, MCP initialize/tool listing, agent search, a team run, and D1 event persistence against the deployed endpoint.
5. Only then assess ChatGPT custom MCP connection, subject to plan availability.
