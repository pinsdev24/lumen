"use client";

import { useMemo, useState } from "react";
import { useQuery } from "urql";
import { GraphCanvas, seriesColor } from "./GraphCanvas";
import { communitySlots, toGraph } from "./model";
import { DocumentGraph, EntityDetail } from "./queries";

function Swatch({ slot }: { slot: number }) {
  const dark = typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches;
  return (
    <span
      aria-hidden
      className="inline-block h-2.5 w-2.5 shrink-0 rounded-full"
      style={{ background: seriesColor(slot, dark) }}
    />
  );
}

function EntityPanel({ id, onSelect }: { id: string; onSelect: (id: string) => void }) {
  const [{ data, fetching }] = useQuery({ query: EntityDetail, variables: { id } });
  const entity = data?.entity;
  if (!entity) return <p className="text-sm text-muted">{fetching ? "Loading…" : "Entity not found."}</p>;
  return (
    <div className="space-y-4 text-sm">
      <div>
        <div className="text-xs uppercase tracking-wide text-muted">{entity.type}</div>
        <h3 className="text-base font-semibold">{entity.name}</h3>
        {entity.aliases.length > 0 && (
          <p className="text-xs text-muted">Also: {entity.aliases.join(", ")}</p>
        )}
        <p className="mt-1">{entity.description}</p>
        <p className="mt-1 text-xs text-muted">{entity.mentions} mentions</p>
      </div>
      {entity.relations.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Relations</h4>
          <ul className="space-y-1.5">
            {entity.relations.slice(0, 12).map((r) => (
              <li key={r.relation.id}>
                <button
                  type="button"
                  onClick={() => onSelect(r.other.id)}
                  className="font-medium text-accent hover:underline"
                >
                  {r.direction === "OUTGOING" ? "→" : "←"} {r.other.name}
                </button>
                <span className="text-muted"> · {r.relation.description}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {entity.sourceChunks.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted">Source passages</h4>
          <ul className="space-y-2">
            {entity.sourceChunks.slice(0, 4).map((c) => (
              <li key={c.id} className="rounded-lg border border-border p-2 text-xs">
                <div className="mb-0.5 text-muted">
                  p. {c.pageStart}
                  {c.headingPath.length > 0 ? ` · ${c.headingPath.join(" › ")}` : ""}
                </div>
                <div className="line-clamp-3">{c.text}</div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** The document's knowledge graph: entities coloured by community, relations weighted
 * by how often they were extracted, with the community reports alongside. */
export function GraphExplorer({ documentId }: { documentId: string }) {
  const [{ data, fetching, error }] = useQuery({ query: DocumentGraph, variables: { id: documentId } });
  const [selected, setSelected] = useState<string | null>(null);
  const [community, setCommunity] = useState<string | null>(null);
  const graph = data?.document?.graph;

  const slots = useMemo(() => communitySlots(graph?.communities ?? []), [graph]);
  const { nodes, links } = useMemo(() => {
    const base = toGraph(graph?.entities ?? [], graph?.relations ?? [], slots);
    if (!community) return base;
    const members = new Set(graph?.communities.find((c) => c.id === community)?.entityIds ?? []);
    return {
      nodes: base.nodes.map((n) => ({ ...n, emphasis: members.has(n.id) ? ("path" as const) : ("dim" as const) })),
      links: base.links.map((l) => ({ ...l, emphasis: members.has(l.source) && members.has(l.target) })),
    };
  }, [graph, slots, community]);

  if (error) return <p className="text-red-600">{error.message}</p>;
  if (!graph) return <p className="text-muted">{fetching ? "Loading the graph…" : "No graph."}</p>;
  if (graph.entities.length === 0) {
    return (
      <p className="text-sm text-muted">
        {data?.document?.graphStatus === "BUILDING"
          ? "The graph is being built. Watch the Pipeline tab."
          : "This document has no knowledge graph yet."}
      </p>
    );
  }

  const fine = graph.communities.filter((c) => c.level === 0 && c.size > 1).sort((a, b) => b.size - a.size);
  const coarse = graph.communities.filter((c) => c.level === 1 && c.size > 1);
  const active = graph.communities.find((c) => c.id === community);

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="min-w-0 space-y-2">
        <GraphCanvas nodes={nodes} links={links} selectedId={selected} onSelect={setSelected} height={620} />
        <p className="text-xs text-muted">
          {graph.entities.length} entities · {graph.relations.length} relations · {fine.length} communities
          {coarse.length > 0 ? ` grouped into ${coarse.length} themes` : ""}. Scroll to zoom, drag to move,
          click an entity for its relations and sources.
        </p>
      </div>
      <aside className="space-y-6">
        {selected ? (
          <div className="space-y-2">
            <button type="button" onClick={() => setSelected(null)} className="text-xs text-muted hover:text-foreground">
              ← Communities
            </button>
            <EntityPanel id={selected} onSelect={setSelected} />
          </div>
        ) : (
          <div className="space-y-3">
            <h3 className="text-sm font-semibold">Communities</h3>
            {active && (
              <div className="space-y-2 rounded-xl border border-border p-3 text-sm">
                <div className="flex items-center gap-2 font-medium">
                  <Swatch slot={slots.get(active.id) ?? -1} /> {active.title}
                </div>
                <p>{active.summary}</p>
                {active.findings.length > 0 && (
                  <ul className="list-disc space-y-1 pl-4 text-xs">
                    {active.findings.map((f, i) => (
                      <li key={i}>
                        <span className="font-medium">{f.summary}.</span> {f.explanation}
                      </li>
                    ))}
                  </ul>
                )}
                <button type="button" onClick={() => setCommunity(null)} className="text-xs text-muted hover:text-foreground">
                  Show the whole graph
                </button>
              </div>
            )}
            <ul className="space-y-1">
              {fine.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => setCommunity(c.id === community ? null : c.id)}
                    className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-border/40 ${
                      c.id === community ? "bg-border/50" : ""
                    }`}
                  >
                    <Swatch slot={slots.get(c.id) ?? -1} />
                    <span className="min-w-0 flex-1 truncate">{c.title}</span>
                    <span className="text-xs tabular-nums text-muted">{c.size}</span>
                  </button>
                </li>
              ))}
            </ul>
            {fine.length > 8 && <p className="text-xs text-muted">Gray: smaller communities.</p>}
          </div>
        )}
      </aside>
    </div>
  );
}
