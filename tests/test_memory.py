from decimal import Decimal
from pathlib import Path

import pytest
from kostenwaechter import AnswerStore, Kostenwaechter

from antragshelfer.answering import (
    ANSWERED,
    NOT_RECALLED,
    RECALLED,
    UNDERSTOOD,
    Helper,
    memory_ask,
)
from antragshelfer.models import SONNET
from antragshelfer.quality import MemoryUse, false_recalls, memory_use
from antragshelfer.search import SearchIndex
from antragshelfer.testset import NearMiss

MATCH = {"match": 1}
QUOTE = "Haushaltsenergie ohne die auf die Heizung entfallenden Anteile"


@pytest.fixture
def store(tmp_path: Path) -> AnswerStore:
    return AnswerStore(tmp_path / "speicher.sqlite3")


@pytest.fixture
def build(scripted, passages, store):
    def make(answers, **options):
        gateway = scripted(answers)
        memory = Kostenwaechter(store, memory_ask(gateway))
        return gateway, Helper(gateway, SearchIndex(passages), memory=memory, **options)

    return make


def test_repeated_question_is_answered_from_memory(
    build, store, answered, query_reply, checked
) -> None:
    gateway, assistant = build(
        {"haiku": [query_reply, checked, query_reply, MATCH], "gemini_flash": [answered]}
    )
    first = assistant.ask("Was ist mit Strom?")
    second = assistant.ask("Wer zahlt meinen Strom?")
    assert second.status == ANSWERED
    assert second.answer == first.answer
    assert second.citations == first.citations
    assert [(step.model, step.status) for step in second.steps] == [
        ("haiku", UNDERSTOOD),
        ("memory", RECALLED),
    ]
    assert second.cost_usd == Decimal("0.002")
    assert [task for task, _ in gateway.calls[3:]] == ["understand", "memory-match"]
    savings = store.savings()
    assert (savings.requests, savings.from_memory) == (2, 1)


def test_question_in_another_language_gets_the_translated_answer(
    build, answered, query_reply, checked
) -> None:
    turkish = {**query_reply, "language": "tr"}
    translation = {"answer": "Elektriği temel ihtiyaçtan ödersiniz."}
    _, assistant = build(
        {
            "haiku": [query_reply, checked, turkish, MATCH, translation],
            "gemini_flash": [answered],
        }
    )
    assistant.ask("Was ist mit Strom?")
    result = assistant.ask("Elektrik kim öder?")
    assert result.answer == translation["answer"]
    assert result.language == "tr"
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]


def test_individual_case_is_never_stored_or_looked_up(build, store, query_reply) -> None:
    individual = {**query_reply, "case": "individual"}
    case = {
        "status": "individual_case",
        "sentences": [{"text": "Das prüft Ihr Jobcenter.", "de": "Das prüft Ihr Jobcenter."}],
        "confident": True,
    }
    _, assistant = build({"haiku": [individual], "gemini_flash": [case]})
    result = assistant.ask("Ich habe 812 Euro Miete, ist das zu viel?")
    assert all(step.model != "memory" for step in result.steps)
    assert store.core_questions() == []


def test_doubtful_answer_is_not_stored(build, store, answered, query_reply, checked) -> None:
    doubtful = {**answered, "confident": False}
    _, assistant = build({"haiku": [query_reply, checked], "gemini_flash": [doubtful]}, second=None)
    assistant.ask("Was ist mit Strom?")
    assert store.core_questions() == []


def test_answer_with_removed_sentence_is_not_stored(build, store, answered, query_reply) -> None:
    extra = "Das Amt zahlt jede Stromrechnung."
    longer = {**answered, "sentences": [*answered["sentences"], {"text": extra, "de": extra}]}
    unbacked = {"covered": [True, False]}
    _, assistant = build({"haiku": [query_reply, unbacked], "gemini_flash": [longer]}, second=None)
    result = assistant.ask("Was ist mit Strom?")
    assert result.answer == "Strom zahlen Sie aus dem Regelbedarf."
    assert store.core_questions() == []


def test_stored_answer_with_unknown_source_is_answered_anew(
    build, store, answered, query_reply, checked
) -> None:
    unknown = {"citations": [{"source": "weg", "quote": "x" * 30}]}
    store.add(query_reply["core"], "de", "Alt.", unknown)
    _, assistant = build({"haiku": [query_reply, MATCH, checked], "gemini_flash": [answered]})
    result = assistant.ask("Was ist mit Strom?")
    assert result.answer == "Strom zahlen Sie aus dem Regelbedarf."
    assert ("memory", NOT_RECALLED) in [(step.model, step.status) for step in result.steps]
    assert result.cost_usd == Decimal("0.004")


def test_memory_use_compares_recalled_with_fresh_answers() -> None:
    records = [
        {"cost_usd": "0.002", "memory": True},
        {"cost_usd": "0.010", "memory": False},
        {"cost_usd": "0.020"},
        {"error": "down", "cost_usd": "0"},
    ]
    assert memory_use(records) == MemoryUse(3, 1, Decimal("0.002"), Decimal("0.015"))
    assert memory_use([]) == MemoryUse(0, 0, Decimal(0), Decimal(0))


def test_false_recalls_lists_near_misses_the_memory_answered(build, store, query_reply) -> None:
    citation = {"source": "SGB II § 20 Abs. 1", "quote": QUOTE}
    store.add(query_reply["core"], "de", "Aus dem Regelbedarf.", {"citations": [citation]})
    near = [NearMiss("a_nah", "Zahlt das Amt Strom?")]
    _, assistant = build({"haiku": [query_reply, {"match": None}]})
    assert false_recalls(assistant, near) == []
    _, assistant = build({"haiku": [query_reply, MATCH]})
    assert false_recalls(assistant, near) == ["a_nah"]


def test_memory_ask_uses_the_given_model(scripted) -> None:
    gateway = scripted({"sonnet": [{"answer": "x"}]})
    reply = memory_ask(gateway, SONNET)("memory-translate", "system", "user")
    assert reply.text == '{"answer": "x"}'
    assert gateway.calls == [("memory-translate", "sonnet")]
