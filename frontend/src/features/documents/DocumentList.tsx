"use client";

import Link from "next/link";
import { useQuery } from "urql";
import { graphql } from "@/graphql/generated";
import { StatusBadge } from "./StatusBadge";

const DocumentsQuery = graphql(`
  query Documents {
    documents(limit: 20) {
      id
      filename
      status
      pageCount
      createdAt
    }
  }
`);

export function DocumentList() {
  const [{ data, error }] = useQuery({ query: DocumentsQuery });
  if (error) return null;
  if (!data?.documents.length) return null;
  return (
    <section>
      <h2 className="mb-3 font-semibold">Documents</h2>
      <ul className="divide-y divide-border rounded-xl border border-border">
        {data.documents.map((doc) => (
          <li key={doc.id}>
            <Link
              href={`/documents/${doc.id}`}
              className="flex items-center gap-3 px-4 py-3 hover:bg-border/40"
            >
              <span className="truncate font-medium">{doc.filename}</span>
              <StatusBadge status={doc.status} />
              <span className="ml-auto shrink-0 text-sm text-muted">
                {doc.pageCount ? `${doc.pageCount} pages` : ""}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
