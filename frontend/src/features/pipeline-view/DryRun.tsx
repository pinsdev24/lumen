"use client";

import { useState } from "react";
import { useMutation, useQuery, useSubscription } from "urql";
import { graphql } from "@/graphql/generated";
import type { RunEventsSubscription, Stage } from "@/graphql/generated/graphql";
import { STAGE_LABELS, type StageState } from "./stages";

const StagesQuery = graphql(`
  query PipelineStages {
    pipelineStages
  }
`);

const StartDryRun = graphql(`
  mutation StartDryRun {
    startDryRun
  }
`);

const RunEvents = graphql(`
  subscription RunEvents($runId: ID!) {
    runEvents(runId: $runId) {
      stage
      kind
      progress
      message
      at
    }
  }
`);

type RunState = Partial<Record<Stage, StageState>>;

function reduce(state: RunState = {}, response: RunEventsSubscription): RunState {
  const { stage, kind, progress } = response.runEvents;
  const status =
    kind === "STARTED" || kind === "PROGRESS" ? "running" : kind === "COMPLETED" ? "done" : "failed";
  return { ...state, [stage]: { status, progress: progress ?? state[stage]?.progress ?? 0 } };
}

export function DryRun() {
  const [{ data: stages }] = useQuery({ query: StagesQuery });
  const [{ fetching: starting, error }, start] = useMutation(StartDryRun);
  const [runId, setRunId] = useState<string | null>(null);
  const [{ data: run }] = useSubscription(
    { query: RunEvents, variables: { runId: runId ?? "" }, pause: !runId },
    reduce,
  );

  async function onStart() {
    const result = await start({});
    if (result.data) setRunId(result.data.startDryRun);
  }

  return (
    <section className="rounded-xl border border-border p-5">
      <header className="flex items-center justify-between gap-4">
        <div>
          <h2 className="font-semibold">Pipeline dry run</h2>
          <p className="text-sm text-muted">
            Placeholder stages streamed live from the worker, through Redis and a GraphQL
            subscription.
          </p>
        </div>
        <button
          type="button"
          onClick={onStart}
          disabled={starting}
          className="shrink-0 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {starting ? "Starting…" : "Start dry run"}
        </button>
      </header>
      {error && <p className="mt-3 text-sm text-red-600">{error.message}</p>}
      <ol className="mt-5 space-y-2">
        {(stages?.pipelineStages ?? []).map((stage) => {
          const state = run?.[stage] ?? { status: "pending", progress: 0 };
          return (
            <li key={stage} className="grid grid-cols-[10rem_1fr_4rem] items-center gap-3 text-sm">
              <span className={state.status === "pending" ? "text-muted" : "font-medium"}>
                {STAGE_LABELS[stage]}
              </span>
              <span className="h-1.5 overflow-hidden rounded-full bg-border">
                <span
                  className={`block h-full transition-all ${
                    state.status === "failed" ? "bg-red-500" : "bg-accent"
                  }`}
                  style={{ width: `${Math.round(state.progress * 100)}%` }}
                />
              </span>
              <span className="text-right text-muted">{state.status}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
