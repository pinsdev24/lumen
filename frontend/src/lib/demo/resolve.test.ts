import { describe, expect, it } from "vitest";
import { ONLY_RECORDED, replaySubscription, resolveOperation, type DemoState } from "./resolve";
import { variablesKey, type Snapshot } from "./snapshot";

const question = (id: string) => ({ id, text: "How?", status: "ANSWERED", answer: "Because [1].", candidates: [{}] });

const snapshot: Snapshot = {
  version: 1,
  recordedAt: "2026-12-09T00:00:00+00:00",
  documents: [
    {
      id: "d1",
      filename: "a.pdf",
      runId: "r1",
      questions: [{ id: "q1", text: "How does it work?" }],
      comparisons: [{ id: "c1", text: "Why?", modes: ["VECTOR", "GRAPH_GLOBAL"], questionIds: ["q2", "q3"] }],
    },
  ],
  responses: {
    Documents: { "{}": { documents: [{ id: "d1" }] } },
    QuestionDetail: { [variablesKey({ id: "q1" })]: { question: question("q1") } },
    DocumentChunks: {
      [variablesKey({ id: "d1", strategy: "FIXED" })]: {
        document: { id: "d1", fixedCount: 5, chunks: [1, 2, 3, 4, 5].map((n) => ({ id: `k${n}` })) },
      },
    },
    RunReplay: {
      [variablesKey({ runId: "r1" })]: {
        run: {
          id: "r1",
          events: [
            { kind: "STARTED", at: "2026-01-01T00:00:00Z" },
            { kind: "COMPLETED", at: "2026-01-01T00:00:01Z" },
          ],
        },
      },
    },
  },
  questionEvents: {
    q1: [
      { t: 400, event: { kind: "STATUS" } },
      { t: 30_000, event: { kind: "ANSWERED" } },
    ],
  },
};

const fresh = (): DemoState => ({ replaying: new Set() });

describe("resolveOperation", () => {
  it("answers recorded queries whatever the order of the variables", () => {
    expect(resolveOperation(snapshot, fresh(), "Documents", {})).toEqual({ data: { documents: [{ id: "d1" }] } });
    expect(resolveOperation(snapshot, fresh(), "EntityDetail", { id: "nope" })).toHaveProperty("error");
  });

  it("pages chunks from the whole recorded list", () => {
    const result = resolveOperation(snapshot, fresh(), "DocumentChunks", {
      offset: 1,
      limit: 2,
      strategy: "FIXED",
      id: "d1",
    });
    expect(result).toMatchObject({ data: { document: { fixedCount: 5, chunks: [{ id: "k2" }, { id: "k3" }] } } });
  });

  it("replays a recorded question that is asked again, and refuses new ones", () => {
    const state = fresh();
    const asked = resolveOperation(snapshot, state, "AskQuestion", {
      documentId: "d1",
      question: "  how does it  WORK? ",
      mode: "AUTO",
    });
    expect(asked).toMatchObject({ data: { askQuestion: { id: "q1", status: "QUEUED" } } });
    // Until its replay ends, the question reads as queued, so the UI subscribes.
    expect(resolveOperation(snapshot, state, "QuestionDetail", { id: "q1" })).toMatchObject({
      data: { question: { id: "q1", status: "QUEUED", answer: "", candidates: [] } },
    });
    state.replaying.clear();
    expect(resolveOperation(snapshot, state, "QuestionDetail", { id: "q1" })).toMatchObject({
      data: { question: { status: "ANSWERED", answer: "Because [1]." } },
    });
    expect(
      resolveOperation(snapshot, state, "AskQuestion", { documentId: "d1", question: "Something else?" }),
    ).toEqual({ error: ONLY_RECORDED });
  });

  it("matches a recorded comparison by question and set of modes", () => {
    const state = fresh();
    const result = resolveOperation(snapshot, state, "CompareQuestion", {
      documentId: "d1",
      question: "Why?",
      modes: ["GRAPH_GLOBAL", "VECTOR"],
    });
    expect(result).toMatchObject({ data: { compareQuestion: { id: "c1", questions: [{ id: "q2" }, { id: "q3" }] } } });
    expect([...state.replaying]).toEqual(["q2", "q3"]);
    expect(
      resolveOperation(snapshot, fresh(), "CompareQuestion", { documentId: "d1", question: "Why?", modes: ["VECTOR"] }),
    ).toEqual({ error: ONLY_RECORDED });
  });
});

describe("replaySubscription", () => {
  it("replays an answer's events with long waits shortened", () => {
    const replay = replaySubscription(snapshot, "QuestionEvents", { questionId: "q1" });
    expect(replay).toEqual({
      at: [400, 2900],
      data: [{ questionEvents: { kind: "STATUS" } }, { questionEvents: { kind: "ANSWERED" } }],
    });
  });

  it("replays a pipeline run from its recorded events", () => {
    const replay = replaySubscription(snapshot, "RunEvents", { runId: "r1" });
    expect(replay).toMatchObject({ at: [0, 1000], data: [{ runEvents: { kind: "STARTED" } }, {}] });
    expect(replaySubscription(snapshot, "RunEvents", { runId: "r9" })).toHaveProperty("error");
  });
});
