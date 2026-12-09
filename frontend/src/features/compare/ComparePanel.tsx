"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "urql";
import type { AnswerMode } from "@/graphql/generated/graphql";
import { Button } from "@/components/ui/Button";
import { AutoTextarea } from "@/components/ui/AutoTextarea";
import { cx } from "@/components/ui/cx";
import { ArrowUpRight, Check } from "@/components/ui/icons";
import { ReasoningToggle } from "@/components/ui/ReasoningToggle";
import { SectionHeader, SkeletonLines } from "@/components/ui/Section";
import { StatusDot } from "@/components/ui/StatusDot";
import { Answer } from "@/features/ask/Answer";
import { MODE_LABEL, MODES } from "@/features/ask/modes";
import { RouteCard } from "@/features/ask/RouteCard";
import { isActive, type AnswerState, type Candidate, type QuestionData } from "@/features/ask/state";
import { useQuestion } from "@/features/ask/useQuestion";
import { bestIndex, columnMetrics, type ColumnMetrics } from "./metrics";
import { ChatModelQuery, QuestionHistory } from "@/features/ask/queries";
import { RecordedQuestions } from "@/features/demo/RecordedQuestions";
import { DEMO } from "@/lib/demo/config";
import { CompareQuestion, ComparisonQuery } from "./queries";
import { recordedComparisons } from "./recorded";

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
  const [reasoning, setReasoning] = useState(false);
  const [{ data: chat }] = useQuery({ query: ChatModelQuery });
  const canReason = chat?.chatModel.reasoning ?? false;
  const [{ fetching }, compare] = useMutation(CompareQuestion);
  const [{ data }] = useQuery({
    query: ComparisonQuery,
    variables: { id: comparisonId ?? "" },
    pause: !comparisonId,
  });
  const comparison = data?.comparison ?? null;
  // The demo lists the recorded comparisons, read from the document's question history.
  const [{ data: history }] = useQuery({ query: QuestionHistory, variables: { documentId }, pause: !DEMO });
  const recorded = recordedComparisons(history?.document?.questions ?? []);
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

  async function submit(event: FormEvent | null, question = text, chosen = modes) {
    event?.preventDefault();
    if (!question.trim()) return;
    setError(null);
    const ordered = MODES.map((m) => m.value).filter((m) => chosen.includes(m));
    const result = await compare({
      documentId,
      question,
      modes: ordered,
      strategy: "STRUCTURE",
      reasoning: canReason && reasoning,
    });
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
      <p className="max-w-lg text-[13px] leading-relaxed text-muted">
        Compare mode runs vector and graph strategies side by side, so it needs the knowledge graph. It
        becomes available when the graph stages finish.
      </p>
    );
  }

  return (
    <div className="space-y-8">
      {DEMO ? (
        <>
          <RecordedQuestions
            title="Recorded comparisons"
            note="Each strategy answered in its own job, so the columns stream, and are timed, independently."
            busy={fetching}
            items={recorded.map((c) => ({
              key: c.id,
              text: c.text,
              meta: c.modes.map((m) => MODE_LABEL[m]).join(" · "),
              active: c.id === comparisonId,
            }))}
            onPick={(item) => {
              const picked = recorded.find((c) => c.id === item.key);
              if (picked) submit(null, picked.text, picked.modes);
            }}
          />
          {error && <p className="px-1 text-[13px] text-danger">{error}</p>}
        </>
      ) : (
        <form onSubmit={submit} className="space-y-2">
          <div className="rounded-2xl bg-surface shadow-card transition-shadow duration-200 focus-within:shadow-raised">
            <AutoTextarea
              value={text}
              onChange={setText}
              placeholder="Ask one question, answered by each strategy side by side"
              maxLength={1000}
              aria-label="Question to compare"
              className="w-full bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-6 outline-none placeholder:text-faint focus-visible:outline-none"
            />
            <div className="flex flex-wrap items-center gap-1.5 px-2.5 pt-3 pb-2.5">
              <fieldset className="flex flex-wrap items-center gap-1.5">
                <legend className="sr-only">Strategies to compare (2 to 4)</legend>
                {MODES.map((m) => {
                  const on = modes.includes(m.value);
                  return (
                    <label
                      key={m.value}
                      title={m.hint}
                      className={cx(
                        "flex h-6 cursor-pointer items-center gap-1.5 rounded-lg px-2 text-xs font-medium transition-all duration-150 select-none active:scale-95",
                        "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent/50",
                        on ? "bg-foreground text-background" : "bg-subtle text-muted hover:text-foreground",
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={on}
                        onChange={() => toggle(m.value)}
                        className="sr-only"
                      />
                      <Check
                        className={cx(
                          "h-3 w-3 transition-all duration-200",
                          on ? "w-3 opacity-100" : "-ml-1.5 w-0 opacity-0",
                        )}
                        strokeWidth={2}
                      />
                      {m.label}
                    </label>
                  );
                })}
              </fieldset>
              <span className="ml-1 text-[11px] text-faint">{modes.length} of 2–4</span>
              {canReason && (
                <ReasoningToggle
                  size="sm"
                  on={reasoning}
                  onChange={setReasoning}
                  model={chat?.chatModel.model}
                />
              )}
              <Button
                type="submit"
                variant="primary"
                size="sm"
                disabled={fetching || !text.trim() || modes.length < 2}
                className="ml-auto"
              >
                Compare
              </Button>
            </div>
          </div>
          {error && <p className="px-1 text-[13px] text-danger">{error}</p>}
        </form>
      )}

      {!DEMO && !comparisonId && (
        <div className="space-y-2.5">
          <p className="text-xs text-faint">
            Each strategy answers in its own job, so latency and tokens are measured independently. Try:
          </p>
          <div className="flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => submit(null, s)}
                className="group inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1.5 text-[13px] text-muted shadow-card transition-all duration-150 hover:text-foreground hover:shadow-raised active:scale-[0.98]"
              >
                {s}
                <ArrowUpRight className="h-3 w-3 text-faint transition-transform duration-200 group-hover:translate-x-px group-hover:-translate-y-px group-hover:text-foreground" />
              </button>
            ))}
          </div>
        </div>
      )}

      {comparison && (
        <div key={comparison.id} className="animate-enter space-y-4">
          <h2 className="text-[17px] leading-snug font-semibold tracking-[-0.015em]">
            {comparison.questions[0]?.text}
          </h2>
          <Columns columns={columns} />
        </div>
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
    <div className="space-y-8">
      <div
        className={`grid gap-3 ${columns.length >= 3 ? "lg:grid-cols-3" : "lg:grid-cols-2"} ${columns.length === 4 ? "xl:grid-cols-4" : ""}`}
      >
        {columns.map((column, i) => (
          <CompareColumn key={column.id} column={column} state={states[i]} index={i} />
        ))}
      </div>
      {done && questions.every((q): q is QuestionData => q !== null) && (
        <Summary columns={columns} questions={questions} />
      )}
    </div>
  );
}

