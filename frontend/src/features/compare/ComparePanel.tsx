"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "urql";
import type { AnswerMode } from "@/graphql/generated/graphql";
import { Answer } from "@/features/ask/Answer";
import { MODE_LABEL, MODES } from "@/features/ask/modes";
import { RouteCard } from "@/features/ask/RouteCard";
import { isActive, type AnswerState, type Candidate, type QuestionData } from "@/features/ask/state";
import { useQuestion } from "@/features/ask/useQuestion";
import { bestIndex, columnMetrics, type ColumnMetrics } from "./metrics";
import { CompareQuestion, ComparisonQuery } from "./queries";

const SUGGESTIONS = [
  "What are the main themes of this document?",
  "How are the main topics in this document connected?",
  "Which figures or dates does the document give?",
];

const DEFAULT_MODES: AnswerMode[] = ["VECTOR", "GRAPH_LOCAL", "GRAPH_GLOBAL"];

type Column = { id: string; requested: AnswerMode };

export function ComparePanel({ documentId, graphReady }: { documentId: string; graphReady: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const comparisonId = search.get("c");
  const [text, setText] = useState("");
  const [modes, setModes] = useState<AnswerMode[]>(DEFAULT_MODES);
  const [error, setError] = useState<string | null>(null);
  const [{ fetching }, compare] = useMutation(CompareQuestion);
  const [{ data }] = useQuery({
    query: ComparisonQuery,
    variables: { id: comparisonId ?? "" },
    pause: !comparisonId,
  });
  const comparison = data?.comparison ?? null;
  const columns: Column[] =
    comparison?.questions.map((q) => ({
      id: q.id,
      requested: (q.route?.requested ?? q.mode) as AnswerMode,
    })) ?? [];

  function toggle(mode: AnswerMode) {
    setModes((current) =>
      current.includes(mode) ? current.filter((m) => m !== mode) : [...current, mode].slice(-4),
    );
  }

  async function submit(event: FormEvent | null, question = text) {
    event?.preventDefault();
    if (!question.trim()) return;
    setError(null);
    const ordered = MODES.map((m) => m.value).filter((m) => modes.includes(m));
    const result = await compare({ documentId, question, modes: ordered, strategy: "STRUCTURE" });
    if (result.error) {
      setError(result.error.graphQLErrors[0]?.message ?? result.error.message);
      return;
    }
    if (result.data) {
      setText("");
      const params = new URLSearchParams(search);
      params.set("tab", "compare");
      params.set("c", result.data.compareQuestion.id);
      router.replace(`${pathname}?${params}`, { scroll: false });
    }
  }

  if (!graphReady) {
    return (
      <p className="text-sm text-muted">
        Compare mode runs vector and graph strategies side by side, so it needs the knowledge graph. It
        becomes available when the graph stages finish.
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <form onSubmit={submit} className="space-y-2">
        <div className="flex gap-2">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ask one question, answered by each strategy side by side"
            maxLength={1000}
            className="min-w-0 flex-1 rounded-lg border border-border bg-transparent px-3 py-2 outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={fetching || !text.trim() || modes.length < 2}
            className="rounded-lg bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-40"
          >
            Compare
          </button>
        </div>
        <fieldset className="flex flex-wrap items-center gap-2 text-xs">
          <legend className="sr-only">Strategies to compare (2 to 4)</legend>
          <span className="text-muted">Compare 2 to 4:</span>
          {MODES.map((m) => (
            <label
              key={m.value}
              title={m.hint}
              className={`flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 ${
                modes.includes(m.value) ? "border-foreground text-foreground" : "border-border text-muted"
              }`}
            >
              <input
                type="checkbox"
                checked={modes.includes(m.value)}
                onChange={() => toggle(m.value)}
                className="accent-current"
              />
              {m.label}
            </label>
          ))}
        </fieldset>
        {error && <p className="text-sm text-red-600">{error}</p>}
      </form>

      {!comparisonId && (
        <div className="space-y-2">
          <p className="text-sm text-muted">
            Each strategy answers in its own job, so latency and tokens are measured independently. Try:
          </p>
          <div className="flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => submit(null, s)}
                className="rounded-lg border border-border px-3 py-1.5 text-sm hover:border-accent"
              >
                {s}
              </button>
            ))}
          </div>
        </div>
      )}

      {comparison && (
        <>
          <h2 className="text-lg font-semibold">{comparison.questions[0]?.text}</h2>
          <Columns key={comparison.id} columns={columns} />
        </>
      )}
    </div>
  );
}

/** One hook call per column needs a fixed number of hooks: comparisons have 2 to 4
 * columns, so four slots are always called and unused ones stay paused. */
