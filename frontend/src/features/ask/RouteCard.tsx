"use client";

import { MODE_LABEL, QUESTION_TYPE_LABEL } from "./modes";
import type { QuestionData } from "./state";

/** Why the question was answered the way it was: the router's choice, the question
 * type, who decided (model, rules or the reader) and the signals it saw. */
export function RouteCard({ question }: { question: QuestionData }) {
  const route = question.route;
  if (!route || route.method === "user") return null;
  const { signals } = route;
  const chips = [
    ...signals.entities.map((e) => ({ label: e, kind: "entity" })),
    ...signals.themeTerms.map((t) => ({ label: t, kind: "theme" })),
    ...signals.multiHopTerms.map((t) => ({ label: t, kind: "connection" })),
  ];
  return (
    <div className="space-y-2 rounded-xl bg-subtle/70 px-3.5 py-3 text-[13px]">
      <p className="flex flex-wrap items-center gap-x-1.5">
        <span className="inline-flex items-center gap-1.5 font-medium">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden className="text-accent">
            <path d="M2.5 8h3M5.5 8c2 0 2-4 4.5-4h3.5M5.5 8c2 0 2 4 4.5 4h3.5M11.5 2l2 2-2 2M11.5 10l2 2-2 2" />
          </svg>
          Routed to {MODE_LABEL[route.mode]}
        </span>
        {route.questionType && (
          <span className="text-faint">· {QUESTION_TYPE_LABEL[route.questionType] ?? route.questionType}</span>
        )}
        <span className="text-faint">· {route.method === "model" ? "decided by the model" : "decided by rules"}</span>
      </p>
      <p className="text-muted">{route.reason}</p>
      {chips.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 text-xs" aria-label="Signals the router saw">
          {chips.map((c) => (
            <li
              key={`${c.kind}:${c.label}`}
              title={c.kind === "entity" ? "Graph entity named in the question" : `${c.kind} wording`}
              className={`rounded-md px-1.5 py-0.5 ${
                c.kind === "entity" ? "bg-accent/10 text-accent" : "bg-surface text-muted shadow-card"
              }`}
            >
              {c.label}
            </li>
          ))}
        </ul>
      )}
      {route.error && <p className="text-xs text-warning">{route.error}</p>}
    </div>
  );
}
