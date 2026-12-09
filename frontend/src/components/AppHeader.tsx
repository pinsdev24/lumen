import Link from "next/link";
import { SystemStatus } from "@/features/system-status/SystemStatus";
import { LumenMark } from "./ui/icons";

/** A slim bar that stays put: the mark leads home, service health sits on the right. */
export function AppHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/80 backdrop-blur-md backdrop-saturate-150">
      <div className="mx-auto flex h-12 w-full max-w-7xl items-center gap-3 px-6">
        <Link
          href="/"
          className="group flex items-center gap-2 rounded-md text-[14px] font-semibold tracking-tight"
        >
          <span className="transition-transform duration-300 ease-[var(--ease-out-soft)] group-hover:rotate-[-8deg]">
            <LumenMark />
          </span>
          Lumen
        </Link>
        <span className="hidden text-faint sm:inline">/</span>
        <span className="hidden text-[13px] text-muted sm:inline">Glass-box retrieval</span>
        <div className="ml-auto">
          <SystemStatus />
        </div>
      </div>
    </header>
  );
}
