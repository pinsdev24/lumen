import type { Stage } from "@/graphql/generated/graphql";

type Summary = Record<string, unknown>;
type Outline = { text: string; level: number; page: number }[];
type ChunkStats = { chunks: number; avg_tokens: number; max_tokens: number };

function Stat({ label, value }: { label: string; value: string | number }) {
  // Names (a model, index types) read better small and monospaced than as big figures.
  const word = typeof value === "string" && !/^[\d.,\s]+$/.test(value);
  return (
    <div>
      <div
        className={
          word
            ? "flex h-[22px] items-end font-mono text-[13px] leading-tight"
            : "text-[17px] leading-tight font-semibold tracking-[-0.01em] tabular-nums"
        }
      >
        {value}
      </div>
      <div className="mt-0.5 text-xs text-faint">{label}</div>
    </div>
  );
}

/** The numbers a finished stage reported (pages, chunk sizes, merges, communities...),
 * laid out per stage. */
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
            {/* Runs recorded before Docling (and the static demo's replays) lack these. */}
            {summary.tables !== undefined && <Stat label="tables" value={Number(summary.tables)} />}
            {typeof summary.parser === "string" && <Stat label="parser" value={summary.parser} />}
          </div>
          {outline.length > 0 && (
            <ul className="space-y-1 text-[13px]">
              {outline.map((h, i) => (
                <li key={i} style={{ paddingLeft: `${(h.level - 1) * 12}px` }} className="truncate">
                  <span className="mr-2 inline-block w-6 font-mono text-[11px] text-faint">p.{h.page}</span>{h.text}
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
            <div key={name} className="rounded-xl bg-subtle/60 p-3">
              <div className="mb-2 text-xs font-medium text-muted">{name}</div>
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
                <span key={t} className="rounded-md bg-subtle px-1.5 py-0.5 text-muted">
                  {t.toLowerCase()} <span className="font-mono text-faint">{n}</span>
                </span>
              ))}
            </div>
          )}
          <p className="font-mono text-[11px] text-faint">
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
            <ul className="space-y-1 text-xs">
              {merges.slice(0, 5).map((m, i) => (
                <li key={i} className="truncate">
                  <span className="text-faint line-through decoration-faint/50">{m.merged}</span>{" "}
                  <span className="text-faint">→</span> {m.kept}{" "}
                  <span className="text-faint">· {m.reason}</span>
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
          <ul className="space-y-1 text-xs">
            {titles.map((t, i) => (
              <li key={i} className="truncate">
                {t.title} <span className="text-faint">· {t.size} entities</span>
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
