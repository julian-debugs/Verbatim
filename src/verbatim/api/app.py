"""The routes. Every refusal says what the visitor can do, and none shows internal text."""

import json
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import NoReturn

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode, Tracer

from verbatim.api.engine import Engine
from verbatim.api.limits import DailyBudget, RateLimiter, seconds_to_header
from verbatim.api.schemas import AskRequest, AskResponse, to_response
from verbatim.config import Limits
from verbatim.llm.client import ProviderError
from verbatim.observability.tracing import get_tracer

STATIC = Path(__file__).parent / "static"
LOG = logging.getLogger("verbatim.api")
# The page loads only its own files. Styles and scripts are never inline.
POLICY = (
    "default-src 'self'; img-src 'self' data:; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


def _log(event: str, **fields: object) -> None:
    """One JSON line. It never holds the question or anything a provider returned."""
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        fields = {"trace_id": format(context.trace_id, "032x"), **fields}
    LOG.info(json.dumps({"event": event, **fields}))


def create_app(engine: Engine, limits: Limits, tracer: Tracer | None = None) -> FastAPI:
    tracer = tracer or get_tracer()
    app = FastAPI(title="verbatim", docs_url=None, redoc_url=None, openapi_url=None)
    rate = RateLimiter(limits.per_minute, 60)
    budget = DailyBudget(limits.per_day)
    app.state.gate = gate = threading.Lock()  # one question at a time

    @app.middleware("http")
    async def headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def refuse(
        status: int,
        detail: str,
        outcome: str,
        started: float,
        headers: dict[str, str] | None = None,
        *,
        failed: bool = False,
    ) -> NoReturn:
        span = trace.get_current_span()
        span.set_attribute("outcome", outcome)
        span.set_attribute("http.response.status_code", status)
        if failed:
            span.set_status(Status(StatusCode.ERROR, outcome))
        _log("ask", status=status, outcome=outcome, seconds=round(time.perf_counter() - started, 1))
        raise HTTPException(status, detail, headers=headers)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    def answer_request(body: AskRequest, request: Request) -> AskResponse:
        started = time.perf_counter()
        if len(body.question) > limits.max_question_chars:
            refuse(
                422,
                f"The question is longer than {limits.max_question_chars} characters.",
                "too_long",
                started,
            )
        client = request.client.host if request.client else "unknown"
        if (wait := rate.wait(client)) is not None:
            refuse(
                429,
                f"Too many questions. Try again in {seconds_to_header(wait)} seconds.",
                "rate_limited",
                started,
                {"Retry-After": seconds_to_header(wait)},
            )
        if not gate.acquire(blocking=False):
            refuse(
                503, "The service is busy with another question. Try again soon.", "busy", started
            )
        try:
            if not budget.take():
                refuse(
                    429,
                    "The limit of questions for today is reached. Try again tomorrow.",
                    "daily_limit",
                    started,
                )
            try:
                answer = engine.answer(body.question)
            except ProviderError as error:
                _log("provider_error", error=type(error).__name__)
                refuse(
                    503,
                    "The language model is not available right now. Try again later.",
                    "provider_error",
                    started,
                    failed=True,
                )
        finally:
            gate.release()
        seconds = time.perf_counter() - started
        outcome = answer.abstention or "answered"
        span = trace.get_current_span()
        span.set_attribute("outcome", outcome)
        span.set_attribute("http.response.status_code", 200)
        span.set_attribute("statements", len(answer.statements))
        span.set_attribute("rejected", len(answer.rejected))
        _log(
            "ask",
            status=200,
            outcome=outcome,
            seconds=round(seconds, 1),
            statements=len(answer.statements),
            rejected=len(answer.rejected),
            provider=answer.provider,
            model=answer.model,
        )
        return to_response(answer, seconds)

    @app.post("/ask")
    def ask(body: AskRequest, request: Request) -> AskResponse:
        with tracer.start_as_current_span(
            "ask", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                return answer_request(body, request)
            except HTTPException:
                raise
            except Exception as error:
                span.set_status(Status(StatusCode.ERROR, type(error).__name__))
                raise

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
