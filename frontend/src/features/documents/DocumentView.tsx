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
import { Button } from "@/components/ui/Button";
import { ArrowLeft, Play, Refresh } from "@/components/ui/icons";
import { DEMO } from "@/lib/demo/config";
import { SkeletonLines } from "@/components/ui/Section";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { StatusDot, type Tone } from "@/components/ui/StatusDot";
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

const GRAPH_STATUS: Record<string, { label: string; tone: Tone }> = {
  PENDING: { label: "Graph pending", tone: "neutral" },
  BUILDING: { label: "Building graph", tone: "accent" },
  READY: { label: "Graph ready", tone: "success" },
  FAILED: { label: "Graph failed", tone: "danger" },
  SKIPPED: { label: "Graph skipped", tone: "neutral" },
};

export function DocumentView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const search = useSearchParams();
  const [{ data, error }, refetch] = useQuery({ query: DocumentQuery, variables: { id } });
  const [{ fetching: reprocessing }, reprocess] = useMutation(Reprocess);
  const [refreshKey, setRefreshKey] = useState(0);
  // The demo cannot run the pipeline, but it can replay the recorded run: `replays`
  // counts the replays started (each one remounts the view), `replaying` is one running.
  const [replays, setReplays] = useState(0);
  const [replaying, setReplaying] = useState(false);

  const onFinished = useCallback(() => {
    if (DEMO) return setReplaying(false);
    refetch({ requestPolicy: "network-only" });
    setRefreshKey((k) => k + 1);
  }, [refetch]);

  if (error) return <p className="text-[13px] text-danger">{error.message}</p>;
  const doc = data?.document;
  if (data && !doc) return <p className="text-muted">Document not found.</p>;
  if (!doc) return <SkeletonLines lines={2} />;

  const run = doc.runs.find((r) => r.id === search.get("run")) ?? doc.runs[0];
  const live = DEMO ? replays > 0 : run ? run.status === "QUEUED" || run.status === "RUNNING" : false;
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

  function onReplay() {
    setReplays((n) => n + 1);
    setReplaying(true);
    showTab("pipeline");
  }

  async function onReprocess() {
    const result = await reprocess({ id });
    if (result.data) {
      router.replace(`/documents/${id}?run=${result.data.reprocessDocument.id}`);
      refetch({ requestPolicy: "network-only" });
    }
  }

  const graph = GRAPH_STATUS[doc.graphStatus];
  return (
    <div className="space-y-7">
      <header className="animate-enter space-y-4">
        <Link
          href="/"
          className="group inline-flex items-center gap-1.5 rounded-md text-[13px] text-muted transition-colors hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5 transition-transform duration-200 group-hover:-translate-x-0.5" />
          All documents
        </Link>
        <div className="min-w-0 space-y-1.5">
          <h1 className="truncate text-[22px] leading-tight font-semibold tracking-[-0.02em]">{doc.filename}</h1>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <StatusBadge status={doc.status} />
            {doc.graphStatus !== "PENDING" && (
              <StatusDot tone={graph.tone} label={graph.label} pulse={doc.graphStatus === "BUILDING"} />
            )}
            {doc.pageCount && (
              <span className="text-[13px] text-faint tabular-nums">{doc.pageCount} pages</span>
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 pt-1">
          <SegmentedControl
            kind="tabs"
            label="Document views"
            value={tab}
            onChange={showTab}
            segments={TABS.map((t) => ({
              value: t.id,
              label: t.label,
              disabled: unavailable(t.id),
              title: unavailable(t.id) ? "Available once the pipeline has built it" : undefined,
            }))}
          />
          {DEMO ? (
            <Button onClick={onReplay} disabled={replaying} className="ml-auto">
              <Play className="h-3 w-3" strokeWidth={2} />
              Replay the pipeline
            </Button>
          ) : (
            <Button onClick={onReprocess} disabled={live || reprocessing} className="ml-auto">
              <Refresh className={reprocessing ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} />
              Run pipeline again
            </Button>
          )}
        </div>
      </header>
      <div key={tab} className="animate-enter">
        {tab === "ask" && <AskPanel documentId={doc.id} graphReady={graphReady} />}
        {tab === "compare" && <ComparePanel documentId={doc.id} graphReady={graphReady} />}
        {tab === "graph" && <GraphExplorer documentId={doc.id} />}
        {tab === "pipeline" && run && (
          <section className="space-y-5">
            <p className="flex items-center gap-2 text-[13px] text-muted">
              <StatusDot tone={live ? "accent" : "neutral"} pulse={live} />
              {DEMO && live
                ? "Replaying the recorded run, with long waits shortened."
                : live
                  ? "Streaming live from the worker."
                  : "Replayed from the recorded events of this run."}
            </p>
            <PipelineView key={`${run.id}:${replays}`} runId={run.id} live={live} onFinished={onFinished} />
          </section>
        )}
        {tab === "chunks" && <ChunkExplorer key={refreshKey} documentId={doc.id} />}
      </div>
    </div>
  );
}
