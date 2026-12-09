"use client";

import { useMemo } from "react";
import { GraphCanvas, type GraphLink, type GraphNode } from "@/features/graph/GraphCanvas";
import type { QuestionData } from "./state";

/** The part of the knowledge graph a graph answer used: for local search, the entities
 * found from the question (ringed), their neighbours and the relations walked; for
 * global search, the community reports and the points the map step kept. */
export function AnswerPath({ question }: { question: QuestionData }) {
  const path = question.answerPath;
  const { nodes, links } = useMemo(() => {
    const entities = path?.entities ?? [];
    const nodes: GraphNode[] = entities.map((e) => ({
      id: e.id,
      label: e.name,
      group: e.seed ? 0 : -1,
      size: e.seed ? 4 : 2,
      emphasis: e.seed ? "seed" : undefined,
    }));
    const links: GraphLink[] = (path?.relations ?? []).map((r) => ({
      source: r.sourceId,
      target: r.targetId,
      weight: r.weight,
    }));
    return { nodes, links };
  }, [path]);

  if (!path) return null;
  return (
    <div className="space-y-4">
      {nodes.length > 0 && (
        <div className="space-y-2">
          <GraphCanvas nodes={nodes} links={links} height={340} />
          <p className="text-xs leading-relaxed text-faint">
            Blue, ringed: the {path.entities.filter((e) => e.seed).length} entities nearest to the question
            (Neo4j vector index). Gray: neighbours reached through the {path.relations.length} strongest
            relations.
          </p>
        </div>
      )}
      {path.communities.length > 0 && (
        <ul className="space-y-2 text-[13px]">
          {path.communities.map((c) => (
            <li key={c.id} className={`rounded-xl bg-subtle/60 p-3.5 ${c.relevance > 0 ? "" : "opacity-60"}`}>
              <div className="flex items-baseline gap-2">
                <span className="font-medium">{c.title}</span>
                <span className="ml-auto font-mono text-[11px] tabular-nums text-faint">
                  {question.mode === "GRAPH_GLOBAL" ? `relevance ${c.relevance}` : `level ${c.level}`}
                </span>
              </div>
              {c.points.length > 0 ? (
                <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-muted marker:text-faint">
                  {c.points.map((p, i) => (
                    <li key={i}>{p}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1.5 text-xs leading-relaxed text-muted">{c.summary}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
