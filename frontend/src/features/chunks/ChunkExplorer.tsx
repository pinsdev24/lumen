"use client";

import { useState } from "react";
import { useQuery } from "urql";
import { graphql } from "@/graphql/generated";
import type { ChunkStrategy } from "@/graphql/generated/graphql";
import { Button } from "@/components/ui/Button";
import { SegmentedControl } from "@/components/ui/SegmentedControl";

const PAGE_SIZE = 20;

const ChunksQuery = graphql(`
  query DocumentChunks($id: ID!, $strategy: ChunkStrategy!, $limit: Int!, $offset: Int!) {
    document(id: $id) {
      id
      structureCount: chunkCount(strategy: STRUCTURE)
      fixedCount: chunkCount(strategy: FIXED)
      chunks(strategy: $strategy, limit: $limit, offset: $offset) {
        id
        ordinal
        text
        headingPath
        pageStart
        pageEnd
        tokenCount
        hasEmbedding
      }
    }
  }
`);

const STRATEGIES: { value: ChunkStrategy; label: string }[] = [
  { value: "STRUCTURE", label: "Structure-aware" },
  { value: "FIXED", label: "Fixed-size" },
];

/** Browse a document's chunks for either strategy, a page at a time, with each chunk's
 * heading path, pages and token count: the input both retrievers search. */
export function ChunkExplorer({ documentId }: { documentId: string }) {
  const [strategy, setStrategy] = useState<ChunkStrategy>("STRUCTURE");
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [{ data, fetching }] = useQuery({
    query: ChunksQuery,
    variables: { id: documentId, strategy, limit, offset: 0 },
  });
  const doc = data?.document;
  const total = strategy === "STRUCTURE" ? doc?.structureCount : doc?.fixedCount;

  return (
    <section className="max-w-3xl">
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div>
          <h2 className="text-[14px] font-medium">Chunks</h2>
          <p className="text-xs text-faint">The passages retrieval works with, in reading order.</p>
        </div>
        <SegmentedControl
          className="ml-auto"
          label="Chunk strategy"
          value={strategy}
          onChange={(v) => {
            setStrategy(v);
            setLimit(PAGE_SIZE);
          }}
          segments={STRATEGIES.map((s) => ({
            value: s.value,
            label: (
              <>
                {s.label}
                {doc && (
                  <span className="font-mono text-[11px] font-normal text-faint tabular-nums">
                    {s.value === "STRUCTURE" ? doc.structureCount : doc.fixedCount}
                  </span>
                )}
              </>
            ),
          }))}
        />
      </div>
      {doc && doc.chunks.length === 0 && (
        <p className="text-[13px] text-muted">No chunks yet. They appear once the chunk stage finishes.</p>
      )}
      <ol key={strategy} className="space-y-2">
        {doc?.chunks.map((chunk, i) => (
          <li
            key={chunk.id}
            className="animate-enter rounded-2xl bg-surface p-4 shadow-card"
            style={{ animationDelay: `${Math.min(i % PAGE_SIZE, 10) * 25}ms` }}
          >
            <div className="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-faint">
              <span className="font-mono text-[11px] tabular-nums">#{String(chunk.ordinal).padStart(3, "0")}</span>
              {chunk.headingPath.length > 0 && (
                <span className="font-medium text-foreground">{chunk.headingPath.join(" › ")}</span>
              )}
              <span className="ml-auto flex items-center gap-2 font-mono text-[11px] tabular-nums">
                <span>
                  {chunk.pageStart === chunk.pageEnd
                    ? `p.${chunk.pageStart}`
                    : `pp.${chunk.pageStart}–${chunk.pageEnd}`}
                </span>
                <span className="text-border-strong">·</span>
                <span>{chunk.tokenCount} tok</span>
                {!chunk.hasEmbedding && (
                  <>
                    <span className="text-border-strong">·</span>
                    <span className="text-warning">not embedded yet</span>
                  </>
                )}
              </span>
            </div>
            <p className="line-clamp-4 text-[13px] leading-relaxed whitespace-pre-line text-foreground/85">{chunk.text}</p>
          </li>
        ))}
      </ol>
      {total !== undefined && total !== null && limit < total && (
        <Button
          disabled={fetching}
          onClick={() => setLimit((l) => l + PAGE_SIZE)}
          className="mt-4 w-full"
        >
          Show more <span className="font-normal text-faint">{total - limit} left</span>
        </Button>
      )}
    </section>
  );
}
