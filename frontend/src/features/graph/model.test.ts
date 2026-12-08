import { describe, expect, it } from "vitest";
import { communitySlots, toGraph } from "./model";

describe("communitySlots", () => {
  it("gives the largest fine communities the first slots and folds the rest", () => {
    const communities = Array.from({ length: 10 }, (_, i) => ({ id: `c${i}`, level: 0, size: 20 - i }));
    communities.push({ id: "coarse", level: 1, size: 99 }, { id: "single", level: 0, size: 1 });
    const slots = communitySlots(communities);
    expect(slots.get("c0")).toBe(0);
    expect(slots.get("c7")).toBe(7);
    expect(slots.get("c8")).toBe(-1);
    expect(slots.has("coarse")).toBe(false);
    expect(slots.has("single")).toBe(false);
  });
});

describe("toGraph", () => {
  it("colours entities by their fine community", () => {
    const { nodes, links } = toGraph(
      [
        { id: "a", name: "A", mentions: 3, communityIds: ["coarse", "c0"] },
        { id: "b", name: "B", mentions: 1, communityIds: [] },
      ],
      [{ sourceId: "a", targetId: "b", weight: 2 }],
      new Map([["c0", 0]]),
    );
    expect(nodes.map((n) => n.group)).toEqual([0, -1]);
    expect(links).toEqual([{ source: "a", target: "b", weight: 2 }]);
  });
});
