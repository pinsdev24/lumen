"use client";

import type { Candidate, QuestionData } from "./state";

const STEP_LABELS: Record<string, string> = {
  route: "Route question",
  fuse: "Fuse vector + graph",
  graph_embed_query: "Embed (graph)",
  entity_search: "Entity search",
  graph_walk: "Graph walk",
  load_communities: "Load communities",
  map: "Map over reports",
  load_chunks: "Load passages",
  embed_query: "Embed question",
  dense: "Vector search",
  keyword: "Keyword search",
  fusion: "RRF fusion",
  rerank: "Rerank",
  first_token: "First token",
  generate: "Generate answer",
};

type BarProps = { value: number | null | undefined; max: number; offset?: number; className: string };

/** A score as a small bar. `offset` shifts scores that can be negative (cross-encoder
 * logits) so the bar starts at the lowest one; the label always shows the raw score. */
function Bar({ value, max, offset = 0, className }: BarProps) {
  if (value == null || max <= 0) return <span className="text-faint">–</span>;
  return (
    <span className="mt-0.5 flex flex-col gap-1">
      <span className="font-mono text-[11px] tabular-nums">{value.toFixed(3)}</span>
      <span className="h-1 w-12 overflow-hidden rounded-full bg-subtle">
        <span
          className={`block h-full origin-left animate-grow rounded-full ${className}`}
          style={{ width: `${Math.max(4, ((value - offset) / max) * 100)}%` }}
        />
      </span>
    </span>
  );
}

function Rank({ rank }: { rank: number | null | undefined }) {
  return <span className="font-mono text-[11px] tabular-nums text-faint">{rank != null ? `#${rank}` : "–"}</span>;
}

/** Every timed step on one scale. first_token overlaps generate, so it is left out of
 * the bars and shown as a label. */
export function Timings({ question }: { question: QuestionData }) {
  const steps = question.timings.filter((t) => t.step !== "total" && t.step !== "first_token");
  const total = question.timings.find((t) => t.step === "total")?.ms ?? 0;
  const firstToken = question.timings.find((t) => t.step === "first_token")?.ms;
  const max = steps.reduce((m, s) => Math.max(m, s.ms), 0);
  return (
    <div className="space-y-2 text-xs">
      {steps.map((t) => (
        <div key={t.step} className="grid grid-cols-[8.5rem_1fr_4.5rem] items-center gap-3">
          <span className="text-muted">{STEP_LABELS[t.step] ?? t.step}</span>
          <span className="h-1.5 overflow-hidden rounded-full bg-subtle">
            <span
              className="block h-full origin-left animate-grow rounded-full bg-accent"
              style={{ width: `${max ? Math.max(1, (t.ms / max) * 100) : 0}%` }}
            />
          </span>
          <span className="text-right font-mono text-[11px] tabular-nums text-muted">{formatMs(t.ms)}</span>
        </div>
      ))}
      <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-border pt-2.5 text-faint">
        <span>Total <span className="font-mono text-foreground">{formatMs(total)}</span></span>
        {firstToken != null && <span>First token after {formatMs(firstToken)}</span>}
        {question.usage && (
          <span>
            {question.usage.inputTokens.toLocaleString()} in · {question.usage.outputTokens.toLocaleString()} out tokens
          </span>
        )}
      </div>
    </div>
  );
}

function formatMs(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}

type Props = {
  question: QuestionData;
  active: string | null;
  onSelect: (candidate: Candidate) => void;
};

/** Why each passage was (or was not) used: its rank and score from each retriever, the
 * fused rank, the cross-encoder score, and whether it went into the prompt. */
