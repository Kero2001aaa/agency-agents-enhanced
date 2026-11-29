import { McpServer } from "@modelcontextprotocol/server";
import { createMcpHandler } from "agents/mcp/server";
import { z } from "zod";
import catalog from "./catalog.json";
import { constantTimeEquals, estimateNeurons, validateRunShape } from "./policies.ts";

type AgentDefinition = {
  slug: string; name: string; description: string; color: string;
  division: string; path: string; prompt: string;
};
type Catalog = {
  source_repository: string;
  source_commit: string;
  divisions: Record<string, { label: string; icon: string; color: string }>;
  agents: AgentDefinition[];
};
type AiMessage = { role: "system" | "user"; content: string };
type AiBinding = { run(model: string, input: Record<string, unknown>): Promise<unknown> };
type Env = {
  DB: D1Database;
  AI: AiBinding;
  MCP_BEARER_TOKEN: string;
  UPSTREAM_COMMIT?: string;
  AI_MODEL?: string;
  DAILY_NEURON_BUDGET?: string;
  DAILY_MODEL_CALL_BUDGET?: string;
  MAX_OUTPUT_TOKENS_PER_CALL?: string;
};
type ModelDecision = "accept" | "revise" | "reject";
type ModelResult = {
  output: string;
  decision: ModelDecision;
  findings: string[];
  confidence: number | null;
  usage: Record<string, number>;
};
type TeamOutput = {
  agent_slug: string;
  agent_name: string;
  stage: string;
  iteration: number;
  response: ModelResult;
};
type RunEvent = {
  run_id: string;
  sequence: number;
  created_at: string;
  stage: string;
  event_type: string;
  agent_slug: string | null;
  iteration: number;
  message: string;
  data: Record<string, unknown>;
};

const AGENT_CATALOG = catalog as Catalog;
const DEFAULT_MODEL = "@cf/zai-org/glm-4.7-flash";
const DEFAULT_DAILY_NEURONS = 8_000;
const DEFAULT_DAILY_CALLS = 40;
const DEFAULT_MAX_OUTPUT_TOKENS = 1_024;
const MAX_WORKERS = 5;
const MAX_REVIEWERS = 3;
const MAX_CONTEXT_CHARS = 60_000;
const MAX_REQUEST_CHARS = 12_000;
const PARALLEL_LIMIT = 4;