function CompareColumn({
  column,
  state,
  index,
}: {
  column: Column;
  state: AnswerState | null;
  index: number;
}) {
  const [picked, setPicked] = useState<Candidate | null>(null);
  const question = state?.question ?? null;
  const streaming = state !== null && isActive(state.status);
  const chosen = question && column.requested === "AUTO" && question.mode !== "AUTO" ? question.mode : null;
  return (
    <article
      className="flex min-w-0 animate-enter flex-col gap-4 rounded-2xl bg-surface p-5 shadow-card"
      style={{ animationDelay: `${index * 60}ms` }}
    >
      <header className="space-y-1">
        <h3 className="flex items-center gap-1.5 text-[14px] font-semibold">
          {MODE_LABEL[column.requested]}
          {chosen && <span className="font-normal text-faint">→ {MODE_LABEL[chosen]}</span>}
        </h3>
        <p className="flex items-center gap-1.5 text-xs text-faint">
          {streaming ? (
            <StatusDot
              tone="accent"
              pulse
              label={state?.step || "Waiting for a worker"}
              className="text-xs"
            />
          ) : (
            <span className="font-mono">{question?.model ?? ""}</span>
          )}
        </p>
      </header>
      {question && column.requested === "AUTO" && <RouteCard question={question} />}
      {!state || (streaming && !state.answer) ? (
        <SkeletonLines />
      ) : (
        <Answer
          answer={state.answer}
          question={question}
          streaming={streaming}
          active={picked?.chunkId ?? null}
          onCite={(c) => setPicked((p) => (p?.chunkId === c.chunkId ? null : c))}
        />
      )}
      {state?.error && <p className="text-[13px] text-danger">{state.error}</p>}
      {picked && (
        <blockquote
          key={picked.chunkId}
          className="mt-auto animate-enter space-y-1 rounded-xl bg-subtle/70 px-3.5 py-3 text-xs"
        >
          <div className="text-faint">
            <span className="font-mono text-accent">{picked.passageNumber}</span> · p. {picked.pageStart}
            {picked.headingPath.length > 0 && ` · ${picked.headingPath.join(" › ")}`}
          </div>
          <p className="line-clamp-6 leading-relaxed text-muted">{picked.text}</p>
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
    columnMetrics(
      q,
      questions.filter((_, j) => j !== i),
    ),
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
    <section className="animate-enter">
      <SectionHeader title="Side by side" />
      <div className="overflow-x-auto rounded-2xl bg-surface shadow-card">
        <table className="w-full text-left text-[13px]">
          <thead className="text-xs text-faint">
            <tr>
              <th className="px-4 py-2.5 font-medium">Metric</th>
              {columns.map((c, i) => (
                <th key={c.id} className="px-4 py-2.5 text-right font-medium">
                  {MODE_LABEL[c.requested]}
                  {c.requested === "AUTO" &&
                    questions[i].mode !== "AUTO" &&
                    ` → ${MODE_LABEL[questions[i].mode]}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const best = row.lowerIsBetter ? bestIndex(row.values) : -1;
              return (
                <tr key={row.label} className="border-t border-border transition-colors hover:bg-subtle/50">
                  <th scope="row" className="px-4 py-2.5 text-left font-normal text-muted">
                    {row.label}
                  </th>
                  {row.values.map((v, i) => (
                    <td
                      key={columns[i].id}
                      className={cx(
                        "px-4 py-2.5 text-right font-mono text-xs tabular-nums",
                        i === best ? "font-semibold text-foreground" : "text-muted",
                      )}
                    >
                      {i === best && (
                        <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-success align-middle" />
                      )}
                      {v == null ? "–" : row.format(v)}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 flex items-center gap-1.5 text-xs text-faint">
        <span className="inline-block h-1.5 w-1.5 rounded-full bg-success" />
        The lowest time or input cost. Global search counts its map step in input tokens.
      </p>
    </section>
  );
}
