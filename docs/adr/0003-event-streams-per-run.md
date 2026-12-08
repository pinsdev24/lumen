# 0003. Pipeline events on a Redis Stream per run

- Status: accepted
- Date: 2026-12-08

## Context

The browser shows every stage of a run as it happens. With plain pub/sub, a browser that
subscribes a moment after the run starts, or reconnects, misses events.

## Decision

The worker appends each event to a Redis Stream keyed by run id (24 h TTL). The
`runEvents` subscription reads the stream from its first entry and ends at the run's
terminal event. From M1, events are also persisted to Postgres (`stage_events`) so a finished run
can be replayed later, which is what the hosted demo uses.

## Consequences

- Late subscribers and reconnects see the whole run, in order, exactly once.
- Redis memory grows with active runs; streams are capped and expire after a day.
