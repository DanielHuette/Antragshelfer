from decimal import Decimal

import pytest

from antragshelfer.answering import (
    ANSWERED,
    INDIVIDUAL_CASE,
    NOT_COVERED,
    Draft,
    Evidence,
    Helper,
    Query,
    abstain_message,
    draft_from_payload,
    evidence_problems,
    needs_second_model,
    query_from_payload,
)
from antragshelfer.errors import ResponseFormatError
from antragshelfer.prompts import Turn, answer_prompt, query_prompt
from antragshelfer.search import SearchIndex


def test_query_from_payload_reads_language_and_search() -> None:
    assert query_from_payload({"language": "UK", "search": "Strom"}) == Query("uk", "Strom")


@pytest.mark.parametrize(
    "payload",
    [{"language": "deu", "search": "x"}, {"language": "de", "search": " "}, {"search": "x"}],
)
def test_query_from_payload_rejects_bad_fields(payload: dict[str, object]) -> None:
    with pytest.raises(ResponseFormatError):
        query_from_payload(payload)


def test_draft_from_payload_reads_everything(answered: dict[str, object]) -> None:
    draft = draft_from_payload(answered)
    assert draft.status == ANSWERED
    assert draft.confident is True
    assert draft.evidence[0].source == "SGB II § 20 Abs. 1"


@pytest.mark.parametrize(
    "change",
    [
        {"status": "maybe"},
        {"answer": ""},
        {"confident": "yes"},
        {"evidence": "SGB II"},
        {"evidence": ["SGB II"]},
        {"evidence": [{"source": "x"}]},
    ],
)
def test_draft_from_payload_rejects_bad_fields(
    answered: dict[str, object], change: dict[str, object]
) -> None:
    with pytest.raises(ResponseFormatError):
        draft_from_payload({**answered, **change})


def _draft(source: str, quote: str, status: str = ANSWERED) -> Draft:
    return Draft(status, "Antwort", (Evidence(source, quote),), True)


def test_evidence_problems_accepts_a_verbatim_quote(passages) -> None:
    draft = _draft("SGB II § 20 Abs. 1", "Haushaltsenergie ohne die auf die Heizung")
    assert evidence_problems(draft, passages) == []


def test_evidence_problems_accepts_other_quotation_marks_and_case(passages) -> None:
    draft = _draft("BA: Wohnen und Miete – Wohnen zur Miete", "ÜBERNIMMT IHR JOBCENTER die Kosten")
    assert evidence_problems(draft, passages) == []


@pytest.mark.parametrize(
    ("source", "quote", "problem"),
    [
        ("SGB II § 99", "Haushaltsenergie ohne die auf die Heizung", "unknown source"),
        ("SGB II § 20 Abs. 1", "Haushaltsenergie", "too short"),
        ("SGB II § 20 Abs. 1", "Haushaltsenergie mit der Heizung zusammen", "not found"),
    ],
)
def test_evidence_problems_finds_unbacked_evidence(passages, source, quote, problem) -> None:
    [found] = evidence_problems(_draft(source, quote), passages)
    assert problem in found


def test_evidence_problems_quote_length_limit(passages) -> None:
    text = "(1) Der Regelbedarf umfasst insbesondere"
    assert evidence_problems(_draft("SGB II § 20 Abs. 1", text[:20]), passages) == []
    assert evidence_problems(_draft("SGB II § 20 Abs. 1", text[:19]), passages) != []


def test_evidence_problems_requires_evidence_for_answers(passages) -> None:
    draft = Draft(ANSWERED, "Antwort", (), True)
    assert evidence_problems(draft, passages) == ["answer without evidence"]
    assert evidence_problems(Draft(NOT_COVERED, "Nein", (), True), passages) == []


@pytest.mark.parametrize(
    ("draft", "problems", "expected"),
    [
        (None, [], True),
        (Draft(ANSWERED, "a", (), True), [], False),
        (Draft(ANSWERED, "a", (), True), ["x"], True),
        (Draft(ANSWERED, "a", (), False), [], True),
        (Draft(NOT_COVERED, "a", (), False), [], False),
        (Draft(INDIVIDUAL_CASE, "a", (), True), [], False),
    ],
)
def test_needs_second_model(draft, problems, expected) -> None:
    assert needs_second_model(draft, problems) is expected


def test_abstain_message_falls_back_to_german() -> None:
    assert abstain_message("fr") == abstain_message("de")
    assert "Jobcenter" in abstain_message("tr")


