import logging
import threading

import pytest
from fastapi.testclient import TestClient

from verbatim.answering.pipeline import (
    CHECK_NOTE,
    DISCLAIMER,
    Answer,
    CheckedStatement,
    SourceRef,
)
from verbatim.api.app import create_app
from verbatim.config import Limits
from verbatim.llm.client import ProviderError
from verbatim.validation.citations import CheckedCitation
from verbatim.validation.schema import Citation

URL = "https://eur-lex.europa.eu/legal-content/EN/TXT/HTML/?uri=CELEX:32024R1689"
QUESTION = "Who is a deployer under the AI Act?"
SECRET_TEXT = "a question that must stay out of the logs"


def _answer(question: str, abstention: str | None = None) -> Answer:
    citation = CheckedCitation(
        Citation("ai-act", "Art. 3(4)", "uses an AI system"), None, URL, "2026-07-27"
    )
    statements = (
        () if abstention else (CheckedStatement("A deployer uses an AI system.", (citation,)),)
    )
    return Answer(
        question,
        "2026-12-17",
        statements,
        (),
        (SourceRef("ai-act", "Art. 3(4)", URL),),
        abstention,
        "fake",
        "fake-model",
    )


class FakeEngine:
    def __init__(self, abstention: str | None = None, error: Exception | None = None) -> None:
        self.abstention = abstention
        self.error = error
        self.asked: list[str] = []

    def answer(self, question: str) -> Answer:
        self.asked.append(question)
        if self.error:
            raise self.error
        return _answer(question, self.abstention)


LIMITS = Limits(max_question_chars=100, per_minute=3, per_day=10)


def _client(engine: FakeEngine | None = None, limits: Limits = LIMITS) -> TestClient:
    return TestClient(create_app(engine or FakeEngine(), limits))


def test_health() -> None:
    response = _client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ask_returns_statements_with_quote_source_and_the_notices() -> None:
    body = _client().post("/ask", json={"question": QUESTION}).json()
    (statement,) = body["statements"]
    assert statement["text"] == "A deployer uses an AI system."
    assert statement["citations"] == [
        {
            "act": "ai-act",
            "ref": "Art. 3(4)",
            "quote": "uses an AI system",
            "url": URL,
            "version_date": "2026-07-27",
        }
    ]
    assert body["abstention"] is None
    assert body["disclaimer"] == DISCLAIMER
    assert body["check_note"] == CHECK_NOTE
    assert body["sources"] == [{"act": "ai-act", "ref": "Art. 3(4)", "url": URL}]


def test_an_abstention_is_explained_and_still_carries_the_disclaimer() -> None:
    body = _client(FakeEngine("model_abstained")).post("/ask", json={"question": QUESTION}).json()
    assert body["statements"] == []
    assert body["abstention"] == "model_abstained"
    assert "no basis" in body["abstention_reason"]
    assert body["disclaimer"] == DISCLAIMER


def test_the_question_is_trimmed() -> None:
    engine = FakeEngine()
    _client(engine).post("/ask", json={"question": f"  {QUESTION}\n"})
    assert engine.asked == [QUESTION]


@pytest.mark.parametrize("question", ["", "   ", "ab", "x" * 101])
def test_a_question_that_is_empty_short_or_too_long_is_refused(question: str) -> None:
    engine = FakeEngine()
    response = _client(engine).post("/ask", json={"question": question})
    assert response.status_code == 422
    assert engine.asked == []


def test_the_rate_limit_is_per_client_and_names_the_wait() -> None:
    client = _client()
    for _ in range(3):
        assert client.post("/ask", json={"question": QUESTION}).status_code == 200
    response = client.post("/ask", json={"question": QUESTION})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1


def test_the_daily_limit_stops_everyone() -> None:
    client = _client(limits=Limits(100, 100, 2))
    assert client.post("/ask", json={"question": QUESTION}).status_code == 200
    assert client.post("/ask", json={"question": QUESTION}).status_code == 200
    response = client.post("/ask", json={"question": QUESTION})
    assert response.status_code == 429
    assert "today" in response.json()["detail"]


def test_a_second_question_while_one_runs_gets_a_busy_answer() -> None:
    app = create_app(FakeEngine(), LIMITS)
    gate: threading.Lock = app.state.gate
    assert gate.acquire(blocking=False)
    try:
        response = TestClient(app).post("/ask", json={"question": QUESTION})
    finally:
        gate.release()
    assert response.status_code == 503
    assert "busy" in response.json()["detail"]
    assert TestClient(app).post("/ask", json={"question": QUESTION}).status_code == 200


def test_a_busy_answer_does_not_use_up_the_daily_limit() -> None:
    app = create_app(FakeEngine(), Limits(100, 100, 1))
    gate: threading.Lock = app.state.gate
    gate.acquire()
    client = TestClient(app)
    assert client.post("/ask", json={"question": QUESTION}).status_code == 503
    gate.release()
    assert client.post("/ask", json={"question": QUESTION}).status_code == 200


def test_a_failing_provider_is_a_plain_message_without_its_text() -> None:
    engine = FakeEngine(error=ProviderError("gemini: key=SECRET123 rate limit"))
    response = _client(engine).post("/ask", json={"question": QUESTION})
    assert response.status_code == 503
    assert "SECRET123" not in response.text
    assert "language model" in response.json()["detail"]


def test_the_gate_is_released_after_an_error() -> None:
    engine = FakeEngine(error=ProviderError("down"))
    client = _client(engine)
    assert client.post("/ask", json={"question": QUESTION}).status_code == 503
    engine.error = None
    assert client.post("/ask", json={"question": QUESTION}).status_code == 200


def test_the_log_has_the_outcome_but_not_the_question(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="verbatim.api"):
        _client().post("/ask", json={"question": SECRET_TEXT + " about deployers"})
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "ask" in text
    assert '"status": 200' in text
    assert SECRET_TEXT not in text


def test_the_page_names_the_disclaimer_and_limits_what_it_may_load() -> None:
    response = _client().get("/")
    assert response.status_code == 200
    assert "not legal advice" in response.text.lower()
    assert "confidential" in response.text.lower()
    policy = response.headers["content-security-policy"]
    assert "default-src 'self'" in policy
    assert "unsafe-inline" not in policy
    assert response.headers["x-content-type-options"] == "nosniff"


def test_the_script_does_not_write_html() -> None:
    script = _client().get("/static/app.js")
    assert script.status_code == 200
    assert "innerHTML" not in script.text


def test_the_docs_pages_are_off() -> None:
    client = _client()
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