function Columns({ columns }: { columns: Column[] }) {
  const states = [
    useQuestion(columns[0]?.id ?? null),
    useQuestion(columns[1]?.id ?? null),
    useQuestion(columns[2]?.id ?? null),
    useQuestion(columns[3]?.id ?? null),
  ].slice(0, columns.length);
  const done = states.every((s) => s && !isActive(s.status));
  const questions = states.map((s) => s?.question ?? null);
  return (
    <div className="space-y-6">
      <div className={`grid gap-4 ${columns.length >= 3 ? "lg:grid-cols-3" : "lg:grid-cols-2"} ${columns.length === 4 ? "xl:grid-cols-4" : ""}`}>
        {columns.map((column, i) => (
          <CompareColumn key={column.id} column={column} state={states[i]} />
        ))}
      </div>
      {done && questions.every((q): q is QuestionData => q !== null) && (
        <Summary columns={columns} questions={questions} />
      )}
    </div>
  );
}

function CompareColumn({ column, state }: { column: Column; state: AnswerState | null }) {
  const [picked, setPicked] = useState<Candidate | null>(null);
  const question = state?.question ?? null;
  const streaming = state !== null && isActive(state.status);
  const chosen = question && column.requested === "AUTO" && question.mode !== "AUTO" ? question.mode : null;
  return (
    <article className="min-w-0 space-y-3 rounded-xl border border-border p-4">
      <header className="space-y-0.5">
        <h3 className="font-semibold">
          {MODE_LABEL[column.requested]}
          {chosen && <span className="font-normal text-muted"> → {MODE_LABEL[chosen]}</span>}
        </h3>
        <p className="text-xs text-muted">{streaming ? state?.step || "Waiting for a worker" : question?.model ?? ""}</p>
      </header>
      {question && column.requested === "AUTO" && <RouteCard question={question} />}
      {!state || (streaming && !state.answer) ? (
        <div className="space-y-2" aria-label="Loading">
          <div className="h-3 w-3/4 animate-pulse rounded bg-border" />
          <div className="h-3 w-2/3 animate-pulse rounded bg-border" />
        </div>
      ) : (
        <Answer
          answer={state.answer}
          question={question}
          streaming={streaming}
          active={picked?.chunkId ?? null}
          onCite={(c) => setPicked((p) => (p?.chunkId === c.chunkId ? null : c))}
        />
      )}
      {state?.error && <p className="text-sm text-red-600">{state.error}</p>}
      {picked && (
        <blockquote className="space-y-1 rounded-lg bg-border/30 px-3 py-2 text-xs">
          <div className="text-muted">
            [{picked.passageNumber}] p. {picked.pageStart}
            {picked.headingPath.length > 0 && ` · ${picked.headingPath.join(" › ")}`}
          </div>
          <p className="line-clamp-6">{picked.text}</p>
        </blockquote>
      )}
    </article>
  );
}

type Row = {
  label: string;
  values: (number | null)[];
  format: (v: number) => string;
  lowerIsBetter?: boolean;
};

function formatMs(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

/** The measured differences, one row per metric. The best value in a timing or cost
 * row is marked in bold (lower is better there); counts are shown plain. */
function Summary({ columns, questions }: { columns: Column[]; questions: QuestionData[] }) {
  const metrics: ColumnMetrics[] = questions.map((q, i) =>
    columnMetrics(q, questions.filter((_, j) => j !== i)),
  );
  const pick = (key: keyof ColumnMetrics) => metrics.map((m) => m[key]);
  const count = (v: number) => v.toLocaleString();
  const rows: Row[] = [
    { label: "Total time", values: pick("total"), format: formatMs, lowerIsBetter: true },
    { label: "Retrieval (before writing)", values: pick("retrieval"), format: formatMs, lowerIsBetter: true },
    { label: "First token", values: pick("firstToken"), format: formatMs, lowerIsBetter: true },
    { label: "Input tokens", values: pick("inputTokens"), format: count, lowerIsBetter: true },
    { label: "Output tokens", values: pick("outputTokens"), format: count },
    { label: "Passages given", values: pick("passages"), format: count },
    { label: "Passages cited", values: pick("cited"), format: count },
    { label: "Invalid citations", values: pick("invalid"), format: count },
    { label: "Passages shared with another answer", values: pick("shared"), format: count },
  ];
  return (
    <section className="space-y-2">
      <h3 className="text-sm font-semibold">Side by side</h3>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-left text-sm">
          <thead className="bg-border/40 text-xs text-muted">
            <tr>
              <th className="px-3 py-2 font-medium">Metric</th>
              {columns.map((c, i) => (
                <th key={c.id} className="px-3 py-2 text-right font-medium">
                  {MODE_LABEL[c.requested]}
                  {c.requested === "AUTO" && questions[i].mode !== "AUTO" && ` → ${MODE_LABEL[questions[i].mode]}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const best = row.lowerIsBetter ? bestIndex(row.values) : -1;
              return (
                <tr key={row.label} className="border-t border-border">
                  <th scope="row" className="px-3 py-2 text-left font-normal text-muted">{row.label}</th>
                  {row.values.map((v, i) => (
                    <td key={columns[i].id} className={`px-3 py-2 text-right tabular-nums ${i === best ? "font-semibold" : ""}`}>
                      {v == null ? "–" : row.format(v)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">Bold: the lowest time or input cost. Global search counts its map step in input tokens.</p>
    </section>
  );
}
