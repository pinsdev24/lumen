"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "urql";
import type { AnswerMode, ChunkStrategy } from "@/graphql/generated/graphql";
import { AutoTextarea } from "@/components/ui/AutoTextarea";
import { cx } from "@/components/ui/cx";
import { Disclosure } from "@/components/ui/Disclosure";
import { ArrowUp, ArrowUpRight } from "@/components/ui/icons";
import { Kbd } from "@/components/ui/Kbd";
import { ReasoningToggle } from "@/components/ui/ReasoningToggle";
import { SectionHeader, SkeletonLines } from "@/components/ui/Section";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { documentFileUrl } from "@/lib/api";
import { DEMO } from "@/lib/demo/config";
import { RecordedQuestions } from "@/features/demo/RecordedQuestions";
import { PdfViewer, type Highlight } from "@/features/pdf/PdfViewer";
import { Answer } from "./Answer";
import { AnswerPath } from "./AnswerPath";
import { MODE_LABEL, MODES } from "./modes";
import { AskQuestion, ChatModelQuery, QuestionHistory } from "./queries";
import { RetrievalInspector, Timings } from "./RetrievalInspector";
import { RouteCard } from "./RouteCard";
import { isActive, passageByNumber, type Candidate } from "./state";
import { useQuestion } from "./useQuestion";

const SUGGESTIONS = [
  "What is this document about?",
  "What are the main conclusions?",
  "Which numbers or figures does it report?",
];

const STRATEGIES: { value: ChunkStrategy; label: string; title: string }[] = [
  { value: "STRUCTURE", label: "Structure", title: "Structure-aware chunks" },
  { value: "FIXED", label: "Fixed", title: "Fixed-size chunks" },
];

