"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "urql";
import type { AnswerMode, ChunkStrategy } from "@/graphql/generated/graphql";
import { API_BASE } from "@/lib/api";
import { PdfViewer, type Highlight } from "@/features/pdf/PdfViewer";
import { Answer } from "./Answer";
import { AnswerPath } from "./AnswerPath";
import { AskQuestion, QuestionHistory } from "./queries";
import { RetrievalInspector, Timings } from "./RetrievalInspector";
import { isActive, passageByNumber, type Candidate } from "./state";
import { useQuestion } from "./useQuestion";

const SUGGESTIONS = [
  "What is this document about?",
  "What are the main conclusions?",
  "Which numbers or figures does it report?",
];

const MODES: { value: AnswerMode; label: string; hint: string }[] = [
  { value: "VECTOR", label: "Vector", hint: "Hybrid search over passages: best for specific facts" },
  { value: "GRAPH_LOCAL", label: "Graph: local", hint: "Entities and their relations: best for how things connect" },
  { value: "GRAPH_GLOBAL", label: "Graph: global", hint: "Community reports: best for themes across the document" },
];

const MODE_LABEL: Record<AnswerMode, string> = {
  VECTOR: "vector",
  GRAPH_LOCAL: "graph local",
  GRAPH_GLOBAL: "graph global",
};

const STRATEGIES: { value: ChunkStrategy; label: string }[] = [
  { value: "STRUCTURE", label: "Structure-aware chunks" },
  { value: "FIXED", label: "Fixed-size chunks" },
];

