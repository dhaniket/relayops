import time

from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
)
from starlette.routing import Match
from fastapi import Request

HTTP_REQUESTS_TOTAL = Counter(
    "relayops_http_requests_total",
    "Total HTTP requests processed.",
    [
        "service",
        "method",
        "route",
        "status_code",
    ],
)


HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "relayops_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    [
        "service",
        "method",
        "route",
    ],
    buckets=(
        0.01,
        0.025,
        0.05,
        0.1,
        0.25,
        0.5,
        1.0,
        2.5,
        5.0,
        10.0,
    ),
)


HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "relayops_http_requests_in_progress",
    "HTTP requests currently being processed.",
    [
        "service",
        "method",
    ],
)

HANDOFFS_CREATED_TOTAL = Counter(
    "relayops_handoffs_created_total",
    "Total handoffs created.",
)


HANDOFF_OUTCOMES_TOTAL = Counter(
    "relayops_handoff_outcomes_total",
    "Handoff assignment outcomes.",
    [
        "outcome",
    ],
)


QUEUE_ASSIGNMENTS_TOTAL = Counter(
    "relayops_queue_assignments_total",
    "Queue assignment outcomes.",
    [
        "outcome",
    ],
)


def get_route_template(
    request: Request,
) -> str:

    for route in request.app.routes:

        match, _ = route.matches(request.scope)

        if match == Match.FULL:

            path = getattr(
                route,
                "path",
                None,
            )

            if path:
                return path

    return "unmatched"


def create_metrics_middleware(
    service_name: str,
):

    async def metrics_middleware(
        request: Request,
        call_next,
    ):

        if request.url.path.startswith("/metrics"):
            return await call_next(request)

        method = request.method

        HTTP_REQUESTS_IN_PROGRESS.labels(
            service=service_name,
            method=method,
        ).inc()

        started = time.perf_counter()

        status_code = 500

        try:

            response = await call_next(request)

            status_code = response.status_code

            return response

        finally:

            duration = time.perf_counter() - started

            route = get_route_template(request)

            HTTP_REQUESTS_TOTAL.labels(
                service=service_name,
                method=method,
                route=route,
                status_code=str(status_code),
            ).inc()

            HTTP_REQUEST_DURATION_SECONDS.labels(
                service=service_name,
                method=method,
                route=route,
            ).observe(duration)

            HTTP_REQUESTS_IN_PROGRESS.labels(
                service=service_name,
                method=method,
            ).dec()

    return metrics_middleware