def test_helper_stops_after_a_backed_first_answer(
    scripted, passages, answered, query_reply
) -> None:
    gateway = scripted({"haiku": [query_reply, answered]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == ANSWERED
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]
    assert gateway.calls == [("understand", "haiku"), ("answer", "haiku")]
    assert result.cost_usd == Decimal("0.002")


def test_helper_asks_the_second_model_when_a_quote_is_wrong(
    scripted, passages, answered, query_reply
) -> None:
    wrong = {**answered, "evidence": [{"source": "SGB II § 20 Abs. 1", "quote": "erfunden " * 4}]}
    gateway = scripted({"haiku": [query_reply, wrong], "sonnet": [answered]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == ANSWERED
    assert [step.model for step in result.steps] == ["haiku", "haiku", "sonnet"]


def test_helper_abstains_when_no_model_can_back_its_answer(
    scripted, passages, answered, query_reply
) -> None:
    wrong = {**answered, "evidence": []}
    gateway = scripted({"haiku": [query_reply, wrong], "sonnet": ["kein JSON"]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == NOT_COVERED
    assert result.answer == abstain_message("de")
    assert result.citations == ()


def test_helper_keeps_an_individual_case_from_the_first_model(
    scripted, passages, query_reply
) -> None:
    case = {
        "status": INDIVIDUAL_CASE,
        "answer": "Fragen Sie Ihr Jobcenter.",
        "evidence": [],
        "confident": True,
    }
    gateway = scripted({"haiku": [query_reply, case]})
    result = Helper(gateway, SearchIndex(passages)).ask("Steht mir Geld zu?")
    assert result.status == INDIVIDUAL_CASE
    assert ("answer", "sonnet") not in gateway.calls


def test_helper_without_second_model_abstains_on_doubt(scripted, passages, answered) -> None:
    gateway = scripted({"haiku": [{**answered, "confident": False}]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom?", Query("de", "Strom"), passages)
    assert result.status == ANSWERED
    assert result.steps[-1].escalate is True


def test_needs_second_model_can_ignore_doubt() -> None:
    doubtful = Draft(ANSWERED, "a", (), False)
    assert needs_second_model(doubtful, [], on_doubt=False) is False
    assert needs_second_model(doubtful, ["x"], on_doubt=False) is True


def test_helper_can_keep_doubtful_backed_answers(scripted, passages, answered) -> None:
    gateway = scripted({"haiku": [{**answered, "confident": False}]})
    helper = Helper(gateway, SearchIndex(passages), escalate_on_doubt=False)
    result = helper.answer("Strom?", Query("de", "Strom"), passages)
    assert result.status == ANSWERED
    assert [step.model for step in result.steps] == ["haiku"]
    assert result.steps[-1].backed is True


def test_draft_from_payload_strips_brackets_around_sources(answered) -> None:
    payload = {**answered, "evidence": [{"source": "[SGB II § 20 Abs. 1]", "quote": "q"}]}
    assert draft_from_payload(payload).evidence[0].source == "SGB II § 20 Abs. 1"


def test_helper_shows_only_checked_quotes_beside_a_referral(scripted, passages) -> None:
    case = {
        "status": INDIVIDUAL_CASE,
        "answer": "Das hängt von Ihrem Fall ab.",
        "evidence": [
            {"source": "SGB II § 99", "quote": "eine Regel, die es nicht gibt, gar nicht"},
            {"source": "SGB II § 20 Abs. 1", "quote": "Haushaltsenergie ohne die auf die Heizung"},
        ],
        "confident": True,
    }
    gateway = scripted({"haiku": [case]})
    helper = Helper(gateway, SearchIndex(passages))
    result = helper.answer("Steht mir das zu?", Query("de", "Strom"), passages)
    assert result.status == INDIVIDUAL_CASE
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]


def test_prompts_without_history_stay_as_measured(passages) -> None:
    assert query_prompt("Strom?") == "<frage>\nStrom?\n</frage>"
    assert "bisheriges_gespraech" not in answer_prompt("Strom?", "de", passages)


def test_follow_up_sees_the_earlier_turn(scripted, passages, answered, query_reply) -> None:
    gateway = scripted({"haiku": [query_reply, answered]})
    earlier = Turn("Was ist mit Strom?", "Aus dem Regelbedarf.")
    helper = Helper(gateway, SearchIndex(passages))
    assert helper.ask("Und wer zahlt die Heizung?", [earlier]).status == ANSWERED
    assert "Was ist mit Strom?" in query_prompt("Und?", [earlier])
    assert "Aus dem Regelbedarf." in answer_prompt("Und?", "de", passages, [earlier])