export function AskPanel({ documentId, graphReady }: { documentId: string; graphReady: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const questionId = search.get("q");
  const [text, setText] = useState("");
  const [strategy, setStrategy] = useState<ChunkStrategy>("STRUCTURE");
  const [mode, setMode] = useState<AnswerMode>("VECTOR");
  const [askError, setAskError] = useState<string | null>(null);
  const [{ fetching: asking }, ask] = useMutation(AskQuestion);
  const [{ data: history }, refetchHistory] = useQuery({
    query: QuestionHistory,
    variables: { documentId },
  });
  const state = useQuestion(questionId);

  // The passage shown in the PDF: the one the reader picked, else the first cited one.
  const [picked, setPicked] = useState<{ questionId: string | null; candidate: Candidate } | null>(
    null,
  );
  const [pageOverride, setPageOverride] = useState<{ key: string; page: number } | null>(null);
  const firstCited = state?.question?.citations[0]
    ? passageByNumber(state.question).get(state.question.citations[0].n)
    : undefined;
  const active =
    (picked && picked.questionId === questionId ? picked.candidate : undefined) ??
    (state?.status === "ANSWERED" ? firstCited : undefined);
  const activeKey = `${questionId}:${active?.chunkId ?? ""}`;
  const page =
    pageOverride && pageOverride.key === activeKey ? pageOverride.page : (active?.pageStart ?? 1);
  const highlights = (active?.bboxes ?? []) as unknown as Highlight[];

  function select(candidate: Candidate) {
    setPicked({ questionId, candidate });
    setPageOverride(null);
  }

  function open(id: string) {
    const params = new URLSearchParams(search);
    params.set("tab", "ask");
    params.set("q", id);
    router.replace(`${pathname}?${params}`, { scroll: false });
  }

  async function submit(event: FormEvent | null, question = text) {
    event?.preventDefault();
    if (!question.trim()) return;
    setAskError(null);
    const result = await ask({ documentId, question, strategy, mode });
    if (result.error) {
      setAskError(result.error.graphQLErrors[0]?.message ?? result.error.message);
      return;
    }
    if (result.data) {
      setText("");
      open(result.data.askQuestion.id);
      refetchHistory({ requestPolicy: "network-only" });
    }
  }

  const streaming = state !== null && isActive(state.status);
  const previous = history?.document?.questions ?? [];

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.85fr)]">
      <div className="min-w-0 space-y-6">
        <form onSubmit={submit} className="space-y-2">
          <div className="flex gap-2">
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Ask a question about this document"
              maxLength={1000}
              className="min-w-0 flex-1 rounded-lg border border-border bg-transparent px-3 py-2 outline-none focus:border-accent"
            />
            <button
              type="submit"
              disabled={asking || !text.trim()}
              className="rounded-lg bg-foreground px-4 py-2 text-sm font-medium text-background disabled:opacity-40"
            >
              Ask
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="flex overflow-hidden rounded-lg border border-border" role="radiogroup" aria-label="Answer mode">
              {MODES.map((m) => {
                const disabled = m.value !== "VECTOR" && !graphReady;
                return (
                  <button
                    key={m.value}
                    type="button"
                    role="radio"
                    aria-checked={mode === m.value}
                    disabled={disabled}
                    onClick={() => setMode(m.value)}
                    title={disabled ? "Available once the knowledge graph is built" : m.hint}
                    className={`px-2.5 py-1 disabled:opacity-40 ${
                      mode === m.value ? "bg-foreground text-background" : "text-muted hover:text-foreground"
                    }`}
                  >
                    {m.label}
                  </button>
                );
              })}
            </div>
            {mode === "VECTOR" && STRATEGIES.map((s) => (
              <button
                key={s.value}
                type="button"
                onClick={() => setStrategy(s.value)}
                className={`rounded-full border px-2.5 py-1 ${
                  strategy === s.value
                    ? "border-foreground text-foreground"
                    : "border-border text-muted hover:text-foreground"
                }`}
              >
                {s.label}
              </button>
            ))}
          </div>
          {askError && <p className="text-sm text-red-600">{askError}</p>}
        </form>

        {!questionId && (
          <div className="space-y-2">
            <p className="text-sm text-muted">Try one of these:</p>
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

        {state && (
          <article className="space-y-5 rounded-xl border border-border p-5">
            <header className="space-y-1">
              <h2 className="text-lg font-semibold">{state.question?.text ?? previous.find((q) => q.id === questionId)?.text}</h2>
              <p className="text-xs text-muted">
                {streaming
                  ? state.step || "Starting"
                  : state.question?.model
                    ? `Answered by ${state.question.model} (${state.question.provider}) from ${MODE_LABEL[state.question.mode]} retrieval`
                    : ""}
              </p>
            </header>
            {state.status === "RETRIEVING" || (state.status === "QUEUED" && !state.answer) ? (
              <div className="space-y-2" aria-label="Loading">
                <div className="h-3 w-3/4 animate-pulse rounded bg-border" />
                <div className="h-3 w-2/3 animate-pulse rounded bg-border" />
              </div>
            ) : (
              <Answer
                answer={state.answer}
                question={state.question}
                streaming={streaming}
                active={active?.chunkId ?? null}
                onCite={select}
              />
            )}
            {state.error && <p className="text-sm text-red-600">{state.error}</p>}
            {state.question && state.question.invalidCitations.length > 0 && (
              <p className="text-xs text-red-600">
                The model cited passage {state.question.invalidCitations.join(", ")}, which it was not
                given. Those markers are struck through.
              </p>
            )}
            {state.question?.answerPath && (
              <details open className="space-y-3">
                <summary className="cursor-pointer text-sm font-semibold">Answer path in the graph</summary>
                <AnswerPath question={state.question} />
              </details>
            )}
            {state.question && state.question.candidates.length > 0 && (
              <details open className="group space-y-3">
                <summary className="cursor-pointer text-sm font-semibold">Retrieval inspector</summary>
                <RetrievalInspector
                  question={state.question}
                  active={active?.chunkId ?? null}
                  onSelect={select}
                />
              </details>
            )}
            {state.question && state.question.timings.length > 0 && !streaming && (
              <details open className="space-y-3">
                <summary className="cursor-pointer text-sm font-semibold">Timings</summary>
                <Timings question={state.question} />
              </details>
            )}
          </article>
        )}

        {previous.length > 0 && (
          <section className="space-y-2">
            <h3 className="text-sm font-semibold text-muted">Earlier questions</h3>
            <ul className="space-y-1">
              {previous.map((q) => (
                <li key={q.id}>
                  <button
                    type="button"
                    onClick={() => open(q.id)}
                    className={`w-full truncate rounded-lg px-3 py-1.5 text-left text-sm hover:bg-border/40 ${
                      q.id === questionId ? "bg-border/50" : ""
                    }`}
                  >
                    {q.text}
                    {q.mode !== "VECTOR" && <span className="ml-2 text-xs text-muted">{MODE_LABEL[q.mode]}</span>}
                    {q.status === "FAILED" && <span className="ml-2 text-xs text-red-600">failed</span>}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      <div className="lg:sticky lg:top-6 lg:h-[calc(100vh-3rem)]">
        <div className="h-[70vh] lg:h-full">
          <PdfViewer
            url={`${API_BASE}/api/documents/${documentId}/file`}
            page={page}
            onPageChange={(p) => setPageOverride({ key: activeKey, page: p })}
            highlights={highlights}
          />
        </div>
      </div>
    </div>
  );
}
