# Cloudflare Worker MCP backend

This Worker is the remote service boundary for ChatGPT/custom MCP clients. It keeps the upstream Agency Agent prompt catalog read-only, runs bounded teams using Cloudflare Workers AI, and persists run history in D1.

## Free-tier controls

- Fixed model: `@cf/zai-org/glm-4.7-flash`; no provider fallback.
- Estimated Neurons are reserved before each inference call.
- Run history is retained for 30 days.
- Default app-side limits: 8,000 estimated Neurons/day, 40 model calls/day, 1,024 output tokens/call, 5 workers, 3 reviewers, one revision cycle.
- When an app quota is exhausted, the run stops. It never switches to a paid model.
- Other apps can consume the Cloudflare account's shared Workers AI allocation; this Worker cannot control that external usage.

Cloudflare's current Workers Free account allowance is 100,000 requests/day and 10 ms CPU/invocation. Workers AI has a 10,000-Neuron daily free allocation; `@cf/zai-org/glm-4.7-flash` is listed as available on Workers Free. D1 Free limits include 10 databases, 500 MB/database, and a maximum of 50 SQL queries per Worker invocation. Keep the account on Workers Free and monitor its shared AI usage.

## Setup

1. Install Node.js 22+ and npm.
2. From this directory run `npm install`.
3. From the repository root install the catalog builder dependency: `python3 -m pip install -r requirements-engine.txt`.
4. Create D1: `npm run db:create`; copy the ID into `wrangler.jsonc`, replacing `REPLACE_WITH_D1_DATABASE_ID`.
5. Build the prompt catalog: `npm run catalog:build`.
6. Apply schema: `npm run db:migrate:remote`.
7. Create a random bearer token of at least 32 characters and run `npx wrangler secret put MCP_BEARER_TOKEN`.
8. Run `npm run deploy` (the deploy script builds the catalog before Wrangler).

The health endpoint is `GET /health`; the bearer-protected MCP endpoint is `/mcp`. Do not remove the auth check or expose the endpoint without authentication.

## MCP tools

- `search_agents`: search the original 283-agent catalog.
- `get_agent`: retrieve a single agent definition, optionally including its prompt.
- `start_agency_run`: parallel specialists, independent reviews, one bounded revision cycle, and Director synthesis.
- `get_agency_run`: fetch run status and consolidated output.
- `list_agency_run_events`: fetch ordered run/audit events.

## ChatGPT compatibility

The server uses Streamable HTTP MCP. Custom MCP write-capable connections inside ChatGPT depend on plan and workspace permissions. ChatGPT Free currently does not provide custom MCP server connections; deploying this server does not unlock that product feature.
