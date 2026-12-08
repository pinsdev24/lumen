"use client";

import { useState } from "react";
import { useQuery } from "urql";
import { graphql } from "@/graphql/generated";
import type { ChunkStrategy } from "@/graphql/generated/graphql";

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
    <section>
      <div className="mb-4 flex items-center gap-2">
        <h2 className="mr-auto font-semibold">Chunks</h2>
        {STRATEGIES.map((s) => (
          <button
            key={s.value}
            type="button"
            onClick={() => {
              setStrategy(s.value);
              setLimit(PAGE_SIZE);
            }}
            className={`rounded-lg px-3 py-1.5 text-sm ${
              strategy === s.value ? "bg-foreground text-background" : "text-muted hover:text-foreground"
            }`}
          >
            {s.label} {doc && `(${s.value === "STRUCTURE" ? doc.structureCount : doc.fixedCount})`}
          </button>
        ))}
      </div>
      {doc && doc.chunks.length === 0 && (
        <p className="text-sm text-muted">No chunks yet. They appear once the chunk stage finishes.</p>
      )}
      <ol className="space-y-3">
        {doc?.chunks.map((chunk) => (
          <li key={chunk.id} className="rounded-xl border border-border p-4">
            <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              <span className="font-mono">#{chunk.ordinal}</span>
              {chunk.headingPath.length > 0 && (
                <span className="font-medium text-foreground">{chunk.headingPath.join(" › ")}</span>
              )}
              <span>
                {chunk.pageStart === chunk.pageEnd
                  ? `p.${chunk.pageStart}`
                  : `pp.${chunk.pageStart}–${chunk.pageEnd}`}
              </span>
              <span>{chunk.tokenCount} tokens</span>
              {!chunk.hasEmbedding && <span>not embedded yet</span>}
            </div>
            <p className="line-clamp-4 whitespace-pre-line text-sm">{chunk.text}</p>
          </li>
        ))}
      </ol>
      {total !== undefined && total !== null && limit < total && (
        <button
          type="button"
          disabled={fetching}
          onClick={() => setLimit((l) => l + PAGE_SIZE)}
          className="mt-4 text-sm text-accent hover:underline"
        >
          Show more ({total - limit} left)
        </button>
      )}
    </section>
  );
}
