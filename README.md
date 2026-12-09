# RelayOps

**Fault-tolerant escalation routing and agent assignment backend**

RelayOps is a distributed backend that coordinates human-agent assignments based on required skills, availability and capacity. It uses two independent FastAPI services and durable PostgreSQL state to prevent duplicate assignments, preserve escalation context and handle partial service failures.

The system is designed for integration with external applications that require reliable escalation routing. It does not implement an AI assistant or an LLM.

## Key Features

- **Microservice architecture:** independent Handoff and Queue services with separate data ownership.
- **Skill-based routing:** select eligible agents according to skill and available capacity.
- **Two-level idempotency:** safe retries at the client-facing and internal assignment APIs.
- **Concurrency control:** PostgreSQL transactions and `FOR UPDATE SKIP LOCKED` protect agent capacity.
- **Fault tolerance:** bounded retries with exponential backoff for transient dependency failures.
- **Durable state:** persisted handoffs, assignments and agent load survive service restarts.
- **Observability:** structured logging, request context, Prometheus metrics and OpenTelemetry instrumentation, with local monitoring configuration.
- **Integration testing:** concurrent assignment requests and database invariant checks.

## Technology Stack

| Category | Technologies |
| --- | --- |
| Language and API | Python 3, FastAPI, Pydantic |
| Service communication | HTTPX, REST APIs |
| Persistence | Neon PostgreSQL, asyncpg |
| Testing | pytest, pytest-asyncio |
| Observability | Structlog, Prometheus, OpenTelemetry |
| Local monitoring | Docker Compose, Grafana |
| API documentation | Swagger / OpenAPI |

## Architecture

```mermaid
flowchart TD
    C[External client] -->|POST /api/v1/handoffs + Idempotency-Key| H[Handoff Service :8200]
    H -->|Synchronous HTTP| Q[Queue Service :8201]
    subgraph DB[Neon PostgreSQL]
        HD[(handoff.handoffs)]
        QD[(queue.agents and queue.assignments)]
    end
    H -->|Owns| HD
    Q -->|Owns| QD
```

RelayOps uses one Neon database for development convenience, with separate schemas for each service. Services do not directly query each other's private tables. All cross-service operations go through the HTTP API.

