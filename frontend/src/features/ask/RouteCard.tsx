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
    <div className="space-y-2 rounded-lg border border-border bg-border/20 px-3 py-2.5 text-sm">
      <p>
        <span className="font-medium">Router chose {MODE_LABEL[route.mode]}</span>
        {route.questionType && (
          <span className="text-muted"> · {QUESTION_TYPE_LABEL[route.questionType] ?? route.questionType}</span>
        )}
        <span className="text-muted"> · {route.method === "model" ? "decided by the model" : "decided by rules"}</span>
      </p>
      <p className="text-muted">{route.reason}</p>
      {chips.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 text-xs" aria-label="Signals the router saw">
          {chips.map((c) => (
            <li
              key={`${c.kind}:${c.label}`}
              title={c.kind === "entity" ? "Graph entity named in the question" : `${c.kind} wording`}
              className={`rounded-full px-2 py-0.5 ${
                c.kind === "entity" ? "bg-accent/15 text-accent" : "bg-border/70 text-muted"
              }`}
            >
              {c.label}
            </li>
          ))}
        </ul>
      )}
      {route.error && <p className="text-xs text-amber-700 dark:text-amber-400">{route.error}</p>}
    </div>
  );
}
