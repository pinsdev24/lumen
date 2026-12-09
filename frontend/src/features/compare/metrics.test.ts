import { describe, expect, it } from "vitest";
import type { QuestionData } from "@/features/ask/state";
import { bestIndex, columnMetrics } from "./metrics";

function question(chunks: string[], timings: Record<string, number>): QuestionData {
  return {
    candidates: chunks.map((chunkId, i) => ({ chunkId, passageNumber: i + 1 })),
    timings: Object.entries(timings).map(([step, ms]) => ({ step, ms })),
    citations: [{ n: 1, chunkId: chunks[0] }],
    invalidCitations: [],
    usage: { inputTokens: 100, outputTokens: 20 },
  } as unknown as QuestionData;
}

describe("columnMetrics", () => {
  it("counts passages shared with other answers and splits out retrieval time", () => {
    const a = question(["x", "y", "z"], { total: 1200, generate: 900, first_token: 300 });
    const b = question(["y", "w"], { total: 800, generate: 700 });
    const m = columnMetrics(a, [b]);
    expect(m.shared).toBe(1);
    expect(m.passages).toBe(3);
    expect(m.retrieval).toBe(300);
    expect(m.firstToken).toBe(300);
  });
});

describe("bestIndex", () => {
  it("names a single lowest value and no winner on ties", () => {
    expect(bestIndex([3, 1, 2])).toBe(1);
    expect(bestIndex([1, 1, 2])).toBe(-1);
    expect(bestIndex([null, 4])).toBe(-1);
  });
});
