import time
from uuid import uuid4

import structlog

from fastapi import Request

from observability.context import (
    request_id_var,
)

logger = structlog.get_logger()


async def request_logging_middleware(
    request: Request,
    call_next,
):

    request_id = request.headers.get("X-Request-ID") or f"req-{uuid4()}"

    token = request_id_var.set(request_id)

    structlog.contextvars.bind_contextvars(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
    )

    started = time.perf_counter()

    logger.info("request_started")

    try:
        response = await call_next(request)

        duration_ms = (time.perf_counter() - started) * 1000

        logger.info(
            "request_completed",
            status_code=response.status_code,
            duration_ms=round(
                duration_ms,
                2,
            ),
        )

        response.headers["X-Request-ID"] = request_id

        return response

    except Exception:

        duration_ms = (time.perf_counter() - started) * 1000

        logger.exception(
            "request_failed",
            duration_ms=round(
                duration_ms,
                2,
            ),
        )

        raise

    finally:

        structlog.contextvars.clear_contextvars()

        request_id_var.reset(token)
