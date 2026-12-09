import type { ReactNode } from "react";
import { ChevronRight } from "./icons";

/** A titled section that folds away. Native <details>, so it works without JavaScript
 * and keeps its keyboard behaviour; only the marker is ours. */
export function Disclosure({
  title,
  meta,
  children,
  defaultOpen = true,
}: {
  title: string;
  meta?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details open={defaultOpen} className="group border-t border-border pt-4">
      <summary className="flex cursor-pointer items-center gap-1.5 select-none text-[13px] font-medium text-foreground">
        <ChevronRight className="h-3.5 w-3.5 text-faint transition-transform duration-200 group-open:rotate-90" />
        {title}
        {meta && <span className="ml-auto text-xs font-normal text-faint">{meta}</span>}
      </summary>
      <div className="mt-3 animate-fade">{children}</div>
    </details>
  );
}
