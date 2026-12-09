"use client";

import { Fragment } from "react";
import { ChevronRight } from "@/components/ui/icons";
import { passageByNumber, splitCitations, splitReasoning, type Candidate, type QuestionData } from "./state";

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
  const { reasoning, answer: body, thinking } = splitReasoning(answer);
  return (
    <div className="space-y-4">
      {reasoning !== null && <Reasoning text={reasoning} thinking={thinking && streaming} />}
      {(body || !thinking) && (
        <div className="text-[15px] leading-[1.7] whitespace-pre-wrap text-foreground/90">
          {splitCitations(body).map((part, i) =>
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
          {streaming && (
            <span className="ml-0.5 inline-block h-[1.1em] w-[2px] animate-caret rounded-full bg-accent align-[-0.2em]" />
          )}
        </div>
      )}
    </div>
  );
}

/** A reasoning model's thinking, folded away like the big assistants do: one quiet line
 * that shimmers while the model thinks, and opens onto the full text. */
function Reasoning({ text, thinking }: { text: string; thinking: boolean }) {
  const words = text.split(/\s+/).filter(Boolean).length;
  return (
    <details className="group/think">
      <summary className="inline-flex cursor-pointer items-center gap-1.5 rounded-md text-[13px] text-muted transition-colors select-none hover:text-foreground">
        <svg
          width="14"
          height="14"
          viewBox="0 0 16 16"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M8 2.5v1.5M8 12v1.5M2.5 8H4M12 8h1.5M4.1 4.1l1.06 1.06M10.84 10.84l1.06 1.06M4.1 11.9l1.06-1.06M10.84 5.16l1.06-1.06" />
          <circle cx="8" cy="8" r="1.75" />
        </svg>
        {thinking ? (
          <span className="text-shimmer font-medium">Thinking</span>
        ) : (
          <span className="font-medium">Reasoning</span>
        )}
        <span className="font-mono text-[11px] text-faint tabular-nums">{words} words</span>
        <ChevronRight className="h-3.5 w-3.5 text-faint transition-transform duration-200 group-open/think:rotate-90" />
      </summary>
      <div className="mt-2.5 max-h-80 animate-fade overflow-y-auto border-l-2 border-border pl-3.5 text-[13px] leading-relaxed whitespace-pre-wrap text-muted">
        {text}
      </div>
    </details>
  );
}
