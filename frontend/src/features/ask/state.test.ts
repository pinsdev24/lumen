import { describe, expect, it } from "vitest";
import { applyQuestionEvent, INITIAL, splitCitations, type QuestionData } from "./state";

const question = { id: "q1", answer: "Neo4j [1].", status: "ANSWERED", candidates: [] } as unknown as QuestionData;

describe("applyQuestionEvent", () => {
  it("streams tokens, then takes the stored answer", () => {
    let state = applyQuestionEvent(INITIAL, { kind: "STATUS", message: "Searching the document", text: "" });
    expect(state.status).toBe("RETRIEVING");
    state = applyQuestionEvent(state, { kind: "RETRIEVAL", message: "", text: "", question });
    expect(state.status).toBe("GENERATING");
    state = applyQuestionEvent(state, { kind: "TOKEN", message: "", text: "Neo4j " });
    state = applyQuestionEvent(state, { kind: "TOKEN", message: "", text: "[1]." });
    expect(state.answer).toBe("Neo4j [1].");
    state = applyQuestionEvent(state, { kind: "ANSWERED", message: "", text: "", question });
    expect(state.status).toBe("ANSWERED");
    expect(state.question).toBe(question);
  });

  it("keeps the error message when the answer fails", () => {
    const state = applyQuestionEvent(INITIAL, { kind: "FAILED", message: "Ollama is unreachable", text: "" });
    expect(state).toMatchObject({ status: "FAILED", error: "Ollama is unreachable" });
  });
});

describe("splitCitations", () => {
  it("separates text from citation markers", () => {
    expect(splitCitations("A [1]. B [2, 3].")).toEqual([
      { kind: "text", text: "A " },
      { kind: "cite", numbers: [1] },
      { kind: "text", text: ". B " },
      { kind: "cite", numbers: [2, 3] },
      { kind: "text", text: "." },
    ]);
  });

  it("ignores years in brackets", () => {
    expect(splitCitations("In [2024].")).toEqual([{ kind: "text", text: "In [2024]." }]);
  });
});
