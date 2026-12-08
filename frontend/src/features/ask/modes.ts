import type { AnswerMode } from "@/graphql/generated/graphql";

export const MODES: { value: AnswerMode; label: string; hint: string; graph: boolean }[] = [
  { value: "AUTO", label: "Auto", hint: "The router reads the question and picks a strategy", graph: false },
  { value: "VECTOR", label: "Vector", hint: "Hybrid search over passages: best for specific facts", graph: false },
  {
    value: "GRAPH_LOCAL",
    label: "Graph: local",
    hint: "Entities and their relations: best for how things connect",
    graph: true,
  },
  {
    value: "GRAPH_GLOBAL",
    label: "Graph: global",
    hint: "Community reports: best for themes across the document",
    graph: true,
  },
  { value: "FUSED", label: "Fused", hint: "Vector and graph passages, fused with RRF", graph: true },
];

export const MODE_LABEL: Record<AnswerMode, string> = Object.fromEntries(
  MODES.map((m) => [m.value, m.label]),
) as Record<AnswerMode, string>;

export const QUESTION_TYPE_LABEL: Record<string, string> = {
  fact: "a specific fact",
  multi_hop: "connections between named things",
  theme: "themes across the document",
  mixed: "mixed or unclear",
};