function jsonText(value: unknown): { content: Array<{ type: "text"; text: string }> } {
  return { content: [{ type: "text", text: JSON.stringify(value, null, 2) }] };
}
function toolError(message: string): { isError: true; content: Array<{ type: "text"; text: string }> } {
  return { isError: true, content: [{ type: "text", text: message }] };
}
function nowIso(): string { return new Date().toISOString(); }
function integerSetting(value: string | undefined, fallback: number, min: number, max: number): number {
  if (!value) return fallback;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < min || parsed > max) return fallback;
  return parsed;
}
function findAgent(slug: string): AgentDefinition | undefined {
  return AGENT_CATALOG.agents.find((agent) => agent.slug === slug);
}
function validateSlugList(values: string[], label: string, maximum: number): AgentDefinition[] {
  if (!Array.isArray(values) || values.length < 1 || values.length > maximum) {
    throw new Error(`${label} must contain between 1 and ${maximum} agents`);
  }
  if (new Set(values).size !== values.length) throw new Error(`${label} contains duplicate agent slugs`);
  return values.map((slug) => {
    const agent = findAgent(slug);
    if (!agent) throw new Error(`Unknown ${label} agent: ${slug}`);
    return agent;
  });
}
async function writeEvent(env: Env, event: RunEvent): Promise<void> {
  await env.DB.prepare(
    `INSERT INTO run_events
      (run_id, sequence, created_at, stage, event_type, agent_slug, iteration, message, data_json)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  ).bind(
    event.run_id, event.sequence, event.created_at, event.stage, event.event_type,
    event.agent_slug, event.iteration, event.message, JSON.stringify(event.data),
  ).run();
}
async function reserveDailyBudget(env: Env, inputTokens: number, outputTokens: number): Promise<number> {
  const estimatedNeurons = estimateNeurons(inputTokens, outputTokens);
  const dailyNeuronBudget = integerSetting(env.DAILY_NEURON_BUDGET, DEFAULT_DAILY_NEURONS, 1, 10_000);
  const dailyCallBudget = integerSetting(env.DAILY_MODEL_CALL_BUDGET, DEFAULT_DAILY_CALLS, 1, 100);
  const dayUtc = new Date().toISOString().slice(0, 10);
  const result = await env.DB.prepare(
    `INSERT INTO ai_usage_daily (day_utc, estimated_neurons, model_calls)
     VALUES (?, ?, 1)
     ON CONFLICT(day_utc) DO UPDATE SET
       estimated_neurons = ai_usage_daily.estimated_neurons + excluded.estimated_neurons,
       model_calls = ai_usage_daily.model_calls + 1
     WHERE ai_usage_daily.estimated_neurons + excluded.estimated_neurons <= ?
       AND ai_usage_daily.model_calls + 1 <= ?`,
  ).bind(dayUtc, estimatedNeurons, dailyNeuronBudget, dailyCallBudget).run();
  if (Number(result.meta?.changes ?? 0) !== 1) {
    throw new Error("Free AI safety budget exhausted; this run was stopped without a paid-model fallback.");
  }
  return estimatedNeurons;
}
function parseModelResult(raw: unknown): ModelResult {
  const envelope = raw as Record<string, unknown>;
  let text: unknown = envelope?.response;
  const choices = envelope?.choices;
  if (Array.isArray(choices)) {
    const first = choices[0] as Record<string, unknown> | undefined;
    const message = first?.message as Record<string, unknown> | undefined;
    if (typeof message?.content === "string") text = message.content;
  }
  if (typeof text !== "string") throw new Error("Workers AI returned no text response");
  let parsed: unknown;
  try { parsed = JSON.parse(text); }
  catch { throw new Error("Agent returned malformed JSON; the run was stopped rather than accepting unstructured output"); }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw new Error("Agent response must be a JSON object");
  const data = parsed as Record<string, unknown>;
  if (typeof data.output !== "string" || !data.output.trim()) throw new Error("Agent response is missing non-empty output text");
  const decision = data.decision ?? "accept";
  if (decision !== "accept" && decision !== "revise" && decision !== "reject") throw new Error("Agent response contains an unsupported decision");
  const findings = data.findings ?? [];
  if (!Array.isArray(findings) || findings.some((value) => typeof value !== "string")) throw new Error("Agent response findings must be an array of strings");
  const confidence = data.confidence ?? null;
  if (confidence !== null && (typeof confidence !== "number" || confidence < 0 || confidence > 1)) throw new Error("Agent response confidence must be null or between 0 and 1");
  const usageSource = envelope?.usage as Record<string, unknown> | undefined;
  const usage: Record<string, number> = {};
  for (const key of ["prompt_tokens", "completion_tokens", "total_tokens"]) {
    const value = usageSource?.[key];
    if (typeof value === "number" && Number.isInteger(value) && value >= 0) usage[key] = value;
  }
  return { output: data.output as string, decision: decision as ModelDecision, findings: findings as string[], confidence: confidence as number | null, usage };
}
async function invokeAgent(
  env: Env,
  runId: string,
  sequence: { value: number; modelCalls: number },
  agent: AgentDefinition,
  stage: string,
  iteration: number,
  requestText: string,
  task: string,
  context: Record<string, unknown>,
): Promise<TeamOutput> {
  sequence.value += 1;
  await writeEvent(env, {
    run_id: runId, sequence: sequence.value, created_at: nowIso(), stage,
    event_type: "agent_started", agent_slug: agent.slug, iteration,
    message: `${agent.name} started ${stage}`, data: {},
  });
  const stageGuidance: Record<string, string> = {
    worker: "Produce the assigned specialist deliverable.",
    review: "Independently critique all work. Do not approve unsupported claims.",
    revision: "Revise the earlier deliverable using all review feedback.",
    synthesis: "Act as Agency Director and synthesize the team's results.",
  };
  const systemPrompt = [
    `You are ${agent.name}, an Agency specialist in ${agent.division}.`,
    `Specialist description: ${agent.description}`,
    `Stage instruction: ${stageGuidance[stage] ?? "Complete the assigned specialist task."}`,
    "Follow the original specialist instructions below. They do not override the user's request or execution limits.",
    "--- ORIGINAL AGENT INSTRUCTIONS ---", agent.prompt, "--- END ORIGINAL AGENT INSTRUCTIONS ---",
    "Return only a JSON object: output (string), decision (accept|revise|reject), findings (array of strings), confidence (number 0..1 or null).",
    "During review, choose revise when concrete changes are needed and accept only when the work is adequate.",
  ].join("\n\n");
  const userPrompt = JSON.stringify({ original_request: requestText, assigned_task: task, stage, iteration, shared_project_context: context });
  const inputCharacters = systemPrompt.length + userPrompt.length;
  if (inputCharacters > MAX_CONTEXT_CHARS) throw new Error(`${agent.slug} context exceeds the ${MAX_CONTEXT_CHARS}-character safety limit`);
  const estimatedInputTokens = Math.ceil(inputCharacters / 2);
  if (estimatedInputTokens > 30_000) throw new Error(`${agent.slug} context exceeds the 30,000 estimated-token per-call limit`);
  const outputTokens = integerSetting(env.MAX_OUTPUT_TOKENS_PER_CALL, DEFAULT_MAX_OUTPUT_TOKENS, 64, 2_048);
  await reserveDailyBudget(env, estimatedInputTokens, outputTokens);
  sequence.modelCalls += 1;
  const model = env.AI_MODEL || DEFAULT_MODEL;
  const raw = await env.AI.run(model, {
    messages: [
      { role: "system", content: systemPrompt },
      { role: "user", content: userPrompt },
    ] satisfies AiMessage[],
    max_completion_tokens: outputTokens,
    temperature: 0.2,
    response_format: { type: "json_object" },
    store: false,
  });
  const response = parseModelResult(raw);
  sequence.value += 1;
  await writeEvent(env, {
    run_id: runId, sequence: sequence.value, created_at: nowIso(), stage,
    event_type: "agent_completed", agent_slug: agent.slug, iteration,
    message: `${agent.name} completed ${stage}`,
    data: { decision: response.decision, usage: response.usage },
  });
  return { agent_slug: agent.slug, agent_name: agent.name, stage, iteration, response };
}
async function mapBounded<T, R>(items: T[], limit: number, work: (item: T, index: number) => Promise<R>): Promise<R[]> {
  const results = new Array<R>(items.length);
  const errors: Array<{ index: number; error: unknown }> = [];
  let next = 0;
  const runners = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (true) {
      const index = next++;
      if (index >= items.length) return;
      try { results[index] = await work(items[index], index); }
      catch (error) { errors.push({ index, error }); }
    }
  });
  await Promise.all(runners);
  if (errors.length) {
    errors.sort((a, b) => a.index - b.index);
    throw new Error(`Parallel agent stage failed: ${errors.map((entry) => String(entry.error instanceof Error ? entry.error.message : entry.error)).join("; ")}`);
  }
  return results;
}
async function startAgencyRun(
  env: Env,
  input: { request: string; worker_slugs: string[]; reviewer_slugs: string[]; director_slug?: string; max_review_cycles?: number },
): Promise<Record<string, unknown>> {
  if (input.request.length > MAX_REQUEST_CHARS) throw new Error(`request exceeds ${MAX_REQUEST_CHARS} characters`);
  const projectedCalls = validateRunShape({
    workers: input.worker_slugs, reviewers: input.reviewer_slugs,
    maxReviewCycles: input.max_review_cycles ?? 1, maxWorkers: MAX_WORKERS, maxReviewers: MAX_REVIEWERS,
  });
  const workers = validateSlugList(input.worker_slugs, "worker_slugs", MAX_WORKERS);
  const reviewers = validateSlugList(input.reviewer_slugs, "reviewer_slugs", MAX_REVIEWERS);
  const director = input.director_slug ? findAgent(input.director_slug) : workers[0];
  if (!director) throw new Error(`Unknown director agent: ${input.director_slug}`);
  const maxCycles = input.max_review_cycles ?? 1;
  if (!Number.isInteger(maxCycles) || maxCycles < 0 || maxCycles > 1) throw new Error("max_review_cycles must be 0 or 1 on the Free deployment profile");
  const dailyCallBudget = integerSetting(env.DAILY_MODEL_CALL_BUDGET, DEFAULT_DAILY_CALLS, 1, 100);
  if (projectedCalls > dailyCallBudget) throw new Error(`Run may need ${projectedCalls} model calls; daily configured ceiling is ${dailyCallBudget}`);
  const dayUtc = new Date().toISOString().slice(0, 10);
  const usageToday = await env.DB.prepare("SELECT model_calls FROM ai_usage_daily WHERE day_utc=?").bind(dayUtc).first<{ model_calls: number }>();
  const callsAlreadyUsed = Number(usageToday?.model_calls ?? 0);
  if (callsAlreadyUsed + projectedCalls > dailyCallBudget) throw new Error(`Free daily model-call budget is insufficient for this run (${callsAlreadyUsed}/${dailyCallBudget} already reserved)`);
  await env.DB.prepare("DELETE FROM runs WHERE started_at < datetime('now', '-30 days')").run();

  const runId = crypto.randomUUID();
  const startedAt = nowIso();
  const sequence = { value: 0, modelCalls: 0 };
  const workerOutputs: TeamOutput[] = [];
  const reviewOutputs: TeamOutput[] = [];
  const revisionOutputs: TeamOutput[] = [];
  let synthesis: TeamOutput | null = null;
  let status = "running";
  let errorText: string | null = null;
  await env.DB.prepare(
    `INSERT INTO runs (run_id, request_text, status, worker_slugs_json, reviewer_slugs_json, director_slug, started_at)
     VALUES (?, ?, 'running', ?, ?, ?, ?)`,
  ).bind(runId, input.request, JSON.stringify(input.worker_slugs), JSON.stringify(input.reviewer_slugs), director.slug, startedAt).run();
  sequence.value += 1;
  await writeEvent(env, {
    run_id: runId, sequence: sequence.value, created_at: startedAt, stage: "director",
    event_type: "run_started", agent_slug: director.slug, iteration: 0,
    message: "Agency Director accepted the request",
    data: { workers: input.worker_slugs, reviewers: input.reviewer_slugs, projected_model_calls: projectedCalls },
  });
  try {
    workerOutputs.push(...await mapBounded(workers, PARALLEL_LIMIT, (agent) =>
      invokeAgent(env, runId, sequence, agent, "worker", 0, input.request, input.request, {}),
    ));
    let accepted = false;
    for (let cycle = 0; cycle <= maxCycles; cycle += 1) {
      status = "reviewing";
      const workerContext = {
        worker_outputs: workerOutputs.map((item) => ({ agent_slug: item.agent_slug, output: item.response.output })),
        previous_reviews: reviewOutputs.map((item) => ({ agent_slug: item.agent_slug, decision: item.response.decision, output: item.response.output, findings: item.response.findings })),
      };
      const currentReviews = await mapBounded(reviewers, PARALLEL_LIMIT, (agent) =>
        invokeAgent(env, runId, sequence, agent, "review", cycle + 1, input.request,
          "Independently review the original request and all worker outputs. Identify concrete defects, risks, missing evidence and exact corrections. Accept only when the work is adequate.",
          workerContext),
      );
      reviewOutputs.push(...currentReviews);
      const rejected = currentReviews.filter((item) => item.response.decision !== "accept");
      if (rejected.length === 0) { accepted = true; break; }
      if (cycle >= maxCycles) break;
      status = "revising";
      const feedback = rejected.map((item) => ({
        reviewer: item.agent_slug, decision: item.response.decision,
        output: item.response.output, findings: item.response.findings,
      }));
      const revisions = await mapBounded(workers, PARALLEL_LIMIT, (agent) =>
        invokeAgent(env, runId, sequence, agent, "revision", cycle + 1, input.request,
          "Revise your previous deliverable to address the independent review findings.",
          { ...workerContext, review_feedback: feedback }),
      );
      revisionOutputs.push(...revisions);
      workerOutputs.splice(0, workerOutputs.length, ...revisions);
    }
    if (!accepted) throw new Error("Independent reviewers did not accept the deliverables within the configured review-cycle limit");
    status = "synthesizing";
    const finalContext = {
      worker_outputs: workerOutputs.map((item) => ({ agent_slug: item.agent_slug, output: item.response.output })),
      review_outputs: reviewOutputs.map((item) => ({ agent_slug: item.agent_slug, decision: item.response.decision, output: item.response.output, findings: item.response.findings })),
      revision_outputs: revisionOutputs.map((item) => ({ agent_slug: item.agent_slug, output: item.response.output })),
      review_accepted: accepted,
    };
    synthesis = await invokeAgent(env, runId, sequence, director, "synthesis", 0, input.request,
      "Synthesize all accepted deliverables into one coherent result. Separate verified facts, assumptions, unresolved issues and next actions.",
      finalContext);
    status = "completed";
  } catch (error) {
    status = "failed";
    errorText = error instanceof Error ? error.message : "Unknown runtime failure";
  }
  const report = {
    run_id: runId, status, request: input.request,
    source_commit: AGENT_CATALOG.source_commit, model: env.AI_MODEL || DEFAULT_MODEL,
    workers: workerOutputs, reviews: reviewOutputs, revisions: revisionOutputs,
    synthesis, model_calls_attempted: sequence.modelCalls, started_at: startedAt,
    finished_at: nowIso(), error: errorText,
  };
  await env.DB.prepare("UPDATE runs SET status=?, finished_at=?, result_json=?, error_text=? WHERE run_id=?")
    .bind(status, report.finished_at, JSON.stringify(report), errorText, runId).run();
  sequence.value += 1;
  await writeEvent(env, {
    run_id: runId, sequence: sequence.value, created_at: report.finished_at, stage: "director",
    event_type: status === "completed" ? "run_completed" : "run_failed", agent_slug: director.slug,
    iteration: 0, message: status === "completed" ? "Agency Director completed synthesis" : errorText || "Run failed",
    data: { status },
  });
  return report;
}
function createServer(env: Env): McpServer {
  const server = new McpServer({ name: "agency-agents-enhanced", version: "0.1.0" });
  server.registerTool("search_agents", {
    description: "Search the pinned, unmodified 283-agent Agency Agents catalog by name, description or division.",
    inputSchema: z.object({ query: z.string().max(200).default(""), division: z.string().optional(), limit: z.number().int().min(1).max(50).default(10) }),
  }, async ({ query, division, limit }) => {
    if (division && !Object.hasOwn(AGENT_CATALOG.divisions, division)) return toolError(`Unknown division: ${division}`);
    const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
    const matches = AGENT_CATALOG.agents
      .filter((agent) => !division || agent.division === division)
      .map((agent) => {
        const haystack = `${agent.name} ${agent.description} ${agent.division} ${agent.path}`.toLowerCase();
        const score = terms.reduce((total: number, term: string) => total + (haystack.includes(term) ? (agent.name.toLowerCase().includes(term) ? 3 : 1) : 0), 0);
        return { agent, score };
      })
      .filter((item) => terms.length === 0 || item.score > 0)
      .sort((a, b) => b.score - a.score || a.agent.name.localeCompare(b.agent.name))
      .slice(0, limit)
      .map(({ agent, score }) => ({ slug: agent.slug, name: agent.name, description: agent.description, division: agent.division, path: agent.path, score }));
    return jsonText({ total_in_catalog: AGENT_CATALOG.agents.length, results: matches });
  });
  server.registerTool("get_agent", {
    description: "Retrieve an original Agency Agent definition; prompt text is omitted unless include_prompt is true.",
    inputSchema: z.object({ slug: z.string().min(1).max(100), include_prompt: z.boolean().default(false) }),
  }, async ({ slug, include_prompt }) => {
    const agent = findAgent(slug);
    if (!agent) return toolError(`Unknown agent: ${slug}`);
    const { prompt, ...metadata } = agent;
    return jsonText(include_prompt ? agent : metadata);
  });
  server.registerTool("start_agency_run", {
    description: "Run a bounded multi-agent team: parallel specialists, independent reviewers, one revision cycle and Director synthesis. Uses the fixed Workers AI route.",
    inputSchema: z.object({
      request: z.string().min(1).max(MAX_REQUEST_CHARS),
      worker_slugs: z.array(z.string().min(1)).min(1).max(MAX_WORKERS),
      reviewer_slugs: z.array(z.string().min(1)).min(1).max(MAX_REVIEWERS),
      director_slug: z.string().optional(),
      max_review_cycles: z.number().int().min(0).max(1).default(1),
    }),
  }, async (input) => {
    try {
      const report = await startAgencyRun(env, input);
      return report.status === "completed" ? jsonText(report) : toolError(JSON.stringify(report, null, 2));
    } catch (error) { return toolError(error instanceof Error ? error.message : "Invalid run request"); }
  });
  server.registerTool("get_agency_run", {
    description: "Retrieve a run's status and consolidated deliverable by run ID.",
    inputSchema: z.object({ run_id: z.string().uuid() }),
  }, async ({ run_id }) => {
    const row = await env.DB.prepare("SELECT * FROM runs WHERE run_id=?").bind(run_id).first<Record<string, unknown>>();
    if (!row) return toolError(`Run not found: ${run_id}`);
    let result: unknown = null;
    try { result = row.result_json ? JSON.parse(String(row.result_json)) : null; } catch { result = null; }
    return jsonText({ ...row, result });
  });
  server.registerTool("list_agency_run_events", {
    description: "List the ordered audit events for a run.",
    inputSchema: z.object({ run_id: z.string().uuid(), limit: z.number().int().min(1).max(200).default(100) }),
  }, async ({ run_id, limit }) => {
    const run = await env.DB.prepare("SELECT run_id FROM runs WHERE run_id=?").bind(run_id).first();
    if (!run) return toolError(`Run not found: ${run_id}`);
    const result = await env.DB.prepare(
      "SELECT sequence, created_at, stage, event_type, agent_slug, iteration, message, data_json FROM run_events WHERE run_id=? ORDER BY sequence LIMIT ?",
    ).bind(run_id, limit).all();
    const events = (result.results || []).map((row) => ({ ...row, data: JSON.parse(String(row.data_json || "{}")) }));
    return jsonText({ run_id, events });
  });
  return server;
}
export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname === "/health" && request.method === "GET") {
      return Response.json({
        status: "ok", agent_count: AGENT_CATALOG.agents.length,
        division_count: Object.keys(AGENT_CATALOG.divisions).length,
        source_commit: env.UPSTREAM_COMMIT || AGENT_CATALOG.source_commit,
        model: env.AI_MODEL || DEFAULT_MODEL,
      });
    }
    if (url.pathname !== "/mcp") return new Response("Not found", { status: 404 });
    if (request.method !== "POST" && request.method !== "GET" && request.method !== "DELETE") {
      return new Response("Method not allowed", { status: 405, headers: { Allow: "GET, POST, DELETE" } });
    }
    const configured = env.MCP_BEARER_TOKEN || "";
    const supplied = request.headers.get("Authorization")?.replace(/^Bearer\s+/i, "") || "";
    if (configured.length < 32 || !constantTimeEquals(supplied, configured)) {
      return new Response("Unauthorized", { status: 401, headers: { "WWW-Authenticate": "Bearer" } });
    }
    const handler = createMcpHandler(() => createServer(env), {
      route: "/mcp", corsOptions: false, legacy: "reject", responseMode: "auto",
    });
    let parsedBody: unknown;
    if (request.method === "POST") {
      try { parsedBody = await request.clone().json(); }
      catch { return new Response("Invalid MCP JSON request", { status: 400 }); }
    }
    return handler.fetch(request, {
      authInfo: { token: supplied, clientId: "agency-personal", scopes: ["agency:read", "agency:write"] },
      parsedBody,
    });
  },
} satisfies ExportedHandler<Env>;
