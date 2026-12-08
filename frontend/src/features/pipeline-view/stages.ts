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

export const STAGE_DESCRIPTIONS: Record<Stage, string> = {
  PARSE: "Text blocks, headings and page coordinates from the PDF",
  CHUNK: "Fixed-size and structure-aware chunks, side by side",
  EMBED: "A vector per chunk, with its heading path as context",
  INDEX: "HNSW vector index and full-text index in Postgres",
  EXTRACT_GRAPH: "Entities and relations per chunk",
  RESOLVE_ENTITIES: "Merge duplicate entities",
  COMMUNITIES: "Leiden communities over the graph",
  SUMMARIZE: "A summary per community",
};

export const LANES: { title: string; stages: Stage[] }[] = [
  { title: "Vector index", stages: ["PARSE", "CHUNK", "EMBED", "INDEX"] },
  {
    title: "Knowledge graph",
    stages: ["EXTRACT_GRAPH", "RESOLVE_ENTITIES", "COMMUNITIES", "SUMMARIZE"],
  },
];
