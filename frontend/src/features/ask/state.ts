import type {
  QuestionEventKind,
  QuestionFieldsFragment,
  QuestionStatus,
} from "@/graphql/generated/graphql";

export type QuestionData = QuestionFieldsFragment;
export type Candidate = QuestionData["candidates"][number];

export type QuestionStreamEvent = {
  kind: QuestionEventKind;
  message: string;
  text: string;
  question?: QuestionData | null;
};

export type AnswerState = {
  status: QuestionStatus;
  step: string;
  answer: string;
  question: QuestionData | null;
  error: string | null;
};

export const INITIAL: AnswerState = {
  status: "QUEUED",
  step: "Waiting for a worker",
  answer: "",
  question: null,
  error: null,
};

/** The view state of a question read from the API (a finished one, or the start of a live one). */
export function fromQuestion(question: QuestionData): AnswerState {
  return {
    status: question.status,
    step: "",
    answer: question.answer,
    question,
    error: question.error ?? null,
  };
}

/** Fold one streamed event into the answer view. Pure, so it is unit tested and a
 * stored question renders through the same components as a live one. */
export function applyQuestionEvent(state: AnswerState, event: QuestionStreamEvent): AnswerState {
  switch (event.kind) {
    case "STATUS":
      return {
        ...state,
        status: event.message.startsWith("Writing") ? "GENERATING" : "RETRIEVING",
        step: event.message,
      };
    case "ROUTED":
      return {
        ...state,
        status: "RETRIEVING",
        step: `Router: ${event.message}`,
        question: event.question ?? state.question,
      };
    case "RETRIEVAL":
      return { ...state, status: "GENERATING", question: event.question ?? state.question };
    case "TOKEN":
      return { ...state, answer: state.answer + event.text };
    case "ANSWERED": {
      const question = event.question ?? state.question;
      return {
        ...state,
        status: "ANSWERED",
        step: "",
        question,
        answer: question?.answer || state.answer,
      };
    }
    case "FAILED":
      return {
        ...state,
        status: "FAILED",
        step: "",
        question: event.question ?? state.question,
        error: event.message,
      };
    default:
      return state;
  }
}

/** Whether the question is still being answered, so its events should be followed. */
export function isActive(status: QuestionStatus): boolean {
  return status === "QUEUED" || status === "RETRIEVING" || status === "GENERATING";
}

export type AnswerPart = { kind: "text"; text: string } | { kind: "cite"; numbers: number[] };

const CITATION = /\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\]/g;

export type Reasoning = {
  /** The model's thinking, or null when it showed none. */
  reasoning: string | null;
  /** The answer proper, without the thinking. */
  answer: string;
  /** True while the thinking has not finished yet. */
  thinking: boolean;
};

/** Separates a reasoning model's <think> block from its answer. The chat template often
 * adds the opening tag itself, so a lone closing tag also marks everything before it as
 * thinking. Mirrors strip_reasoning in the backend, which ignores citations made there. */
export function splitReasoning(text: string): Reasoning {
  const open = text.indexOf("<think>");
  const close = text.lastIndexOf("</think>");
  if (close !== -1) {
    const start = open !== -1 && open < close ? open + "<think>".length : 0;
    return {
      reasoning: text.slice(start, close).trim(),
      answer: text.slice(close + "</think>".length).replace(/^\s+/, ""),
      thinking: false,
    };
  }
  if (open !== -1) {
    return { reasoning: text.slice(open + "<think>".length).trim(), answer: text.slice(0, open), thinking: true };
  }
  return { reasoning: null, answer: text, thinking: false };
}

/** Split an answer into plain text and citation markers like [1] or [2, 3]. */
export function splitCitations(answer: string): AnswerPart[] {
  const parts: AnswerPart[] = [];
  let last = 0;
  for (const match of answer.matchAll(CITATION)) {
    const index = match.index ?? 0;
    if (index > last) parts.push({ kind: "text", text: answer.slice(last, index) });
    parts.push({ kind: "cite", numbers: match[1].split(/[,;]/).map((n) => Number(n.trim())) });
    last = index + match[0].length;
  }
  if (last < answer.length) parts.push({ kind: "text", text: answer.slice(last) });
  return parts;
}

/** The candidates that went into the prompt, by the number the answer cites them with. */
export function passageByNumber(question: QuestionData | null): Map<number, Candidate> {
  const map = new Map<number, Candidate>();
  for (const candidate of question?.candidates ?? []) {
    if (candidate.passageNumber != null) map.set(candidate.passageNumber, candidate);
  }
  return map;
}
