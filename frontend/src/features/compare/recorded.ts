import type { AnswerMode } from "@/graphql/generated/graphql";
import { MODES } from "../ask/modes";

type HistoryEntry = {
  id: string;
  text: string;
  mode: AnswerMode;
  comparisonId?: string | null;
  route?: { requested: AnswerMode } | null;
};

/** Comparisons found in a question history, in the order they were first asked. */
export function recordedComparisons(questions: HistoryEntry[]) {
  const byId = new Map<string, { id: string; text: string; modes: AnswerMode[] }>();
  for (const q of questions) {
    if (!q.comparisonId) continue;
    const entry = byId.get(q.comparisonId) ?? { id: q.comparisonId, text: q.text, modes: [] };
    entry.modes.push(q.route?.requested ?? q.mode);
    byId.set(q.comparisonId, entry);
  }
  return [...byId.values()].map((c) => ({
    ...c,
    modes: MODES.map((m) => m.value).filter((m) => c.modes.includes(m)),
  }));
}