| Service | Owned schema | Local API documentation |
| --- | --- | --- |
| Handoff | `handoff.*` | [Swagger :8200](http://127.0.0.1:8200/docs) |
| Queue | `queue.*` | [Swagger :8201](http://127.0.0.1:8201/docs) |

The links above are local endpoints, available after starting the services. RelayOps is not hosted publicly.

## Services

### Handoff Service

Port:

```text
8200
```

Swagger:

```text
http://127.0.0.1:8200/docs
```

Responsibilities:

- receive human-handoff requests
- preserve conversation/customer context
- map escalation reasons to required skills
- create durable handoffs
- enforce `Idempotency-Key`
- track handoff state
- request agent assignment
- record assignment success or retryable failure

### Queue Service

Port:

```text
8201
```

Swagger:

```text
http://127.0.0.1:8201/docs
```

Responsibilities:

- store support agents
- store skills
- track active load and capacity
- select eligible agents
- enforce assignment idempotency
- coordinate concurrent assignment requests safely

## Project Structure

```text
relayops/
├── services/
│   ├── handoff_service/app/
│   │   ├── db.py
│   │   ├── idempotency.py
│   │   ├── main.py
│   │   ├── queue_client.py
│   │   ├── repository.py
│   │   ├── routing.py
│   │   └── schemas.py
│   └── queue_service/app/
│       ├── db.py
│       ├── main.py
│       ├── repository.py
│       └── schemas.py
├── observability/
│   ├── context.py
│   ├── logging.py
│   ├── metrics.py
│   ├── middleware.py
│   ├── tracing.py
│   └── __init__.py
├── monitoring/
│   ├── docker-compose.yml
│   ├── grafana/
│   └── prometheus/prometheus.yml
├── tests/integration/test_queue_concurrency.py
├── docs/system-design.md
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

## Setup

### Prerequisites

- Python 3 and pip
- A Neon PostgreSQL database
- Git
- Docker with Compose (optional, for local monitoring)

### 1. Clone and create a virtual environment

```powershell
git clone https://github.com/dhaniket/relayops.git
cd relayops
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure the environment

```powershell
Copy-Item .env.example .env
```

Replace the placeholder database URL with your own Neon connection string.

```dotenv
QUEUE_SERVICE_BASE_URL=http://127.0.0.1:8201
DATABASE_URL=postgresql://USER:PASSWORD@YOUR_NEON_ENDPOINT/neondb?sslmode=require
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://127.0.0.1:4318/v1/traces
```

Keep `sslmode=require` for Neon. Never commit `.env`. The tracing endpoint is a local configuration value; a compatible OTLP receiver must be running to collect exported traces.

Use a dedicated development or test database, not a production database.

## Run the Services

Open two terminals from the repository root.

### Queue Service

```powershell
python -m uvicorn `
    services.queue_service.app.main:app `
    --reload `
    --port 8201
```

### Handoff Service

```powershell
python -m uvicorn `
    services.handoff_service.app.main:app `
    --reload `
    --port 8200
```

## API Testing

Use FastAPI Swagger instead of manually constructing long request bodies in PowerShell.

### Handoff Service

Open:

```text
http://127.0.0.1:8200/docs
```

Use:

```text
POST /api/v1/handoffs
```

Example `Idempotency-Key`:

```text
relayops-test-key-0001
```

Example request body:

```json
{
  "conversation_id": "conv-1007",
  "customer_id": "cust-42",
  "channel": "whatsapp",
  "reason": "PAYMENT_FAILURE",
  "priority": "HIGH",
  "conversation_summary": "Customer reports being charged twice and requires human assistance."
}
```

### Queue Service

Open:

```text
http://127.0.0.1:8201/docs
```

Use:

```text
POST /internal/v1/assignments
```

Example:

```json
{
  "handoff_id": "handoff-test-001",
  "conversation_id": "conv-test-001",
  "required_skill": "billing",
  "priority": "HIGH"
}
```

## Escalation Routing

Example mappings:

```text
PAYMENT_FAILURE -> billing
CLAIM_DISPUTE   -> claims
POLICY_CHANGE   -> policy_servicing
```

The Handoff Service interprets escalation reasons. The Queue Service only receives the required skill.

## Handoff State Machine

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> ASSIGNING
    ASSIGNING --> ASSIGNED
    ASSIGNING --> WAITING_FOR_AGENT
    ASSIGNING --> RETRY_PENDING
    WAITING_FOR_AGENT --> ASSIGNING: Subsequent assignment attempt
    RETRY_PENDING --> ASSIGNING: Subsequent retry
```

The diagram describes logical state transitions. Automatic background retries and automatic wake-up for waiting handoffs are not implemented.

## Client Idempotency

The Handoff Service requires:

```http
Idempotency-Key: <operation-key>
```

Behavior:

| Request | Result |
|---|---|
| New key + payload A | New handoff |
| Same key + same payload A | Original handoff |
| Same key + different payload B | `409 Conflict` |
| Different key + same payload | Separate handoff |

## Queue Assignment Idempotency

The Queue Service uses `handoff_id` as the primary key for assignments.

If the Handoff Service retries the same assignment after a timeout, the Queue Service returns the original logical assignment instead of selecting a second agent.

## Retries

The Handoff Service retries transient-looking failures such as:

- connection failure
- timeout
- HTTP 500
- HTTP 502
- HTTP 503
- HTTP 504

Retries are bounded and use exponential backoff.

RelayOps does not blindly retry `NO_CAPACITY`.

## Concurrency Control

Agent selection runs inside a PostgreSQL transaction and uses:

```sql
FOR UPDATE SKIP LOCKED
```

Important invariant:

```text
active_load <= max_load
```

for every agent.

## Neon Schema Layout

```text
handoff.handoffs
queue.agents
queue.assignments
```

Example Neon query:

```sql
SELECT
    handoff_id,
    conversation_id,
    status,
    agent_id
FROM handoff.handoffs
ORDER BY created_at DESC;
```

Agent load:

```sql
SELECT
    agent_id,
    name,
    active_load,
    max_load
FROM queue.agents
ORDER BY agent_id;
```

Capacity safety check:

```sql
SELECT
    agent_id,
    active_load,
    max_load
FROM queue.agents
WHERE active_load > max_load;
```

Expected:

```text
0 rows
```

## Failure Behavior

### Queue Service unavailable

The handoff remains durable and becomes `RETRY_PENDING`.

### No available agent

The handoff becomes `WAITING_FOR_AGENT`.

### Handoff Service restart

Existing handoffs remain available because state is stored in Neon.

### Queue Service restart

Agent load and assignment state remain available because they are stored in Neon.

### Neon unavailable

RelayOps must fail rather than pretend a durable operation succeeded.

## Testing

Run:

```powershell
pytest -v
```

The integration suite includes a concurrency test that sends multiple assignment requests concurrently.

The important verification is not only that the HTTP calls succeed, but also that the database invariants remain correct.

## Observability and Local Monitoring

The `observability/` package contains modules for request context, structured logging, metrics, HTTP middleware and tracing. The `monitoring/` directory contains a Docker Compose configuration and Prometheus configuration for local monitoring.

| Component | Purpose |
| --- | --- |
| Structured logging | Request context and diagnostic logging |
| Prometheus | Application metrics and scraping |
| OpenTelemetry | Request tracing instrumentation |
| Grafana | Local monitoring and visualization tooling |

To start the configured monitoring stack from the repository root:

```powershell
docker compose -f monitoring/docker-compose.yml config
docker compose -f monitoring/docker-compose.yml up -d
```

Inspect `monitoring/docker-compose.yml` for the configured services and published ports, and `monitoring/prometheus/prometheus.yml` for scrape targets. Start both application services, exercise the APIs using Swagger, and inspect logs, metrics and trace export where configured. A configured OTLP receiver is required for collecting traces.

To stop the monitoring stack:

```powershell
docker compose -f monitoring/docker-compose.yml down
```

Local observability components are included; end-to-end trace collection, dashboard configuration and production monitoring readiness are not asserted here.

## Security Notes

Never commit `.env`.

Check:

```powershell
git ls-files .env
```

The command should return nothing.

## System Design Documentation

See:

```text
docs/system-design.md
```

for the detailed architecture, failure model, concurrency reasoning, scaling discussion, and design trade-offs.

## Current Limitations

RelayOps currently does not include:

- automatic background retry processing
- automatic wake-up for waiting handoffs
- authentication
- authorization
- tenant isolation
- rate limiting
- load balancing
- production-grade observability infrastructure and validated end-to-end trace collection
- event publishing
- advanced agent-routing strategies
- separate physical databases per service

## Future Improvements

Possible future additions:

- automatic retry worker
- agent availability events
- multi-tenant routing
- authentication and authorization
- rate limiting
- load balancing
- production monitoring, alerting and validated distributed trace collection
- audit event publishing
- SLA-aware routing
- language-aware agent matching

## Engineering Trade-offs

- Synchronous HTTP keeps the service interaction explicit but couples assignment availability to the Queue Service.
- A shared PostgreSQL instance simplifies local setup; separate schemas retain logical ownership without physical database isolation.
- Database-backed idempotency and row locks prioritize correctness during retries and concurrent assignment requests.
- Persisted state enables recovery after restarts, but automatic retry scheduling requires an additional worker.
- Message brokers, distributed caches and LLM functionality are deliberately outside the current scope.

See [system-design.md](docs/system-design.md) for additional design reasoning and scaling considerations.
