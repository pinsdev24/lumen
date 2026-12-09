import type { ReactNode } from "react";

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-[5px] bg-subtle px-1 font-mono text-[10.5px] text-muted shadow-[inset_0_-1px_0_var(--border)]">
      {children}
    </kbd>
  );
}
