import { describe, expect, it } from "vitest";
import { answerReplay, answerSchedule, runSchedule } from "./schedule";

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

describe("answerReplay", () => {
  const token = (t: number, text: string) => ({ t, event: { kind: "TOKEN", text } });
  const status = (t: number) => ({ t, event: { kind: "STATUS", text: "" } });

  it("puts back the <think> a chat template dropped and plays the reasoning fast", () => {
    // 60 s of reasoning in 1 s steps, then the answer at its own pace.
    const thinking = Array.from({ length: 60 }, (_, i) => token(1000 + i * 1000, "Passage [1] says. "));
    const events = [
      status(500),
      ...thinking,
      token(61_000, "So it is 3 percent.\n</think>\n\n"),
      token(61_200, "It is 3 percent "),
      token(61_400, "[1]."),
      { t: 61_500, event: { kind: "ANSWERED", text: "" } },
    ];
    const replay = answerReplay(events, 2500, 4000);
    expect(replay.events[1].text).toBe("<think>Passage [1] says. ");
    // The reasoning (from the first token to the closing tag) takes 4 s.
    expect(replay.at[61] - replay.at[1]).toBeCloseTo(4000);
    // The answer after it keeps its recorded pace.
    expect(replay.at[63] - replay.at[61]).toBeCloseTo(400);
    expect(replay.events.slice(2).map((e) => e.text)).toEqual(events.slice(2).map((e) => e.event.text));
  });

  it("leaves an answer without reasoning as it was recorded", () => {
    const events = [status(500), token(1000, "It is "), token(1100, "3 percent."), token(9000, "")];
    const replay = answerReplay(events);
    expect(replay.events).toEqual(events.map((e) => e.event));
    expect(replay.at).toEqual(answerSchedule(events.map((e) => e.t)));
  });

  it("keeps an opening tag that is already there", () => {
    const events = [token(100, "<think>Hm"), token(200, "</think>Yes.")];
    expect(answerReplay(events).events[0].text).toBe("<think>Hm");
  });
});
