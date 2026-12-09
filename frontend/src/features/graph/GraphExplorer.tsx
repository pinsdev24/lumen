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
  if (!entity) return <p className="text-[13px] text-muted">{fetching ? "Loading…" : "Entity not found."}</p>;
  return (
    <div className="animate-enter space-y-5 text-[13px]">
      <div>
        <div className="font-mono text-[11px] tracking-wide text-faint uppercase">{entity.type}</div>
        <h3 className="mt-0.5 text-[16px] font-semibold tracking-[-0.01em]">{entity.name}</h3>
        {entity.aliases.length > 0 && (
          <p className="text-xs text-faint">Also: {entity.aliases.join(", ")}</p>
        )}
        <p className="mt-2 leading-relaxed text-foreground/85">{entity.description}</p>
        <p className="mt-1.5 font-mono text-[11px] text-faint">{entity.mentions} mentions</p>
      </div>
      {entity.relations.length > 0 && (
        <div>
          <h4 className="mb-2 text-xs font-medium text-muted">Relations</h4>
          <ul className="space-y-1.5">
            {entity.relations.slice(0, 12).map((r) => (
              <li key={r.relation.id}>
                <button
                  type="button"
                  onClick={() => onSelect(r.other.id)}
                  className="font-medium text-accent underline-offset-2 hover:underline"
                >
                  {r.direction === "OUTGOING" ? "→" : "←"} {r.other.name}
                </button>
                <span className="text-faint"> · {r.relation.description}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {entity.sourceChunks.length > 0 && (
        <div>
          <h4 className="mb-2 text-xs font-medium text-muted">Source passages</h4>
          <ul className="space-y-2">
            {entity.sourceChunks.slice(0, 4).map((c) => (
              <li key={c.id} className="rounded-xl bg-subtle/60 p-3 text-xs">
                <div className="mb-1 text-faint">
                  p. {c.pageStart}
                  {c.headingPath.length > 0 ? ` · ${c.headingPath.join(" › ")}` : ""}
                </div>
                <div className="line-clamp-3 leading-relaxed text-muted">{c.text}</div>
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

  if (error) return <p className="text-[13px] text-danger">{error.message}</p>;
  if (!graph) return <p className="text-muted">{fetching ? "Loading the graph…" : "No graph."}</p>;
  if (graph.entities.length === 0) {
    return (
      <p className="text-[13px] text-muted">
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
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="min-w-0 space-y-2">
        <GraphCanvas nodes={nodes} links={links} selectedId={selected} onSelect={setSelected} height={620} />
        <p className="text-xs text-faint">
          {graph.entities.length} entities · {graph.relations.length} relations · {fine.length} communities
          {coarse.length > 0 ? ` grouped into ${coarse.length} themes` : ""}. Scroll to zoom, drag to move,
          click an entity for its relations and sources.
        </p>
      </div>
      <aside className="space-y-6 lg:sticky lg:top-20 lg:self-start">
        {selected ? (
          <div className="space-y-2">
            <button type="button" onClick={() => setSelected(null)} className="text-xs text-muted transition-colors hover:text-foreground">
              ← Communities
            </button>
            <EntityPanel id={selected} onSelect={setSelected} />
          </div>
        ) : (
          <div className="space-y-3">
            <h3 className="flex items-center gap-2 text-[13px] font-medium">Communities <span className="font-mono text-xs font-normal text-faint">{fine.length}</span></h3>
            {active && (
              <div key={active.id} className="animate-enter space-y-2.5 rounded-2xl bg-surface p-4 text-[13px] shadow-card">
                <div className="flex items-center gap-2 font-medium">
                  <Swatch slot={slots.get(active.id) ?? -1} /> {active.title}
                </div>
                <p className="leading-relaxed text-foreground/85">{active.summary}</p>
                {active.findings.length > 0 && (
                  <ul className="list-disc space-y-1.5 pl-4 text-xs text-muted marker:text-faint">
                    {active.findings.map((f, i) => (
                      <li key={i}>
                        <span className="font-medium text-foreground">{f.summary}.</span> {f.explanation}
                      </li>
                    ))}
                  </ul>
                )}
                <button type="button" onClick={() => setCommunity(null)} className="text-xs text-muted transition-colors hover:text-foreground">
                  Show the whole graph
                </button>
              </div>
            )}
            <ul className="-mx-2 space-y-0.5">
              {fine.map((c) => (
                <li key={c.id}>
                  <button
                    type="button"
                    onClick={() => setCommunity(c.id === community ? null : c.id)}
                    className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-[13px] transition-colors ${
                      c.id === community ? "bg-subtle text-foreground" : "text-muted hover:bg-subtle/70 hover:text-foreground"
                    }`}
                  >
                    <Swatch slot={slots.get(c.id) ?? -1} />
                    <span className="min-w-0 flex-1 truncate">{c.title}</span>
                    <span className="font-mono text-[11px] tabular-nums text-faint">{c.size}</span>
                  </button>
                </li>
              ))}
            </ul>
            {fine.length > 8 && <p className="text-xs text-faint">Gray: smaller communities.</p>}
          </div>
        )}
      </aside>
    </div>
  );
}
