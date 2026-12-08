import type { DocumentStatus } from "@/graphql/generated/graphql";

const STYLES: Record<DocumentStatus, string> = {
  UPLOADED: "bg-border text-muted",
  PROCESSING: "bg-amber-500/15 text-amber-600",
  READY: "bg-emerald-500/15 text-emerald-600",
  FAILED: "bg-red-500/15 text-red-600",
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STYLES[status]}`}>
      {status.toLowerCase()}
    </span>
  );
}
