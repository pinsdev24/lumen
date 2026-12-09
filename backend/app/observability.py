"""OpenTelemetry tracing: one trace per answered question and per pipeline run.

Off unless OTEL_EXPORTER_OTLP_ENDPOINT is set (for example http://jaeger:4318 with
`make up-observability`); until then the tracer is OpenTelemetry's no-op one, so the
spans below cost nothing. Spans carry the same step timings the UI shows, plus the
mode, router decision, model and token counts, so a slow or odd answer can be found
and taken apart in Jaeger.
"""

import logging
from collections.abc import Mapping
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

logger = logging.getLogger(__name__)

tracer = trace.get_tracer("lumen")
_configured = False


def setup_tracing(service_name: str, endpoint: str | None) -> bool:
    """Export spans over OTLP/HTTP when an endpoint is configured. Idempotent."""
    global _configured
    if _configured or not endpoint:
        return _configured
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + "/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    _configured = True
    logger.info("tracing to %s as %s", endpoint, service_name)
    return True


def shutdown_tracing() -> None:
    """Flush pending spans before the process exits."""
    provider = trace.get_tracer_provider()
    shutdown = getattr(provider, "shutdown", None)
    if callable(shutdown):
        shutdown()


def set_attributes(span: Span, prefix: str, values: Mapping[str, Any]) -> None:
    """Flatten simple values onto a span: {"dense": 12.5} -> lumen.timing.dense_ms."""
    for key, value in values.items():
        if isinstance(value, bool | int | float | str):
            span.set_attribute(f"{prefix}.{key}", value)


def record_failure(span: Span, exc: BaseException) -> None:
    """Mark a span as failed with the exception attached."""
    span.record_exception(exc)
    span.set_status(Status(StatusCode.ERROR, str(exc)))
