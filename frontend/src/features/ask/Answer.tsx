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
    <div className="text-[15px] leading-[1.7] whitespace-pre-wrap text-foreground/90">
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
                    className="mx-0.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] bg-danger/10 px-1 align-[1px] font-mono text-[11px] text-danger line-through"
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
                  className={`mx-0.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] px-1 align-[1px] font-mono text-[11px] font-medium tabular-nums transition-all duration-150 active:scale-90 ${
                    selected
                      ? "bg-accent text-accent-contrast shadow-[0_1px_4px_-1px_var(--accent)]"
                      : "bg-accent/10 text-accent hover:-translate-y-px hover:bg-accent/20"
                  }`}
                >
                  {n}
                </button>
              );
            })}
          </span>
        ),
      )}
      {streaming && <span className="ml-0.5 inline-block h-[1.1em] w-[2px] animate-caret rounded-full bg-accent align-[-0.2em]" />}
    </div>
  );
}
