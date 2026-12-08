import type { QuestionData } from "@/features/ask/state";

export type ColumnMetrics = {
  total: number | null;
  firstToken: number | null;
  retrieval: number | null;
  inputTokens: number | null;
  outputTokens: number | null;
  passages: number;
  cited: number;
  invalid: number;
  shared: number;
};

function timing(question: QuestionData, step: string): number | null {
  return question.timings.find((t) => t.step === step)?.ms ?? null;
}

/** The numbers compared across columns. `shared` counts the passages this answer was
 * given that at least one other answer was also given. */
export function columnMetrics(question: QuestionData, others: QuestionData[]): ColumnMetrics {
  const selected = question.candidates.filter((c) => c.passageNumber != null).map((c) => c.chunkId);
  const elsewhere = new Set(
    others.flatMap((o) => o.candidates.filter((c) => c.passageNumber != null).map((c) => c.chunkId)),
  );
  const total = timing(question, "total");
  const generate = timing(question, "generate");
  return {
    total,
    firstToken: timing(question, "first_token"),
    retrieval: total != null ? Math.max(0, total - (generate ?? 0)) : null,
    inputTokens: question.usage?.inputTokens ?? null,
    outputTokens: question.usage?.outputTokens ?? null,
    passages: selected.length,
    cited: question.citations.length,
    invalid: question.invalidCitations.length,
    shared: selected.filter((id) => elsewhere.has(id)).length,
  };
}

/** Index of the best (lowest) value in a row, or -1 when there is no clear winner. */
export function bestIndex(values: (number | null)[]): number {
  const present = values.filter((v): v is number => v != null);
  if (present.length < 2) return -1;
  const min = Math.min(...present);
  const winners = values.filter((v) => v === min).length;
  return winners === 1 ? values.indexOf(min) : -1;
}
