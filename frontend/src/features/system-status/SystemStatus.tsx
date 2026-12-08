"use client";

import { useQuery } from "urql";
import { graphql } from "@/graphql/generated";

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

export function SystemStatus() {
  const [{ data, fetching, error }, refetch] = useQuery({ query: HealthQuery });

  return (
    <section className="rounded-xl border border-border p-5">
      <header className="flex items-center justify-between">
        <h2 className="font-semibold">System status</h2>
        <button
          type="button"
          onClick={() => refetch({ requestPolicy: "network-only" })}
          className="text-sm text-muted hover:text-foreground"
        >
          Refresh
        </button>
      </header>
      {error && <p className="mt-3 text-sm text-red-600">API unreachable: {error.message}</p>}
      {fetching && !data && <p className="mt-3 text-sm text-muted">Checking services…</p>}
      {data && (
        <ul className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {data.health.services.map((service) => (
            <li
              key={service.name}
              title={service.detail || undefined}
              className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm"
            >
              <span
                aria-hidden
                className={`h-2 w-2 rounded-full ${service.ok ? "bg-emerald-500" : "bg-red-500"}`}
              />
              <span className="font-medium">{service.name}</span>
              <span className="ml-auto text-muted">
                {service.ok ? `${Math.round(service.latencyMs)} ms` : "down"}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
