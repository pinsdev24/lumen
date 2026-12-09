"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "urql";
import { cx } from "@/components/ui/cx";
import { Refresh } from "@/components/ui/icons";
import { StatusDot } from "@/components/ui/StatusDot";
import { graphql } from "@/graphql/generated";
import { DEMO } from "@/lib/demo/config";

const HealthQuery = graphql(`
  query Health {
    health {
      status
      version
      demoMode
      services {
        name
        ok
        latencyMs
        detail
      }
    }
  }
`);

/** Service health folded into one pill; open it for each service and its latency.
 * The static demo has no services, so it says so instead of asking. */
export function SystemStatus() {
  if (DEMO) return <StatusDot tone="neutral" label="Recorded demo" />;
  return <LiveStatus />;
}

function LiveStatus() {
  const [{ data, fetching, error }, refetch] = useQuery({ query: HealthQuery });
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const services = data?.health.services ?? [];
  const down = services.filter((s) => !s.ok).length;
  const tone = error ? "danger" : !data ? "neutral" : down ? "warning" : "success";
  const summary = error
    ? "API unreachable"
    : !data
      ? "Checking…"
      : down
        ? `${down} of ${services.length} down`
        : "All systems normal";

  return (
    <div ref={root} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex h-7 items-center rounded-full px-2.5 transition-colors hover:bg-subtle"
      >
        <StatusDot tone={tone} label={summary} pulse={fetching && !data} />
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-72 origin-top-right animate-enter rounded-xl bg-surface p-1.5 shadow-raised">
          <div className="flex items-center justify-between px-2.5 pt-1.5 pb-2">
            <span className="text-xs font-medium text-muted">
              Services{data ? <span className="text-faint"> · v{data.health.version}</span> : null}
            </span>
            <button
              type="button"
              onClick={() => refetch({ requestPolicy: "network-only" })}
              className="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-muted hover:bg-subtle hover:text-foreground"
            >
              <Refresh className={cx("h-3 w-3", fetching && "animate-spin")} /> Refresh
            </button>
          </div>
          {error && <p className="px-2.5 pb-2 text-xs text-danger">{error.message}</p>}
          <ul>
            {services.map((s) => (
              <li
                key={s.name}
                title={s.detail || undefined}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-[13px]"
              >
                <StatusDot tone={s.ok ? "success" : "danger"} />
                <span className="text-foreground">{s.name}</span>
                <span className="ml-auto font-mono text-xs tabular-nums text-faint">
                  {s.ok ? `${Math.round(s.latencyMs)} ms` : "down"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
