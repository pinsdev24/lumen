import { StatusDot, type Tone } from "@/components/ui/StatusDot";
import type { DocumentStatus } from "@/graphql/generated/graphql";

const STATUS: Record<DocumentStatus, { tone: Tone; label: string }> = {
  UPLOADED: { tone: "neutral", label: "Uploaded" },
  PROCESSING: { tone: "warning", label: "Processing" },
  READY: { tone: "success", label: "Ready" },
  FAILED: { tone: "danger", label: "Failed" },
};

export function StatusBadge({ status, className }: { status: DocumentStatus; className?: string }) {
  const s = STATUS[status];
  return <StatusDot tone={s.tone} label={s.label} pulse={status === "PROCESSING"} className={className} />;
}
