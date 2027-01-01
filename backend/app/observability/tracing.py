"""OpenTelemetry setup (Step 4 extends this with Langfuse + audit persistence)."""

from fastapi import FastAPI

from app.core.config import get_settings

settings = get_settings()


def setup_tracing(app: FastAPI) -> None:
    if not settings.otel_enabled:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider

        provider = TracerProvider(resource=Resource.create({"service.name": settings.otel_service_name}))
        trace.set_tracer_provider(provider)
        FastAPIInstrumentor.instrument_app(app)
    except Exception:  # observability must never break the app
        pass
