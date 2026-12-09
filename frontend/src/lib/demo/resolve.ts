/** Answers the UI's GraphQL operations from a recorded snapshot. Pure apart from the
 * set of questions being replayed, so it is unit tested without a browser. */
import { answerReplay, runSchedule } from "./schedule";
import { variablesKey, type Snapshot } from "./snapshot";

type Data = Record<string, unknown>;
type Variables = Record<string, unknown>;

export type Resolved = { data: Data } | { error: string };
export type Replay = { at: number[]; data: Data[] } | { error: string };

/** Questions asked in this visit whose answer has not finished replaying yet: their
 * detail reads as queued, so the UI subscribes and watches the answer being written. */
export type DemoState = { replaying: Set<string> };

export const ONLY_RECORDED =
  "This demo replays recorded questions only. Run Lumen locally to ask your own.";
const MISSING = "Not part of the recorded demo.";

const normalize = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();

function recorded(snapshot: Snapshot, name: string, variables: Variables): Data | undefined {
  return snapshot.responses[name]?.[variablesKey(variables)];
}

/** A recorded question as it looked before its answer started. */
function pending(question: Data): Data {
  return {
    ...question,
    status: "QUEUED",
    answer: "",
    error: null,
    route: null,
    citations: [],
    invalidCitations: [],
    candidates: [],
    timings: [],
    usage: null,
    answerPath: null,
  };
}

function chunkPage(snapshot: Snapshot, variables: Variables): Resolved {
  const { id, strategy, limit, offset } = variables as {
    id: string;
    strategy: string;
    limit: number;
    offset: number;
  };
  const data = recorded(snapshot, "DocumentChunks", { id, strategy });
  const document = data?.document as (Data & { chunks: unknown[] }) | null | undefined;
  if (!document) return { error: MISSING };
  return { data: { document: { ...document, chunks: document.chunks.slice(offset, offset + limit) } } };
}

export function resolveOperation(
  snapshot: Snapshot,
  state: DemoState,
  name: string,
  variables: Variables,
): Resolved {
  switch (name) {
    case "AskQuestion": {
      const document = snapshot.documents.find((d) => d.id === variables.documentId);
      const question = document?.questions.find(
        (q) => normalize(q.text) === normalize(String(variables.question)),
      );
      if (!question) return { error: ONLY_RECORDED };
      state.replaying.add(question.id);
      return {
        data: {
          askQuestion: {
            __typename: "Question",
            id: question.id,
            text: question.text,
            status: "QUEUED",
            createdAt: new Date().toISOString(),
          },
        },
      };
    }
    case "CompareQuestion": {
      const modes = [...(variables.modes as string[])].sort().join();
      const document = snapshot.documents.find((d) => d.id === variables.documentId);
      const comparison = document?.comparisons.find(
        (c) =>
          normalize(c.text) === normalize(String(variables.question)) &&
          [...c.modes].sort().join() === modes,
      );
      if (!comparison) return { error: ONLY_RECORDED };
      comparison.questionIds.forEach((id) => state.replaying.add(id));
      return {
        data: {
          compareQuestion: {
            __typename: "Comparison",
            id: comparison.id,
            questions: comparison.questionIds.map((id) => ({ __typename: "Question", id })),
          },
        },
      };
    }
    case "DocumentChunks":
      return chunkPage(snapshot, variables);
    case "QuestionDetail": {
      const question = recorded(snapshot, name, variables)?.question as Data | null | undefined;
      if (!question) return { error: MISSING };
      return { data: { question: state.replaying.has(String(variables.id)) ? pending(question) : question } };
    }
    default: {
      const data = recorded(snapshot, name, variables);
      return data ? { data } : { error: name === "ReprocessDocument" ? ONLY_RECORDED : MISSING };
    }
  }
}

/** The events of a subscription and when to emit each one, in ms from the start. */
export function replaySubscription(snapshot: Snapshot, name: string, variables: Variables): Replay {
  if (name === "QuestionEvents") {
    const events = snapshot.questionEvents[String(variables.questionId)];
    if (!events) return { error: MISSING };
    const replay = answerReplay(events);
    return { at: replay.at, data: replay.events.map((event) => ({ questionEvents: event })) };
  }
  if (name === "RunEvents") {
    const run = recorded(snapshot, "RunReplay", { runId: variables.runId })?.run as
      | { events: (Data & { at: string })[] }
      | null
      | undefined;
    if (!run) return { error: MISSING };
    return {
      at: runSchedule(run.events.map((e) => e.at)),
      data: run.events.map((e) => ({ runEvents: e })),
    };
  }
  return { error: MISSING };
}
