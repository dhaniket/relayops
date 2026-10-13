import os

from dotenv import load_dotenv
from fastapi import FastAPI

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.instrumentation.asyncpg import (
    AsyncPGInstrumentor,
)
from opentelemetry.instrumentation.fastapi import (
    FastAPIInstrumentor,
)
from opentelemetry.instrumentation.httpx import (
    HTTPX2ClientInstrumentor,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

load_dotenv()


OTLP_TRACES_ENDPOINT = os.getenv(
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "http://127.0.0.1:4318/v1/traces",
)


def configure_tracing(
    service_name: str,
    *,
    instrument_httpx2: bool = False,
) -> TracerProvider:

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": "0.3.0",
            "deployment.environment.name": "local",
        }
    )

    provider = TracerProvider(resource=resource)

    exporter = OTLPSpanExporter(endpoint=OTLP_TRACES_ENDPOINT)

    span_processor = BatchSpanProcessor(
        exporter,
        schedule_delay_millis=1000,
    )

    provider.add_span_processor(span_processor)

    trace.set_tracer_provider(provider)

    AsyncPGInstrumentor().instrument(tracer_provider=provider)

    if instrument_httpx2:
        HTTPX2ClientInstrumentor().instrument(tracer_provider=provider)

    return provider


def instrument_fastapi(
    app: FastAPI,
    provider: TracerProvider,
) -> None:

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls="health,metrics",
        exclude_spans=[
            "receive",
            "send",
        ],
    )
