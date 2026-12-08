"use client";

import { useEffect, useMemo, useRef } from "react";
import { useQuery, useSubscription } from "urql";
import { graphql } from "@/graphql/generated";
import type { Stage } from "@/graphql/generated/graphql";
import {
  applyEvent,
  durationMs,
  isFinished,
  stageState,
  type RunState,
  type StageEvent,
  type StageState,
} from "./state";
import { LANES, STAGE_DESCRIPTIONS, STAGE_LABELS } from "./stages";
import { StageSummary } from "./StageSummary";

const RunEvents = graphql(`
  subscription RunEvents($runId: ID!) {
    runEvents(runId: $runId) {
      stage
      kind
      progress
      message
      data
      at
    }
  }
`);

const RunReplay = graphql(`
  query RunReplay($runId: ID!) {
    run(id: $runId) {
      id
      status
      events {
        stage
        kind
        progress
        message
        data
        at
      }
    }
  }
`);

function formatDuration(ms: number | null): string {
  if (ms === null) return "";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

const DOT: Record<StageState["status"], string> = {
  pending: "border-border",
  running: "border-accent animate-pulse",
  done: "border-emerald-500 bg-emerald-500",
  skipped: "border-border bg-border",
  failed: "border-red-500 bg-red-500",
};

function StageCard({ stage, state }: { stage: Stage; state: StageState }) {
  const muted = state.status === "pending" || state.status === "skipped";
  return (
    <li className="relative rounded-xl border border-border p-4">
      <div className="flex items-center gap-3">
        <span aria-hidden className={`h-3 w-3 shrink-0 rounded-full border-2 ${DOT[state.status]}`} />
        <div className="min-w-0">
          <div className={`font-medium ${muted ? "text-muted" : ""}`}>{STAGE_LABELS[stage]}</div>
          <div className="truncate text-xs text-muted">{STAGE_DESCRIPTIONS[stage]}</div>
        </div>
        <span className="ml-auto shrink-0 text-xs tabular-nums text-muted">
          {state.status === "running"
            ? state.message || `${Math.round(state.progress * 100)}%`
            : state.status === "skipped"
              ? String(state.summary?.reason ?? "skipped")
              : formatDuration(durationMs(state))}
        </span>
      </div>
      {state.status === "running" && (
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-border">
          <div
            className="h-full bg-accent transition-all"
            style={{ width: `${Math.round(state.progress * 100)}%` }}
          />
        </div>
      )}
      {state.status === "failed" && <p className="mt-3 text-sm text-red-600">{state.message}</p>}
      {state.status === "done" && state.summary && (
        <div className="mt-4">
          <StageSummary stage={stage} summary={state.summary} />
        </div>
      )}
    </li>
  );
}

type Props = { runId: string; live: boolean; onFinished?: () => void };

/** Live runs stream over a subscription; finished runs replay their persisted events.
 * Both fold events through the same reducer, so they render identically. */
export function PipelineView({ runId, live, onFinished }: Props) {
  const [{ data: liveState }] = useSubscription(
    { query: RunEvents, variables: { runId }, pause: !live },
    (state: RunState = {}, response) => applyEvent(state, response.runEvents as StageEvent),
  );
  const [{ data: replay }] = useQuery({ query: RunReplay, variables: { runId }, pause: live });

  const state: RunState = useMemo(() => {
    if (live) return liveState ?? {};
    return (replay?.run?.events ?? []).reduce(
      (acc, e) => applyEvent(acc, e as StageEvent),
      {} as RunState,
    );
  }, [live, liveState, replay]);

  const notified = useRef(false);
  useEffect(() => {
    if (live && !notified.current && isFinished(state)) {
      notified.current = true;
      onFinished?.();
    }
  }, [live, state, onFinished]);

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      {LANES.map((lane) => (
        <section key={lane.title}>
          <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-muted">
            {lane.title}
          </h3>
          <ol className="space-y-3">
            {lane.stages.map((stage) => (
              <StageCard key={stage} stage={stage} state={stageState(state, stage)} />
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
