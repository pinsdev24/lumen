import type { ReactNode } from "react";

/** A quiet section heading: a label, an optional count, and room for actions. */
export function SectionHeader({
  title,
  count,
  children,
}: {
  title: string;
  count?: number;
  children?: ReactNode;
}) {
  return (
    <div className="mb-3 flex items-center gap-2">
      <h2 className="text-[13px] font-medium text-foreground">{title}</h2>
      {count !== undefined && <span className="font-mono text-xs tabular-nums text-faint">{count}</span>}
      {children && <div className="ml-auto flex items-center gap-2">{children}</div>}
    </div>
  );
}

/** Shared skeleton lines while an answer is on its way. */
export function SkeletonLines({ lines = 3 }: { lines?: number }) {
  const widths = ["w-11/12", "w-4/5", "w-2/3", "w-3/4"];
  return (
    <div className="space-y-2.5" aria-label="Loading">
      {Array.from({ length: lines }, (_, i) => (
        <div key={i} className={`h-2.5 animate-pulse rounded-full bg-subtle ${widths[i % widths.length]}`} />
      ))}
    </div>
  );
}
