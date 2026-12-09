import { describe, expect, it } from "vitest";
import { answerSchedule, runSchedule } from "./schedule";

describe("answerSchedule", () => {
  it("keeps the recorded pace but shortens long waits", () => {
    expect(answerSchedule([500, 9500, 9580, 9660], 2500)).toEqual([500, 3000, 3080, 3160]);
  });

  it("never goes back in time", () => {
    expect(answerSchedule([100, 50, 200])).toEqual([100, 100, 250]);
  });
});

describe("runSchedule", () => {
  const at = (s: number) => new Date(Date.UTC(2026, 0, 1, 0, 0, s)).toISOString();

  it("caps each gap, then fits the whole run in the replay length", () => {
    // Gaps of 1 s, 60 s and 1 s: the long one is capped at 1.5 s; 3.5 s fits in 20 s.
    expect(runSchedule([at(0), at(1), at(61), at(62)])).toEqual([0, 1000, 2500, 3500]);
    // Forty 1.5 s gaps (60 s) squeezed into 20 s.
    const times = Array.from({ length: 41 }, (_, i) => at(i * 2));
    const schedule = runSchedule(times);
    expect(schedule.at(-1)).toBeCloseTo(20_000);
    expect(schedule[1]).toBeCloseTo(500);
  });
});
