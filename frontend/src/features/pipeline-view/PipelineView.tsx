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
import { cx } from "@/components/ui/cx";
import { Check } from "@/components/ui/icons";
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

/** The marker on the timeline: a check once done, a breathing ring while running. */
function StageMarker({ status }: { status: StageState["status"] }) {
  return (
    <span
      aria-hidden
      className={cx(
        "absolute top-[18px] left-0 flex h-4 w-4 items-center justify-center rounded-full transition-colors duration-300",
        status === "done" && "bg-success text-white",
        status === "failed" && "bg-danger text-white",
        status === "running" && "bg-surface ring-[1.5px] ring-accent",
        status === "pending" && "bg-background ring-1 ring-border-strong",
        status === "skipped" && "bg-subtle ring-1 ring-border",
      )}
    >
      {status === "done" && <Check className="h-2.5 w-2.5" strokeWidth={2.5} />}
      {status === "failed" && <span className="h-[1.5px] w-2 rounded-full bg-white" />}
      {status === "skipped" && <span className="h-px w-1.5 rounded-full bg-faint" />}
      {status === "running" && (
        <>
          <span className="absolute inset-0 animate-ping rounded-full ring-1 ring-accent/60" />
          <span className="h-1.5 w-1.5 rounded-full bg-accent" />
        </>
      )}
    </span>
  );
}

function StageCard({ stage, state, index }: { stage: Stage; state: StageState; index: number }) {
  const muted = state.status === "pending" || state.status === "skipped";
  const reached = state.status === "done" || state.status === "skipped";
  return (
    <li className="group relative pb-3 pl-8 last:pb-0">
      <span
        aria-hidden
        className={cx(
          "absolute top-[38px] bottom-0 left-[7.5px] w-px transition-colors duration-500 group-last:hidden",
          reached ? "bg-success/40" : "bg-border",
        )}
      />
      <StageMarker status={state.status} />
      <div
        className={cx(
          "rounded-2xl p-4 transition-[background-color,box-shadow] duration-300",
          muted ? "bg-transparent shadow-[0_0_0_1px_var(--border)]" : "bg-surface shadow-card",
          state.status === "running" && "shadow-raised",
        )}
      >
        <div className="flex items-start gap-3">
          <div className="min-w-0">
            <div className={cx("flex items-baseline gap-2 text-[14px] font-medium", muted && "text-muted")}>
              <span className="font-mono text-[11px] font-normal text-faint tabular-nums">
                {String(index + 1).padStart(2, "0")}
              </span>
              {STAGE_LABELS[stage]}
            </div>
            <div className="mt-0.5 truncate text-xs text-faint">{STAGE_DESCRIPTIONS[stage]}</div>
          </div>
          <span className="ml-auto shrink-0 pt-0.5 font-mono text-[11px] tabular-nums text-faint">
            {state.status === "running"
              ? state.message || `${Math.round(state.progress * 100)}%`
              : state.status === "skipped"
                ? String(state.summary?.reason ?? "skipped")
                : formatDuration(durationMs(state))}
          </span>
        </div>
        {state.status === "running" && (
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-subtle">
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-500 ease-[var(--ease-out-soft)]"
              style={{ width: `${Math.round(state.progress * 100)}%` }}
            />
          </div>
        )}
        {state.status === "failed" && <p className="mt-3 text-[13px] text-danger">{state.message}</p>}
        {state.status === "done" && state.summary && (
          <div className="mt-4 animate-fade border-t border-border pt-4">
            <StageSummary stage={stage} summary={state.summary} />
          </div>
        )}
      </div>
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
    <div className="grid gap-x-8 gap-y-10 lg:grid-cols-2">
      {LANES.map((lane, laneIndex) => {
        const done = lane.stages.filter((st) => stageState(state, st).status === "done").length;
        return (
          <section key={lane.title}>
            <h3 className="mb-4 flex items-center gap-2 text-[13px] font-medium">
              {lane.title}
              <span className="font-mono text-xs font-normal text-faint tabular-nums">
                {done}/{lane.stages.length}
              </span>
            </h3>
            <ol>
              {lane.stages.map((stage, i) => (
                <StageCard
                  key={stage}
                  stage={stage}
                  state={stageState(state, stage)}
                  index={laneIndex * LANES[0].stages.length + i}
                />
              ))}
            </ol>
          </section>
        );
      })}
    </div>
  );
}
