"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { use, useCallback, useState } from "react";
import { useMutation, useQuery } from "urql";
import { graphql } from "@/graphql/generated";
import { AskPanel } from "@/features/ask/AskPanel";
import { ChunkExplorer } from "@/features/chunks/ChunkExplorer";
import { ComparePanel } from "@/features/compare/ComparePanel";
import { GraphExplorer } from "@/features/graph/GraphExplorer";
import { PipelineView } from "@/features/pipeline-view/PipelineView";
import { StatusBadge } from "./StatusBadge";

const DocumentQuery = graphql(`
  query DocumentOverview($id: ID!) {
    document(id: $id) {
      id
      filename
      status
      graphStatus
      pageCount
      runs {
        id
        status
        createdAt
      }
    }
  }
`);

const Reprocess = graphql(`
  mutation ReprocessDocument($id: ID!) {
    reprocessDocument(id: $id) {
      id
    }
  }
`);

type Tab = "ask" | "compare" | "graph" | "pipeline" | "chunks";

const TABS: { id: Tab; label: string }[] = [
  { id: "ask", label: "Ask" },
  { id: "compare", label: "Compare" },
  { id: "graph", label: "Graph" },
  { id: "pipeline", label: "Pipeline" },
  { id: "chunks", label: "Chunks" },
];

const GRAPH_LABEL: Record<string, string> = {
  PENDING: "graph pending",
  BUILDING: "building graph",
  READY: "graph ready",
  FAILED: "graph failed",
  SKIPPED: "graph skipped",
};

export function DocumentView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const search = useSearchParams();
  const [{ data, error }, refetch] = useQuery({ query: DocumentQuery, variables: { id } });
  const [{ fetching: reprocessing }, reprocess] = useMutation(Reprocess);
  const [refreshKey, setRefreshKey] = useState(0);

  const onFinished = useCallback(() => {
    refetch({ requestPolicy: "network-only" });
    setRefreshKey((k) => k + 1);
  }, [refetch]);

  if (error) return <p className="text-red-600">{error.message}</p>;
  const doc = data?.document;
  if (data && !doc) return <p>Document not found.</p>;
  if (!doc) return <p className="text-muted">Loading…</p>;

  const run = doc.runs.find((r) => r.id === search.get("run")) ?? doc.runs[0];
  const live = run ? run.status === "QUEUED" || run.status === "RUNNING" : false;
  const ready = doc.status === "READY";
  const graphReady = doc.graphStatus === "READY";
  const unavailable = (t: Tab) =>
    (t === "ask" && !ready) ||
    (t === "compare" && !(ready && graphReady)) || (t === "graph" && !graphReady && doc.graphStatus !== "BUILDING");
  const requested = search.get("tab") as Tab | null;
  const tab: Tab =
    requested && TABS.some((t) => t.id === requested) && !unavailable(requested)
      ? requested
      : ready
        ? "ask"
        : "pipeline";

  function showTab(next: Tab) {
    const params = new URLSearchParams(search);
    params.set("tab", next);
    router.replace(`/documents/${id}?${params}`, { scroll: false });
  }

  async function onReprocess() {
    const result = await reprocess({ id });
    if (result.data) {
      router.replace(`/documents/${id}?run=${result.data.reprocessDocument.id}`);
      refetch({ requestPolicy: "network-only" });
    }
  }

  return (
    <div className="space-y-6">
      <header className="space-y-2">
        <Link href="/" className="text-sm text-muted hover:text-foreground">
          ← All documents
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">{doc.filename}</h1>
          <StatusBadge status={doc.status} />
          {doc.graphStatus !== "PENDING" && (
            <span
              className={`rounded-full px-2 py-0.5 text-xs ${
                doc.graphStatus === "FAILED" ? "bg-red-500/10 text-red-600" : "bg-border/60 text-muted"
              }`}
            >
              {GRAPH_LABEL[doc.graphStatus]}
            </span>
          )}
          {doc.pageCount && <span className="text-sm text-muted">{doc.pageCount} pages</span>}
          <button
            type="button"
            onClick={onReprocess}
            disabled={live || reprocessing}
            className="ml-auto rounded-lg border border-border px-3 py-1.5 text-sm disabled:opacity-40"
          >
            Run pipeline again
          </button>
        </div>
      </header>
      <nav className="flex gap-1 border-b border-border" aria-label="Document views">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => showTab(t.id)}
            disabled={unavailable(t.id)}
            title={unavailable(t.id) ? "Available once the pipeline has built it" : undefined}
            className={`-mb-px border-b-2 px-4 py-2 text-sm disabled:opacity-40 ${
              tab === t.id
                ? "border-foreground font-medium"
                : "border-transparent text-muted hover:text-foreground"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>
      {tab === "ask" && <AskPanel documentId={doc.id} graphReady={graphReady} />}
      {tab === "compare" && <ComparePanel documentId={doc.id} graphReady={graphReady} />}
      {tab === "graph" && <GraphExplorer documentId={doc.id} />}
      {tab === "pipeline" && run && (
        <section className="space-y-4">
          <p className="text-sm text-muted">
            {live ? "Streaming live from the worker." : "Replayed from the recorded events of this run."}
          </p>
          <PipelineView key={run.id} runId={run.id} live={live} onFinished={onFinished} />
        </section>
      )}
      {tab === "chunks" && <ChunkExplorer key={refreshKey} documentId={doc.id} />}
    </div>
  );
}
