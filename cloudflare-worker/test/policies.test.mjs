import test from "node:test";
import assert from "node:assert/strict";
import {
  constantTimeEquals,
  estimateNeurons,
  projectedModelCalls,
  projectedD1Statements,
  validateRunShape,
} from "../src/policies.ts";

test("projects worst-case model calls including bounded revision and reviews", () => {
  assert.equal(projectedModelCalls(2, 2, 1), 9);
  assert.equal(projectedModelCalls(5, 3, 1), 17);
  assert.equal(projectedModelCalls(5, 3, 0), 9);
  assert.equal(projectedD1Statements(projectedModelCalls(5, 3, 1)), 40);
  assert.equal(projectedD1Statements(22), 50);
});

test("rejects duplicate worker or reviewer assignments", () => {
  assert.throws(() => validateRunShape({ workers: ["a", "a"], reviewers: ["r"], maxReviewCycles: 0 }));
  assert.throws(() => validateRunShape({ workers: ["a"], reviewers: ["r", "r"], maxReviewCycles: 0 }));
});

test("prevents a worker from reviewing itself in the same run", () => {
  assert.throws(() => validateRunShape({ workers: ["a"], reviewers: ["a"], maxReviewCycles: 0 }));
});

test("enforces team-size and review-cycle limits", () => {
  assert.throws(() => validateRunShape({ workers: [], reviewers: ["r"], maxReviewCycles: 0 }));
  assert.throws(() => validateRunShape({ workers: ["a"], reviewers: [], maxReviewCycles: 0 }));
  assert.throws(() => validateRunShape({ workers: Array.from({ length: 6 }, (_, i) => `w${i}`), reviewers: ["r"], maxReviewCycles: 0 }));
  assert.throws(() => validateRunShape({ workers: ["a"], reviewers: ["r"], maxReviewCycles: 2 }));
});

test("estimates Neurons deterministically and rejects invalid budgets", () => {
  assert.equal(estimateNeurons(1000, 1000), 42);
  assert.throws(() => estimateNeurons(-1, 100));
  assert.throws(() => estimateNeurons(100, 0));
  assert.throws(() => projectedD1Statements(0));
});

test("bearer token comparison rejects mismatches", () => {
  assert.equal(constantTimeEquals("a-long-token-value-123", "a-long-token-value-123"), true);
  assert.equal(constantTimeEquals("a-long-token-value-123", "a-long-token-value-124"), false);
  assert.equal(constantTimeEquals("short", "longer"), false);
});
