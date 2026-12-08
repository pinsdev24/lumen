import { describe, expect, it } from "vitest";
import { applyEvent, durationMs, isFinished, stageState, type RunState, type StageEvent } from "./state";

const at = (s: number) => new Date(Date.UTC(2026, 0, 1, 0, 0, s)).toISOString();
const ev = (e: Partial<StageEvent> & Pick<StageEvent, "stage" | "kind">): StageEvent => ({
  message: "",
  data: {},
  at: at(0),
  ...e,
});

describe("applyEvent", () => {
  it("tracks a stage from start to completion with its duration and summary", () => {
    const events = [
      ev({ stage: "PARSE", kind: "STARTED", at: at(0) }),
      ev({ stage: "PARSE", kind: "PROGRESS", progress: 0.5, message: "page 1 of 2", at: at(1) }),
      ev({ stage: "PARSE", kind: "COMPLETED", data: { pages: 2 }, at: at(3) }),
    ];
    const state = events.reduce(applyEvent, {} as RunState);
    const parse = stageState(state, "PARSE");

    expect(parse.status).toBe("done");
    expect(parse.progress).toBe(1);
    expect(parse.summary).toEqual({ pages: 2 });
    expect(durationMs(parse)).toBe(3000);
    expect(stageState(state, "CHUNK").status).toBe("pending");
  });

  it("shows skipped stages and failures distinctly", () => {
    let state: RunState = {};
    state = applyEvent(state, ev({ stage: "EXTRACT_GRAPH", kind: "COMPLETED", data: { skipped: true } }));
    state = applyEvent(state, ev({ stage: "EMBED", kind: "FAILED", message: "Ollama is unreachable" }));

    expect(stageState(state, "EXTRACT_GRAPH").status).toBe("skipped");
    expect(stageState(state, "EMBED")).toMatchObject({ status: "failed", message: "Ollama is unreachable" });
    expect(isFinished(state)).toBe(true);
  });

  it("knows a run is finished only after its last stage", () => {
    const running = applyEvent({}, ev({ stage: "INDEX", kind: "COMPLETED", data: { run_finished: false } }));
    const done = applyEvent(running, ev({ stage: "SUMMARIZE", kind: "COMPLETED", data: { run_finished: true } }));
    expect(isFinished(running)).toBe(false);
    expect(isFinished(done)).toBe(true);
  });
});
