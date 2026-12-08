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
    default:
      return null;
  }
}
