# 0011. OpenTelemetry traces for answers and pipeline runs

- Status: accepted
- Date: 2026-12-08

## Context

The UI already shows per-step timings for one question. Operating Lumen also needs a way
to find slow or failing answers across many questions and to see concurrency (fused
retrieval runs two searches at once), with standard tools.

## Decision

- The worker creates one trace per answered question (`answer_question` with `route`,
  `retrieve`, `retrieve.vector` / `retrieve.graph_local` / `retrieve.graph_global`,
  `generate`) and one per pipeline run (`pipeline_run` with a span per stage).
- Spans carry the mode, router decision, step timings, passage and citation counts, and
  model and token counts under the OpenTelemetry `gen_ai.*` names.
- Export is OTLP/HTTP, off unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
  `make up-observability` starts Jaeger and sets it. With no endpoint the tracer is the
  no-op one, so tracing costs nothing by default.
- Manual spans rather than auto-instrumentation: the interesting boundaries are
  Lumen's own steps, not HTTP calls, and it keeps the dependency list short.

## Consequences

- API requests are not traced; a question's trace starts in the worker and is linked
  by the `lumen.question.id` attribute.
