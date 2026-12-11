from decimal import Decimal

import httpx
import pytest
import respx

from antragshelfer.config import Settings
from antragshelfer.errors import ProviderError, ResponseFormatError
from antragshelfer.models import (
    ANTHROPIC_URL,
    COMPARED_MODELS,
    HAIKU,
    OPENROUTER_URL,
    CostLedger,
    Gateway,
    parse_json_object,
)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, anthropic_api_key="a", openrouter_api_key="o", max_attempts=2)


def test_parse_json_object_skips_text_around_it() -> None:
    assert parse_json_object('Hier: {"a": 1} danke') == {"a": 1}
    assert parse_json_object('[1] {"b": {"c": 2}}') == {"b": {"c": 2}}


def test_parse_json_object_without_object() -> None:
    with pytest.raises(ResponseFormatError):
        parse_json_object("keine Antwort [1, 2]")


@respx.mock
def test_anthropic_call_is_priced_and_booked(settings, tmp_path) -> None:
    respx.post(ANTHROPIC_URL).respond(
        json={
            "content": [{"type": "text", "text": '{"ok": true}'}],
            "usage": {"input_tokens": 1_000_000, "output_tokens": 100_000},
        }
    )
    ledger = CostLedger(tmp_path)
    gateway = Gateway(settings, ledger)
    reply = gateway.ask("answer", HAIKU, "system", "user", 100)
    assert reply.payload == {"ok": True}
    assert reply.cost_usd == Decimal("0.15")
    assert ledger.spent_today() == Decimal("0.15")


@respx.mock
def test_transient_errors_are_retried(settings, tmp_path) -> None:
    route = respx.post(ANTHROPIC_URL)
    route.side_effect = [
        httpx.Response(529),
        httpx.Response(200, json={"content": [{"text": "{}"}], "usage": {}}),
    ]
    gateway = Gateway(settings, CostLedger(tmp_path))
    assert gateway.ask("answer", HAIKU, "s", "u", 10).cost_usd == Decimal(0)
    assert route.call_count == 2


@respx.mock
def test_client_errors_are_not_retried(settings, tmp_path) -> None:
    route = respx.post(ANTHROPIC_URL).respond(400, json={"error": "bad"})
    with pytest.raises(ProviderError):
        Gateway(settings, CostLedger(tmp_path)).ask("answer", HAIKU, "s", "u", 10)
    assert route.call_count == 1


@respx.mock
def test_openrouter_cost_comes_from_the_bill(settings, tmp_path) -> None:
    respx.post(OPENROUTER_URL).respond(
        json={
            "choices": [{"message": {"content": '{"x": 1}'}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "cost": 0.0042},
        }
    )
    reply = Gateway(settings, CostLedger(tmp_path)).ask("answer", COMPARED_MODELS[0], "s", "u", 10)
    assert reply.cost_usd == Decimal("0.0042")


@respx.mock
def test_openrouter_without_cost_is_rejected(settings, tmp_path) -> None:
    respx.post(OPENROUTER_URL).respond(
        json={"choices": [{"message": {"content": "{}"}}], "usage": {}}
    )
    with pytest.raises(ResponseFormatError):
        Gateway(settings, CostLedger(tmp_path)).ask("answer", COMPARED_MODELS[0], "s", "u", 10)


def test_ledger_starts_at_zero(tmp_path) -> None:
    assert CostLedger(tmp_path / "neu").spent_today() == Decimal(0)
