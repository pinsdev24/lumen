import type { EventKind, Stage } from "@/graphql/generated/graphql";

export type StageEvent = {
  stage: Stage;
  kind: EventKind;
  progress?: number | null;
  message: string;
  data: Record<string, unknown>;
  at: string;
};

export type StageStatus = "pending" | "running" | "done" | "skipped" | "failed";

export type StageState = {
  status: StageStatus;
  progress: number;
  message: string;
  startedAt?: string;
  finishedAt?: string;
  summary?: Record<string, unknown>;
};

export type RunState = Partial<Record<Stage, StageState>>;

const PENDING: StageState = { status: "pending", progress: 0, message: "" };

/** Fold one pipeline event into the per-stage view state. Pure, so live and replayed
 * runs render through exactly the same code. */
export function applyEvent(state: RunState, event: StageEvent): RunState {
  const current = state[event.stage] ?? PENDING;
  let next: StageState;
  switch (event.kind) {
    case "STARTED":
      next = { ...current, status: "running", progress: 0, startedAt: event.at };
      break;
    case "PROGRESS":
      next = {
        ...current,
        status: "running",
        progress: event.progress ?? current.progress,
        message: event.message || current.message,
      };
      break;
    case "COMPLETED":
      next = {
        ...current,
        status: event.data.skipped ? "skipped" : "done",
        progress: 1,
        message: "",
        finishedAt: event.at,
        summary: event.data,
      };
      break;
    case "FAILED":
      next = { ...current, status: "failed", message: event.message, finishedAt: event.at };
      break;
  }
  return { ...state, [event.stage]: next };
}

/** A stage's state, pending until its first event arrives. */
export function stageState(state: RunState, stage: Stage): StageState {
  return state[stage] ?? PENDING;
}

/** How long a finished stage took, from STARTED to COMPLETED (or FAILED). */
export function durationMs(stage: StageState): number | null {
  if (!stage.startedAt || !stage.finishedAt) return null;
  return Date.parse(stage.finishedAt) - Date.parse(stage.startedAt);
}

/** A run is over once a stage fails or the last stage reports `run_finished`. */
export function isFinished(state: RunState): boolean {
  return Object.values(state).some(
    (s) => s?.status === "failed" || (s?.summary && s.summary.run_finished === true),
  );
}
