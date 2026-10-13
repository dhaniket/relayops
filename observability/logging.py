import logging
import sys

import structlog
from opentelemetry import trace


def configure_logging(
    service_name: str,
) -> None:

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=logging.INFO,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            add_trace_context,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(
                fmt="iso",
                utc=True,
            ),
            structlog.processors.EventRenamer("event"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=(structlog.make_filtering_bound_logger(logging.INFO)),
        logger_factory=(structlog.PrintLoggerFactory()),
        cache_logger_on_first_use=True,
    )

    structlog.contextvars.bind_contextvars(service=service_name)


def add_trace_context(
    logger,
    method_name,
    event_dict,
):

    span = trace.get_current_span()

    span_context = span.get_span_context()

    if span_context.is_valid:

        event_dict["trace_id"] = format(
            span_context.trace_id,
            "032x",
        )

        event_dict["span_id"] = format(
            span_context.span_id,
            "016x",
        )

    return event_dict
