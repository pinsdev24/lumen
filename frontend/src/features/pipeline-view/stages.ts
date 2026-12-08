import type { Stage } from "@/graphql/generated/graphql";

export const STAGE_LABELS: Record<Stage, string> = {
  PARSE: "Parse",
  CHUNK: "Chunk",
  EMBED: "Embed",
  INDEX: "Index",
  EXTRACT_GRAPH: "Extract graph",
  RESOLVE_ENTITIES: "Resolve entities",
  COMMUNITIES: "Communities",
  SUMMARIZE: "Summarize",
};

export type StageState = { status: "pending" | "running" | "done" | "failed"; progress: number };
