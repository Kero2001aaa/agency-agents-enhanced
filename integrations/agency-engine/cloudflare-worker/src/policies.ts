export type AgentRunShape = {
  workers: string[];
  reviewers: string[];
  maxReviewCycles: number;
  maxWorkers?: number;
  maxReviewers?: number;
};

export function projectedModelCalls(workers: number, reviewers: number, cycles: number): number {
  if (!Number.isInteger(workers) || workers < 1) throw new Error("worker count must be a positive integer");
  if (!Number.isInteger(reviewers) || reviewers < 1) throw new Error("reviewer count must be a positive integer");
  if (!Number.isInteger(cycles) || cycles < 0 || cycles > 1) throw new Error("review cycles must be 0 or 1");
  return workers * (1 + cycles) + reviewers * (1 + cycles) + 1;
}

export function validateRunShape(shape: AgentRunShape): number {
  const maxWorkers = shape.maxWorkers ?? 5;
  const maxReviewers = shape.maxReviewers ?? 3;
  if (shape.workers.length < 1 || shape.workers.length > maxWorkers) {
    throw new Error(`worker count must be between 1 and ${maxWorkers}`);
  }
  if (shape.reviewers.length < 1 || shape.reviewers.length > maxReviewers) {
    throw new Error(`reviewer count must be between 1 and ${maxReviewers}`);
  }
  if (new Set(shape.workers).size !== shape.workers.length) throw new Error("duplicate worker agents");
  if (new Set(shape.reviewers).size !== shape.reviewers.length) throw new Error("duplicate reviewer agents");
  if (shape.workers.some((slug) => shape.reviewers.includes(slug))) throw new Error("worker and reviewer lists must be disjoint");
  return projectedModelCalls(shape.workers.length, shape.reviewers.length, shape.maxReviewCycles);
}

export function estimateNeurons(inputTokens: number, outputTokens: number): number {
  if (!Number.isInteger(inputTokens) || inputTokens < 0) throw new Error("input token estimate must be a non-negative integer");
  if (!Number.isInteger(outputTokens) || outputTokens < 1) throw new Error("output token budget must be positive");
  return Math.ceil(inputTokens * 0.0055 + outputTokens * 0.0364);
}

export function constantTimeEquals(left: string, right: string): boolean {
  if (left.length !== right.length) return false;
  let difference = 0;
  for (let index = 0; index < left.length; index += 1) {
    difference |= left.charCodeAt(index) ^ right.charCodeAt(index);
  }
  return difference === 0;
}

export function projectedD1Statements(modelCalls: number): number {
  if (!Number.isInteger(modelCalls) || modelCalls < 1) throw new Error("model call count must be a positive integer");
  // Each call reserves its AI budget and writes one completion/failure event.
  // Six extra statements cover preflight, pruning, run create/start and final update/event.
  return modelCalls * 2 + 6;
}
