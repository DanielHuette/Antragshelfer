from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from kostenwaechter import MEMORY, AnswerStore

from antragshelfer import api
from antragshelfer.answering import Citation, Result, Step
from antragshelfer.config import Settings
from antragshelfer.errors import ProviderError
from antragshelfer.models import HAIKU, CostLedger, Reply
from antragshelfer.sources import write_jsonl


@pytest.mark.parametrize(
    ("text", "personal"),
    [
        ("Meine IBAN ist DE89 3704 0044 0532 0130 00", True),
        ("Schreiben Sie an max@beispiel.de", True),
        ("Rufen Sie 0251 4929292 an", True),
        ("Meine Nummer ist 962D0123456", True),
        ("Ich verdiene 1.050 Euro und zahle 620 Euro Miete", False),
        ("Seit dem 01.07.2026 gilt das Grundsicherungsgeld", False),
    ],
)
def test_contains_personal_data(text: str, personal: bool) -> None:
    assert api.contains_personal_data(text) is personal


@pytest.fixture
def client(tmp_path, monkeypatch, passages):
    write_jsonl(passages, tmp_path / "quellen.jsonl")
    settings = Settings(
        _env_file=None, anthropic_api_key="a", antragshelfer_daily_budget_usd="0.01"
    )

    def fake_ask(self, question, history=()):
        seen.append(list(history))
        if question == "kaputt":
            raise ProviderError("down")
        citation = Citation(passages[0], "Haushaltsenergie ohne die auf die Heizung")
        steps = (
            Step("haiku", "understood", (), Decimal("0.001"), 500.0),
            Step("haiku", "answered", (), Decimal("0.002"), 900.0),
        )
        return Result(
            "answered", "Aus dem Regelbedarf.", "de", (citation,), steps, Decimal("0.003"), 1400.0
        )

    seen: list[list[object]] = []
    monkeypatch.setattr(api.Helper, "ask", fake_ask)
    app = api.create_app(settings, tmp_path / "quellen.jsonl", tmp_path / "kosten")
    return TestClient(app), CostLedger(tmp_path / "kosten"), seen


def test_health(client) -> None:
    http, _, _ = client
    assert http.get("/antragshelfer/api/gesund").json() == {"status": "ok"}


def test_question_is_answered_with_sources(client) -> None:
    http, _, _ = client
    body = http.post("/antragshelfer/api/frage", json={"question": "Was ist mit Strom?"}).json()
    assert body["status"] == "answered"
    assert body["citations"][0]["url"].endswith("__20.html")
    assert body["models"] == ["haiku"]
    assert body["cost_usd"] == "0.003000"
    assert body["seconds"] == 1.4


@pytest.mark.parametrize(
    ("question", "status"), [("Was?", 422), ("x" * 501, 422), ("x" * 500, 200)]
)
def test_question_length(client, question, status) -> None:
    http, _, _ = client
    assert http.post("/antragshelfer/api/frage", json={"question": question}).status_code == status


def test_personal_data_is_refused(client) -> None:
    http, _, _ = client
    response = http.post(
        "/antragshelfer/api/frage", json={"question": "Meine Mail max@beispiel.de"}
    )
    assert response.status_code == 422
    assert "persönlichen Daten" in response.json()["error"]


def test_daily_budget_stops_answers(client) -> None:
    http, ledger, _ = client
    ledger.record("answer", HAIKU, Reply("{}", 1, 1, Decimal("0.01"), 1.0))
    response = http.post("/antragshelfer/api/frage", json={"question": "Was ist mit Strom?"})
    assert response.status_code == 503


def test_model_failure_is_reported(client) -> None:
    http, _, _ = client
    assert http.post("/antragshelfer/api/frage", json={"question": "kaputt"}).status_code == 502


def test_follow_up_questions_carry_the_conversation(client) -> None:
    http, _, seen = client
    turn = {"question": "Was ist mit Strom?", "answer": "Aus dem Regelbedarf."}
    body = {"question": "Und mit Heizung?", "history": [turn]}
    assert http.post("/antragshelfer/api/frage", json=body).status_code == 200
    assert [(t.question, t.answer) for t in seen[-1]] == [(turn["question"], turn["answer"])]


@pytest.mark.parametrize(("turns", "status"), [(4, 200), (5, 422)])
def test_conversation_length(client, turns, status) -> None:
    http, _, _ = client
    history = [{"question": "Frage?", "answer": "Antwort."}] * turns
    body = {"question": "Und weiter?", "history": history}
    assert http.post("/antragshelfer/api/frage", json=body).status_code == status


def test_personal_data_in_earlier_questions_is_refused(client) -> None:
    http, _, _ = client
    history = [{"question": "Meine Mail ist max@beispiel.de", "answer": "x"}]
    body = {"question": "Und weiter?", "history": history}
    assert http.post("/antragshelfer/api/frage", json=body).status_code == 422


def test_savings_are_reported(client, tmp_path) -> None:
    http, _, _ = client
    store = AnswerStore(tmp_path / "kosten" / api.MEMORY_FILE)
    store.log("model", Decimal("0.010"))
    store.log(MEMORY, Decimal("0.002"))
    body = http.get("/antragshelfer/api/ersparnis").json()
    assert body == {
        "requests": 2,
        "from_memory": 1,
        "spent_usd": "0.012000",
        "saved_usd": "0.008000",
        "saved_share": 0.4,
    }


def test_answer_names_the_legal_basis(client) -> None:
    http, _, _ = client
    body = http.post("/antragshelfer/api/frage", json={"question": "Was ist mit Strom?"}).json()
    assert body["answer"] == "Aus dem Regelbedarf.\n\nRechtsgrundlage: § 20 Abs. 1 SGB II"
