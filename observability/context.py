from contextvars import ContextVar

# To keep everything isolated during async tasks
request_id_var: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)


def get_request_id() -> str | None:
    return request_id_var.get()
