from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from services.queue_service.app.db import (
    close_db,
    connect_db,
    get_pool,
)
from services.queue_service.app.repository import (
    AssignmentConflictError,
    NoCapacityError,
    QueueRepository,
)
from services.queue_service.app.schemas import (
    AssignmentRequest,
    AssignmentResponse,
)
import structlog

from observability.logging import (
    configure_logging,
)
from observability.middleware import (
    request_logging_middleware,
)
from prometheus_client import (
    make_asgi_app,
)
from observability.metrics import (
    create_metrics_middleware,
    QUEUE_ASSIGNMENTS_TOTAL,
)
from observability.tracing import (
    configure_tracing,
    instrument_fastapi,
)

configure_logging("queue-service")
tracer_provider = configure_tracing("queue-service")
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_db()

    yield

    await close_db()


app = FastAPI(
    title="RelayOps Agent Queue Service",
    version="0.2.0",
    lifespan=lifespan,
)
app.middleware("http")(request_logging_middleware)
app.middleware("http")(create_metrics_middleware("queue-service"))

metrics_app = make_asgi_app()

app.mount(
    "/metrics",
    metrics_app,
)
instrument_fastapi(
    app,
    tracer_provider,
)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "queue-service",
    }


@app.get("/internal/v1/agents")
async def list_agents():
    repository = QueueRepository(get_pool())

    rows = await repository.list_agents()

    return [dict(row) for row in rows]


@app.post(
    "/internal/v1/assignments",
    response_model=AssignmentResponse,
)
async def assign_agent(
    request: AssignmentRequest,
):
    repository = QueueRepository(get_pool())
    logger.info(
        "assignment_received",
        handoff_id=request.handoff_id,
        required_skill=request.required_skill,
    )
    try:
        assignment = await repository.assign(request)

    except NoCapacityError as exc:
        QUEUE_ASSIGNMENTS_TOTAL.labels(outcome="no_capacity").inc()
        logger.warning(
            "assignment_no_capacity",
            handoff_id=request.handoff_id,
        )
        raise HTTPException(
            status_code=409,
            detail={
                "code": "NO_CAPACITY",
                "message": str(exc),
            },
        ) from exc

    except AssignmentConflictError as exc:
        QUEUE_ASSIGNMENTS_TOTAL.labels(outcome="conflict").inc()
        logger.warning(
            "assignment_conflict",
            handoff_id=request.handoff_id,
        )
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ASSIGNMENT_CONFLICT",
                "message": str(exc),
            },
        ) from exc

    QUEUE_ASSIGNMENTS_TOTAL.labels(outcome="assigned").inc()
    logger.info(
        "assignment_completed",
        handoff_id=assignment["handoff_id"],
        agent_id=assignment["agent_id"],
    )
    return AssignmentResponse(
        handoff_id=assignment["handoff_id"],
        agent_id=assignment["agent_id"],
        agent_name=assignment["agent_name"],
        required_skill=(assignment["required_skill"]),
        queue_name=(f"{assignment['required_skill']}" "-queue"),
        status="ASSIGNED",
    )
