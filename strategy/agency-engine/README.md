# Agency Agents Enhanced Engine

## Source preservation contract

The upstream Agency Agents collection is retained as a pinned, read-only source layer. The engine is implemented in separate paths and must not rewrite agent prompts, source divisions, runbooks, or upstream conversion scripts.

- Upstream: `msitarzewski/agency-agents`
- Pinned commit: `8ae6164602c95ca78828b148b9052460ee426885`
- Upstream license: MIT; the original `LICENSE` file is retained.
- Source integrity: `source-integrity.sha256` covers all 384 files imported from that archive.

Run `python scripts/verify-source-integrity.py` after changing or importing source files. Engine code and generated assets are not included in the upstream manifest.

## Implemented local orchestration core

`agency_engine.registry.AgentRegistry` indexes all 283 agent definitions across 18 divisions. It preserves the source prompts as read-only data and supports list, get, search, and count operations.

`agency_engine.runtime.AgentOrchestrator` provides bounded parallel workers, independent reviewers, bounded revision cycles, Director synthesis, and ordered audit events. `SQLiteRunStore` persists run metadata and events. No model provider is selected by default. `OfflineDemoAdapter` is a deterministic test stub and does not make AI calls.

## Prepared remote MCP backend

`integrations/agency-engine/cloudflare-worker/` contains a Streamable HTTP MCP service with D1 persistence, bearer-token protection, Workers AI inference, a fixed model, and hard app-side call/Neuron quotas. Deployment is not complete: it requires a user-owned Cloudflare account, a scoped Cloudflare API token, account ID, D1 resource, and a separate MCP bearer secret. Official dependency installation, TypeScript type-checking, and Wrangler dry-run now pass in GitHub Actions. The MCP endpoint has not been deployed or exercised against a real Cloudflare account; that requires account credentials and a D1 database.

## Free-tier and ChatGPT limitations

- No paid inference fallback is implemented.
- The Cloudflare Worker is configured for `@cf/zai-org/glm-4.7-flash`, which Cloudflare currently lists as available on Workers Free.
- Default app-side limits: 8,000 estimated Neurons/day, 40 model calls/day, 1,024 output tokens/call, 5 workers, 3 reviewers, and one revision cycle.
- These application limits cannot control other Workers AI usage in the same Cloudflare account. Keep the account on Workers Free and monitor its shared usage.
- OpenAI's current help article lists custom MCP connections for ChatGPT Business and Enterprise/Edu. ChatGPT Free does not support custom MCP connections. New GPT creation is also unavailable on personal Free accounts, so GPT Actions cannot be used to bypass this limitation. The deployed server can still be used from another compatible MCP client.

## Commands

Install the Python package from the repository root before using the CLI:

```bash
python3 -m pip install -r requirements-engine.txt
python3 -m pip install -e .
python -m agency_engine registry summary --json
python -m agency_engine registry list --division engineering
python -m agency_engine registry search "React frontend"
python -m agency_engine registry show frontend-developer --include-prompt
python scripts/verify-source-integrity.py
python -m unittest discover -s integrations/agency-engine/tests -v
```

Offline smoke test:

```bash
python -m agency_engine run \
  --request "Review a proposed API architecture" \
  --worker backend-architect \
  --worker software-architect \
  --reviewer code-reviewer \
  --reviewer reality-checker \
  --director chief-of-staff \
  --offline
```

The Python OpenAI-compatible adapter can be used only after explicitly setting `AGENCY_MODEL_API_BASE`, `AGENCY_MODEL_NAME`, and `AGENCY_MODEL_API_KEY`. It has no automatic routing or paid fallback.
