import type { Stage } from "@/graphql/generated/graphql";

type Summary = Record<string, unknown>;
type Outline = { text: string; level: number; page: number }[];
type ChunkStats = { chunks: number; avg_tokens: number; max_tokens: number };

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <div className="text-lg font-semibold tabular-nums">{value}</div>
      <div className="text-xs text-muted">{label}</div>
    </div>
  );
}

export function StageSummary({ stage, summary }: { stage: Stage; summary: Summary }) {
  switch (stage) {
    case "PARSE": {
      const outline = (summary.outline as Outline | undefined) ?? [];
      return (
        <div className="space-y-3">
          <div className="flex gap-6">
            <Stat label="pages" value={Number(summary.pages)} />
            <Stat label="text blocks" value={Number(summary.blocks)} />
            <Stat label="headings" value={Number(summary.headings)} />
          </div>
          {outline.length > 0 && (
            <ul className="space-y-0.5 text-sm">
              {outline.map((h, i) => (
                <li key={i} style={{ paddingLeft: `${(h.level - 1) * 12}px` }} className="truncate">
                  <span className="text-muted">p.{h.page}</span> {h.text}
                </li>
              ))}
            </ul>
          )}
        </div>
      );
    }
    case "CHUNK": {
      const strategies: [string, ChunkStats][] = [
        ["Structure-aware", summary.structure as ChunkStats],
        ["Fixed-size", summary.fixed as ChunkStats],
      ];
      return (
        <div className="grid grid-cols-2 gap-4">
          {strategies.map(([name, stats]) => (
            <div key={name} className="rounded-lg border border-border p-3">
              <div className="mb-2 text-sm font-medium">{name}</div>
              <div className="flex gap-5">
                <Stat label="chunks" value={stats.chunks} />
                <Stat label="avg tokens" value={stats.avg_tokens} />
                <Stat label="max tokens" value={stats.max_tokens} />
              </div>
            </div>
          ))}
        </div>
      );
    }
    case "EMBED":
      return (
        <div className="flex gap-6">
          <Stat label="vectors" value={Number(summary.chunks)} />
          <Stat label="dimensions" value={Number(summary.dimensions)} />
          <Stat label="model" value={String(summary.model)} />
        </div>
      );
    case "INDEX":
      return (
        <div className="flex gap-6">
          <Stat label="searchable chunks" value={Number(summary.searchable_chunks)} />
          <Stat label="indexes" value={(summary.indexes as string[]).join(", ")} />
        </div>
      );
    case "EXTRACT_GRAPH": {
      const types = Object.entries((summary.types as Record<string, number>) ?? {}).slice(0, 6);
      const tokens = summary.tokens as { input: number; output: number } | undefined;
      return (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-6">
            <Stat label="chunks read" value={Number(summary.chunks)} />
            <Stat label="entity mentions" value={Number(summary.entity_mentions)} />
            <Stat label="relation mentions" value={Number(summary.relation_mentions)} />
            {Number(summary.failed_chunks) > 0 && (
              <Stat label="chunks failed" value={Number(summary.failed_chunks)} />
            )}
          </div>
          {types.length > 0 && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              {types.map(([t, n]) => (
                <span key={t} className="rounded-full bg-border/60 px-2 py-0.5">
                  {t} <span className="text-muted">{n}</span>
                </span>
              ))}
            </div>
          )}
          <p className="text-xs text-muted">
            {String(summary.model)}
            {tokens ? ` · ${tokens.input.toLocaleString()} in, ${tokens.output.toLocaleString()} out tokens` : ""}
          </p>
        </div>
      );
    }
    case "RESOLVE_ENTITIES": {
      const merges = (summary.merges as { kept: string; merged: string; reason: string }[]) ?? [];
      return (
        <div className="space-y-3">
          <div className="flex gap-6">
            <Stat label="mentions" value={Number(summary.mentions)} />
            <Stat label="entities" value={Number(summary.entities)} />
            <Stat label="relations" value={Number(summary.relations)} />
          </div>
          {merges.length > 0 && (
            <ul className="space-y-0.5 text-xs">
              {merges.slice(0, 5).map((m, i) => (
                <li key={i} className="truncate">
                  <span className="text-muted">{m.merged}</span> → {m.kept}{" "}
                  <span className="text-muted">({m.reason})</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      );
    }
    case "COMMUNITIES": {
      const levels = Object.entries((summary.communities as Record<string, number>) ?? {});
      return (
        <div className="flex flex-wrap gap-6">
          {levels.map(([level, n]) => (
            <Stat key={level} label={level === "level_0" ? "fine communities" : "coarse communities"} value={n} />
          ))}
          <Stat label="modularity" value={Number(summary.modularity).toFixed(2)} />
        </div>
      );
    }
    case "SUMMARIZE": {
      const titles = (summary.titles as { title: string; size: number; level: number }[]) ?? [];
      return (
        <div className="space-y-2">
          <Stat label="community reports" value={Number(summary.reports)} />
          <ul className="space-y-0.5 text-xs">
            {titles.map((t, i) => (
              <li key={i} className="truncate">
                {t.title} <span className="text-muted">({t.size} entities)</span>
              </li>
            ))}
          </ul>
        </div>
      );
    }
    default:
      return null;
  }
}