export function AskPanel({ documentId, graphReady }: { documentId: string; graphReady: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const questionId = search.get("q");
  const [text, setText] = useState("");
  const [strategy, setStrategy] = useState<ChunkStrategy>("STRUCTURE");
  const [mode, setMode] = useState<AnswerMode>("AUTO");
  const [reasoning, setReasoning] = useState(false);
  const [{ data: chat }] = useQuery({ query: ChatModelQuery });
  const canReason = chat?.chatModel.reasoning ?? false;
  const [askError, setAskError] = useState<string | null>(null);
  const [{ fetching: asking }, ask] = useMutation(AskQuestion);
  const [{ data: history }, refetchHistory] = useQuery({
    query: QuestionHistory,
    variables: { documentId },
  });
  const state = useQuestion(questionId);

  // The passage shown in the PDF: the one the reader picked, else the first cited one.
  const [picked, setPicked] = useState<{ questionId: string | null; candidate: Candidate } | null>(null);
  const [pageOverride, setPageOverride] = useState<{ key: string; page: number } | null>(null);
  const firstCited = state?.question?.citations[0]
    ? passageByNumber(state.question).get(state.question.citations[0].n)
    : undefined;
  const active =
    (picked && picked.questionId === questionId ? picked.candidate : undefined) ??
    (state?.status === "ANSWERED" ? firstCited : undefined);
  const activeKey = `${questionId}:${active?.chunkId ?? ""}`;
  const page = pageOverride && pageOverride.key === activeKey ? pageOverride.page : (active?.pageStart ?? 1);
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
    const result = await ask({ documentId, question, strategy, mode, reasoning: canReason && reasoning });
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

  const usesChunks = mode === "VECTOR" || mode === "FUSED" || mode === "AUTO";

  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,0.85fr)]">
      <div className="min-w-0 space-y-8">
        {DEMO ? (
          <>
            <RecordedQuestions
              title="Recorded questions"
              note={`Asked in Auto mode${chat ? ` with ${chat.chatModel.model}` : ""} on a laptop. Pick one to watch the router choose a strategy and the answer stream in.`}
              busy={asking}
              items={previous
                .filter((q) => !q.comparisonId)
                .map((q) => ({
                  key: q.id,
                  text: q.text,
                  meta: q.mode === "AUTO" ? "Auto" : `Auto → ${MODE_LABEL[q.mode]}`,
                  active: q.id === questionId,
                }))}
              onPick={(item) => submit(null, item.text)}
            />
            {askError && <p className="px-1 text-[13px] text-danger">{askError}</p>}
          </>
        ) : (
          <form onSubmit={submit} className="space-y-2">
            <div className="rounded-2xl bg-surface shadow-card transition-shadow duration-200 focus-within:shadow-raised">
              <AutoTextarea
                value={text}
                onChange={setText}
                placeholder="Ask a question about this document"
                maxLength={1000}
                aria-label="Question"
                className="w-full bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-6 outline-none placeholder:text-faint focus-visible:outline-none"
              />
              <div className="flex items-end gap-2 px-2.5 pt-3 pb-2.5">
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                  <SegmentedControl
                    size="sm"
                    label="Answer mode"
                    value={mode}
                    onChange={setMode}
                    segments={MODES.map((m) => {
                      const disabled = m.graph && !graphReady;
                      return {
                        value: m.value,
                        label: m.label,
                        disabled,
                        title: disabled ? "Available once the knowledge graph is built" : m.hint,
                      };
                    })}
                  />
                  <div
                    className={cx(
                      "transition-opacity duration-200",
                      usesChunks ? "opacity-100" : "pointer-events-none opacity-0",
                    )}
                    aria-hidden={!usesChunks}
                  >
                    <SegmentedControl
                      size="sm"
                      label="Chunks"
                      value={strategy}
                      onChange={setStrategy}
                      segments={STRATEGIES.map((s) => ({ value: s.value, label: s.label, title: s.title }))}
                    />
                  </div>
                  {canReason && (
                    <ReasoningToggle on={reasoning} onChange={setReasoning} model={chat?.chatModel.model} />
                  )}
                </div>
                <span className="hidden h-7 shrink-0 items-center gap-1 text-[11px] text-faint 2xl:flex">
                  <Kbd>↵</Kbd> to ask
                </span>
                <button
                  type="submit"
                  disabled={asking || !text.trim()}
                  aria-label="Ask"
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-foreground text-background transition-[transform,opacity] duration-150 active:scale-90 disabled:opacity-25"
                >
                  {asking ? (
                    <span className="h-3 w-3 animate-spin rounded-full border-[1.5px] border-current border-t-transparent" />
                  ) : (
                    <ArrowUp className="h-3.5 w-3.5" strokeWidth={2} />
                  )}
                </button>
              </div>
            </div>
            {askError && <p className="px-1 text-[13px] text-danger">{askError}</p>}
          </form>
        )}

        {!DEMO && !questionId && (
          <div className="space-y-2.5">
            <p className="text-xs text-faint">Try one of these</p>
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

        {state && (
          <article
            key={questionId}
            className="animate-enter space-y-5 rounded-2xl bg-surface p-6 shadow-card"
          >
            <header className="space-y-1.5">
              <h2 className="text-[17px] leading-snug font-semibold tracking-[-0.015em]">
                {state.question?.text ?? previous.find((q) => q.id === questionId)?.text}
              </h2>
              <p className="flex items-center gap-1.5 text-xs text-faint">
                {streaming ? (
                  <>
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                    <span className="text-muted">{state.step || "Starting"}</span>
                  </>
                ) : state.question?.model ? (
                  <>
                    <span className="font-mono text-muted">{state.question.model}</span>
                    <span>·</span>
                    <span>{state.question.provider}</span>
                    <span>·</span>
                    <span>{MODE_LABEL[state.question.mode]} retrieval</span>
                  </>
                ) : null}
              </p>
            </header>
            {state.question && <RouteCard question={state.question} />}
            {state.status === "RETRIEVING" || (state.status === "QUEUED" && !state.answer) ? (
              <SkeletonLines />
            ) : (
              <Answer
                answer={state.answer}
                question={state.question}
                streaming={streaming}
                active={active?.chunkId ?? null}
                onCite={select}
              />
            )}
            {state.error && <p className="text-[13px] text-danger">{state.error}</p>}
            {state.question && state.question.invalidCitations.length > 0 && (
              <p className="text-xs text-danger">
                The model cited passage {state.question.invalidCitations.join(", ")}, which it was not given.
                Those markers are struck through.
              </p>
            )}
            {state.question?.answerPath && (
              <Disclosure title="Answer path in the graph">
                <AnswerPath question={state.question} />
              </Disclosure>
            )}
            {state.question && state.question.candidates.length > 0 && (
              <Disclosure title="Retrieval inspector" meta={`${state.question.candidates.length} candidates`}>
                <RetrievalInspector
                  question={state.question}
                  active={active?.chunkId ?? null}
                  onSelect={select}
                />
              </Disclosure>
            )}
            {state.question && state.question.timings.length > 0 && !streaming && (
              <Disclosure title="Timings">
                <Timings question={state.question} />
              </Disclosure>
            )}
          </article>
        )}

        {!DEMO && previous.length > 0 && (
          <section>
            <SectionHeader title="Earlier questions" count={previous.length} />
            <ul className="-mx-2 space-y-0.5">
              {previous.map((q) => (
                <li key={q.id}>
                  <button
                    type="button"
                    onClick={() => open(q.id)}
                    className={cx(
                      "flex w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors",
                      q.id === questionId
                        ? "bg-subtle text-foreground"
                        : "text-muted hover:bg-subtle/70 hover:text-foreground",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{q.text}</span>
                    {q.status === "FAILED" && <span className="text-xs text-danger">Failed</span>}
                    <span className="shrink-0 text-xs text-faint">
                      {q.route?.requested === "AUTO" && q.mode !== "AUTO"
                        ? `Auto → ${MODE_LABEL[q.mode]}`
                        : MODE_LABEL[q.mode]}
                      {q.comparisonId ? " · compared" : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>

      <div className="lg:sticky lg:top-20 lg:h-[calc(100vh-6rem)]">
        <div className="h-[70vh] lg:h-full">
          <PdfViewer
            url={documentFileUrl(documentId)}
            page={page}
            onPageChange={(p) => setPageOverride({ key: activeKey, page: p })}
            highlights={highlights}
          />
        </div>
      </div>
    </div>
  );
}