export function RetrievalInspector({ question, active, onSelect }: Props) {
  const rows = question.candidates;
  const maxDense = Math.max(0, ...rows.map((c) => c.denseScore ?? 0));
  const maxKeyword = Math.max(0, ...rows.map((c) => c.keywordScore ?? 0));
  const rerankScores = rows.map((c) => c.rerankScore).filter((s): s is number => s != null);
  const minRerank = Math.min(...rerankScores, 0);
  const maxRerank = Math.max(...rerankScores, 0) - minRerank;
  const params = question.retrievalParams as Record<string, unknown> | undefined;

  if (rows.length === 0) return <p className="text-[13px] text-muted">No candidates were found.</p>;
  if (question.mode === "FUSED") {
    return (
      <div className="space-y-3">
        <p className="text-xs leading-relaxed text-muted">
          Vector search and graph local search ran side by side. Their passages were fused with RRF
          (k = 60): a passage found by both ranks highest. The top {String(params?.top_k ?? "")} became
          numbered passages. Click a row to see it in the PDF.
        </p>
        <div className="overflow-x-auto rounded-xl bg-surface shadow-card">
          <table className="w-full text-left text-xs">
            <thead className="text-[11px] text-faint">
              <tr>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Passage</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Text</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Vector rank</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Graph rank</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">RRF</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr
                  key={c.chunkId}
                  onClick={() => onSelect(c)}
                  className={`cursor-pointer border-t border-border align-top transition-colors duration-150 hover:bg-subtle/70 ${
                    active === c.chunkId ? "bg-accent/[0.06] shadow-[inset_2px_0_0_var(--accent)]" : ""
                  } ${c.selected ? "" : "opacity-60"}`}
                >
                  <td className="px-2.5 py-2 whitespace-nowrap">
                    {c.passageNumber != null ? (
                      <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] bg-accent/10 px-1 font-mono text-[11px] font-medium text-accent">{c.passageNumber}</span>
                    ) : (
                      <span className="text-faint">not used</span>
                    )}
                    <div className="mt-1 text-faint">p. {c.pageStart}</div>
                  </td>
                  <td className="max-w-md px-3 py-2">
                    {c.headingPath.length > 0 && (
                      <div className="mb-0.5 truncate text-faint">{c.headingPath.join(" › ")}</div>
                    )}
                    <div className="line-clamp-2 text-foreground/85">{c.text}</div>
                  </td>
                  <td className="px-2.5 py-2"><Rank rank={c.vectorRank} /></td>
                  <td className="px-2.5 py-2"><Rank rank={c.graphRank} /></td>
                  <td className="px-2.5 py-2 whitespace-nowrap">
                    <Rank rank={c.fusedRank} />
                    <div className="mt-0.5 font-mono text-[11px] tabular-nums">{c.fusedScore.toFixed(4)}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
  if (question.mode !== "VECTOR") {
    return (
      <div className="space-y-3">
        <p className="text-xs leading-relaxed text-muted">
          {question.mode === "GRAPH_LOCAL"
            ? "Passages ranked by how strongly they mention the entities found from the question and support the relations walked."
            : "Passages behind the most relevant communities, ranked by the map-step scores."}{" "}
          Click a row to see it in the PDF.
        </p>
        <div className="overflow-x-auto rounded-xl bg-surface shadow-card">
          <table className="w-full text-left text-xs">
            <thead className="text-[11px] text-faint">
              <tr>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Passage</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Text</th>
                <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Graph score</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr
                  key={c.chunkId}
                  onClick={() => onSelect(c)}
                  className={`cursor-pointer border-t border-border align-top transition-colors duration-150 hover:bg-subtle/70 ${
                    active === c.chunkId ? "bg-accent/[0.06] shadow-[inset_2px_0_0_var(--accent)]" : ""
                  }`}
                >
                  <td className="px-2.5 py-2 whitespace-nowrap">
                    <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] bg-accent/10 px-1 font-mono text-[11px] font-medium text-accent">{c.passageNumber}</span>
                    <div className="mt-1 text-faint">p. {c.pageStart}</div>
                  </td>
                  <td className="max-w-md px-3 py-2">
                    {c.headingPath.length > 0 && (
                      <div className="mb-0.5 truncate text-faint">{c.headingPath.join(" › ")}</div>
                    )}
                    <div className="line-clamp-2 text-foreground/85">{c.text}</div>
                  </td>
                  <td className="px-2.5 py-2 font-mono text-[11px] tabular-nums">
                    {Number.isInteger(c.fusedScore) ? c.fusedScore : c.fusedScore.toFixed(3)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <p className="text-xs leading-relaxed text-muted">
        {rows.length} candidates from vector and keyword search, fused with RRF (k = 60)
        {question.reranker
          ? `, reranked by ${question.reranker}`
          : question.rerankerError
            ? ", not reranked (the reranker failed, see below)"
            : ", no reranker"}
        . The top{" "}
        {String(params?.top_k ?? rows.filter((c) => c.selected).length)} became numbered passages. Click a row to
        see it in the PDF.
      </p>
      {question.rerankerError && (
        <p className="rounded-lg bg-warning/10 px-3 py-2 text-xs text-warning">
          Reranker unavailable, so passages keep their fused order: {question.rerankerError}
        </p>
      )}
      <div className="overflow-x-auto rounded-xl bg-surface shadow-card">
        <table className="w-full text-left text-xs">
          <thead className="text-[11px] text-faint">
            <tr>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Passage</th>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Text</th>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Vector <span className="font-normal text-faint/70">cos</span></th>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Keyword <span className="font-normal text-faint/70">ts_rank</span></th>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">RRF</th>
              <th className="px-2.5 py-2.5 font-medium whitespace-nowrap">Rerank</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr
                key={c.chunkId}
                onClick={() => onSelect(c)}
                className={`cursor-pointer border-t border-border align-top transition-colors duration-150 hover:bg-subtle/70 ${
                  active === c.chunkId ? "bg-accent/[0.06] shadow-[inset_2px_0_0_var(--accent)]" : ""
                } ${c.selected ? "" : "opacity-60"}`}
              >
                <td className="px-2.5 py-2 whitespace-nowrap">
                  {c.passageNumber != null ? (
                    <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] bg-accent/10 px-1 font-mono text-[11px] font-medium text-accent">{c.passageNumber}</span>
                  ) : (
                    <span className="text-faint">not used</span>
                  )}
                  <div className="mt-1 text-faint">p. {c.pageStart}</div>
                </td>
                <td className="max-w-md px-3 py-2">
                  {c.headingPath.length > 0 && (
                    <div className="mb-0.5 truncate text-faint">{c.headingPath.join(" › ")}</div>
                  )}
                  <div className="line-clamp-2 text-foreground/85">{c.text}</div>
                </td>
                <td className="px-2.5 py-2">
                  <Rank rank={c.denseRank} />
                  <Bar value={c.denseScore} max={maxDense} className="bg-chart-dense" />
                </td>
                <td className="px-2.5 py-2">
                  <Rank rank={c.keywordRank} />
                  <Bar value={c.keywordScore} max={maxKeyword} className="bg-chart-keyword" />
                </td>
                <td className="px-2.5 py-2 whitespace-nowrap">
                  <Rank rank={c.fusedRank} />
                  <div className="mt-0.5 font-mono text-[11px] tabular-nums">{c.fusedScore.toFixed(4)}</div>
                </td>
                <td className="px-2.5 py-2">
                  <Rank rank={c.rerankRank} />
                  {c.rerankScore != null ? (
                    <Bar value={c.rerankScore} offset={minRerank} max={maxRerank} className="bg-chart-rerank" />
                  ) : (
                    <div className="text-faint">–</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
