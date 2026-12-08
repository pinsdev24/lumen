"use client";

import { useQuery, useSubscription } from "urql";
import { QuestionEvents, QuestionQuery } from "./queries";
import {
  applyQuestionEvent,
  fromQuestion,
  INITIAL,
  isActive,
  type AnswerState,
  type QuestionStreamEvent,
} from "./state";

/** A question's view state. An unfinished question streams its events (from the first
 * one, so a reload mid-answer loses nothing); a finished one is read from the API. */
export function useQuestion(questionId: string | null): AnswerState | null {
  const [{ data }] = useQuery({
    query: QuestionQuery,
    variables: { id: questionId ?? "" },
    pause: !questionId,
    requestPolicy: "network-only",
  });
  const stored = data?.question ?? null;
  const live = stored !== null && isActive(stored.status);
  const [{ data: streamed }] = useSubscription(
    { query: QuestionEvents, variables: { questionId: questionId ?? "" }, pause: !live },
    (state: AnswerState = INITIAL, response) =>
      applyQuestionEvent(state, response.questionEvents as QuestionStreamEvent),
  );
  if (!questionId || !stored) return null;
  return streamed ?? fromQuestion(stored);
}
