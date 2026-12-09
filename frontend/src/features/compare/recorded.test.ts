import { describe, expect, it } from "vitest";
import { recordedComparisons } from "./recorded";

describe("recordedComparisons", () => {
  it("groups a history into comparisons with their modes in display order", () => {
    const history = [
      { id: "q1", text: "Solo?", mode: "VECTOR" as const, comparisonId: null },
      { id: "q2", text: "Why?", mode: "FUSED" as const, comparisonId: "c1", route: { requested: "FUSED" as const } },
      { id: "q3", text: "Why?", mode: "VECTOR" as const, comparisonId: "c1", route: { requested: "VECTOR" as const } },
    ];
    expect(recordedComparisons(history)).toEqual([{ id: "c1", text: "Why?", modes: ["VECTOR", "FUSED"] }]);
  });
});
