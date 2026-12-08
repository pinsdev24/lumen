"use client";

import { Fragment } from "react";
import { passageByNumber, splitCitations, type Candidate, type QuestionData } from "./state";

type Props = {
  answer: string;
  question: QuestionData | null;
  streaming: boolean;
  active: string | null;
  onCite: (candidate: Candidate) => void;
};

/** The answer with every [n] turned into a chip that opens the passage in the PDF.
 * A number that matches no passage is shown struck through instead of as a source. */
export function Answer({ answer, question, streaming, active, onCite }: Props) {
  const passages = passageByNumber(question);
  return (
    <div className="whitespace-pre-wrap leading-7">
      {splitCitations(answer).map((part, i) =>
        part.kind === "text" ? (
          <Fragment key={i}>{part.text}</Fragment>
        ) : (
          <span key={i} className="whitespace-nowrap">
            {part.numbers.map((n) => {
              const candidate = passages.get(n);
              if (!candidate) {
                return (
                  <span
                    key={n}
                    title="The model cited a passage it was not given"
                    className="mx-0.5 rounded bg-red-500/10 px-1 text-xs text-red-600 line-through"
                  >
                    {n}
                  </span>
                );
              }
              const selected = active === candidate.chunkId;
              return (
                <button
                  key={n}
                  type="button"
                  onClick={() => onCite(candidate)}
                  title={`Page ${candidate.pageStart}: ${candidate.text.slice(0, 120)}…`}
                  className={`mx-0.5 rounded px-1.5 align-baseline text-xs font-medium tabular-nums transition ${
                    selected
                      ? "bg-accent text-white"
                      : "bg-accent/15 text-accent hover:bg-accent/25"
                  }`}
                >
                  {n}
                </button>
              );
            })}
          </span>
        ),
      )}
      {streaming && <span className="ml-0.5 inline-block h-4 w-2 animate-pulse bg-accent/70 align-middle" />}
    </div>
  );
}
