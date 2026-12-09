"use client";

import Link from "next/link";
import { useQuery } from "urql";
import { ChevronRight, FileText } from "@/components/ui/icons";
import { SectionHeader } from "@/components/ui/Section";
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

const DATE = new Intl.DateTimeFormat("en", { day: "numeric", month: "short" });

export function DocumentList() {
  const [{ data, error }] = useQuery({ query: DocumentsQuery });
  if (error) return null;
  if (!data?.documents.length) return null;
  return (
    <section>
      <SectionHeader title="Documents" count={data.documents.length} />
      <ul className="overflow-hidden rounded-2xl bg-surface shadow-card">
        {data.documents.map((doc, i) => (
          <li key={doc.id} className="animate-enter border-t border-border first:border-t-0" style={{ animationDelay: `${i * 40}ms` }}>
            <Link
              href={`/documents/${doc.id}`}
              className="group flex items-center gap-3.5 px-4 py-3 transition-colors hover:bg-subtle/70"
            >
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-subtle text-muted transition-colors group-hover:bg-surface group-hover:text-foreground group-hover:shadow-card">
                <FileText />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-medium">{doc.filename}</span>
                <span className="block text-xs text-faint tabular-nums">
                  {doc.pageCount ? `${doc.pageCount} pages · ` : ""}
                  {DATE.format(new Date(doc.createdAt))}
                </span>
              </span>
              <StatusBadge status={doc.status} className="shrink-0" />
              <ChevronRight className="h-3.5 w-3.5 shrink-0 -translate-x-1 text-faint opacity-0 transition-all duration-200 group-hover:translate-x-0 group-hover:opacity-100" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
