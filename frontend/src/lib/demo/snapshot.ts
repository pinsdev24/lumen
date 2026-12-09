import { BASE_PATH } from "./config";

export type RecordedEvent = { t: number; event: Record<string, unknown> };

export type DemoDocument = {
  id: string;
  filename: string;
  runId: string;
  questions: { id: string; text: string }[];
  comparisons: { id: string; text: string; modes: string[]; questionIds: string[] }[];
};

/** Written by `make demo-snapshot` (backend/app/demo/snapshot.py). */
export type Snapshot = {
  version: number;
  recordedAt: string;
  documents: DemoDocument[];
  /** Operation name, then variablesKey(variables), then the recorded `data`. */
  responses: Record<string, Record<string, Record<string, unknown>>>;
  /** Every event of each recorded answer, with its time in ms since it was asked. */
  questionEvents: Record<string, RecordedEvent[]>;
};

export const SNAPSHOT_VERSION = 1;

/** The key of a recorded response: JSON with sorted keys and no spaces, the same string
 * Python's json.dumps(sort_keys=True, separators=(",", ":")) writes in the recorder. */
export function variablesKey(variables: unknown): string {
  return JSON.stringify(sortKeys(variables ?? {}));
}

function sortKeys(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortKeys);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value as object)
        .sort()
        .map((k) => [k, sortKeys((value as Record<string, unknown>)[k])]),
    );
  }
  return value;
}

let pending: Promise<Snapshot> | null = null;

export function loadSnapshot(): Promise<Snapshot> {
  pending ??= fetch(`${BASE_PATH}/demo/snapshot.json`)
    .then((response) => {
      if (!response.ok) throw new Error(`The demo snapshot could not be loaded (${response.status}).`);
      return response.json() as Promise<Snapshot>;
    })
    .then((snapshot) => {
      if (snapshot.version !== SNAPSHOT_VERSION) {
        throw new Error(`Demo snapshot version ${snapshot.version} is not supported.`);
      }
      return snapshot;
    })
    .catch((error: unknown) => {
      pending = null;
      throw error;
    });
  return pending;
}
