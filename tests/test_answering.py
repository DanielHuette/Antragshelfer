import json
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
    language_problems,
    needs_second_model,
    query_from_payload,
    without_sentences,
)
from antragshelfer.errors import ProviderError, ResponseFormatError
from antragshelfer.models import Reply
from antragshelfer.prompts import Turn, answer_prompt, query_prompt
from antragshelfer.search import SearchIndex
from antragshelfer.sources import Passage


def test_query_from_payload_reads_language_and_searches() -> None:
    payload = {
        "language": "UK",
        "case": "general",
        "searches": [" Strom ", "Haushaltsenergie"],
        "core": " Zahlt man Strom selbst? ",
    }
    assert query_from_payload(payload) == Query(
        "uk", ("Strom", "Haushaltsenergie"), False, "Zahlt man Strom selbst?"
    )


def test_query_from_payload_keeps_the_first_four_searches() -> None:
    payload = {"language": "de", "case": "general", "searches": list("abcde"), "core": "c"}
    assert query_from_payload(payload).searches == ("a", "b", "c", "d")


def test_query_from_payload_reads_an_individual_case() -> None:
    payload = {"language": "de", "case": "individual", "searches": ["Vermögen"], "core": "x"}
    assert query_from_payload(payload).individual is True


@pytest.mark.parametrize(
    "payload",
    [
        {"language": "deu", "case": "general", "searches": ["x"], "core": "c"},
        {"language": "de", "case": "general", "searches": [" "], "core": "c"},
        {"language": "de", "case": "general", "searches": [], "core": "c"},
        {"language": "de", "case": "general", "searches": "x", "core": "c"},
        {"case": "general", "searches": ["x"], "core": "c"},
        {"language": "de", "searches": ["x"], "core": "c"},
        {"language": "de", "case": "personal", "searches": ["x"], "core": "c"},
        {"language": "de", "case": "general", "searches": ["x"]},
        {"language": "de", "case": "general", "searches": ["x"], "core": " "},
    ],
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
        (Draft(NOT_COVERED, "a", (), False), [], True),
        (Draft(INDIVIDUAL_CASE, "a", (), False), [], False),
        (Draft(INDIVIDUAL_CASE, "a", (), True), ["x"], True),
    ],
)
def test_needs_second_model(draft, problems, expected) -> None:
    assert needs_second_model(draft, problems) is expected


def test_abstain_message_falls_back_to_german() -> None:
    assert abstain_message("fr") == abstain_message("de")
    assert "Jobcenter" in abstain_message("tr")


def test_helper_stops_after_a_backed_first_answer(
    scripted, passages, answered, query_reply, checked
) -> None:
    gateway = scripted({"haiku": [query_reply, checked], "gemini_flash": [answered]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == ANSWERED
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]
    assert gateway.calls == [
        ("understand", "haiku"),
        ("answer", "gemini_flash"),
        ("verify", "haiku"),
    ]
    assert result.cost_usd == Decimal("0.003")


def test_helper_asks_the_second_model_when_a_quote_is_wrong(
    scripted, passages, answered, query_reply, checked
) -> None:
    wrong = {**answered, "evidence": [{"source": "SGB II § 20 Abs. 1", "quote": "erfunden " * 4}]}
    gateway = scripted(
        {"haiku": [query_reply, checked], "gemini_flash": [wrong], "sonnet": [answered]}
    )
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == ANSWERED
    assert [step.model for step in result.steps] == ["haiku", "gemini_flash", "sonnet"]


def test_helper_abstains_when_no_model_can_back_its_answer(
    scripted, passages, answered, query_reply
) -> None:
    wrong = {**answered, "evidence": []}
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [wrong], "sonnet": ["kein JSON"]})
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
        "confident": False,
    }
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [case]})
    result = Helper(gateway, SearchIndex(passages)).ask("Steht mir Geld zu?")
    assert result.status == INDIVIDUAL_CASE
    assert ("answer", "sonnet") not in gateway.calls


def test_helper_lets_the_second_model_check_a_not_covered_draft(
    scripted, passages, query_reply
) -> None:
    gap = {"status": NOT_COVERED, "answer": "Weiß ich nicht.", "evidence": [], "confident": True}
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [gap], "sonnet": [gap]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was gilt?")
    assert result.status == NOT_COVERED
    assert gateway.calls[-1] == ("answer", "sonnet")


def test_helper_keeps_a_referral_when_doubt_is_ignored(scripted, passages, query_reply) -> None:
    case = {
        "status": NOT_COVERED,
        "answer": "Fragen Sie Ihr Jobcenter.",
        "evidence": [],
        "confident": True,
    }
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [case]})
    result = Helper(gateway, SearchIndex(passages), escalate_on_doubt=False).ask("Was gilt?")
    assert result.status == NOT_COVERED
    assert ("answer", "sonnet") not in gateway.calls


def test_helper_without_second_model_abstains_on_doubt(
    scripted, passages, answered, checked
) -> None:
    gateway = scripted({"haiku": [checked], "gemini_flash": [{**answered, "confident": False}]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom?", Query("de", ("Strom",)), passages)
    assert result.status == ANSWERED
    assert result.steps[-1].escalate is True


def test_needs_second_model_can_ignore_doubt() -> None:
    doubtful = Draft(ANSWERED, "a", (), False)
    assert needs_second_model(doubtful, [], on_doubt=False) is False
    assert needs_second_model(doubtful, ["x"], on_doubt=False) is True


def test_helper_can_keep_doubtful_backed_answers(scripted, passages, answered, checked) -> None:
    gateway = scripted({"haiku": [checked], "gemini_flash": [{**answered, "confident": False}]})
    helper = Helper(gateway, SearchIndex(passages), escalate_on_doubt=False)
    result = helper.answer("Strom?", Query("de", ("Strom",)), passages)
    assert result.status == ANSWERED
    assert [step.model for step in result.steps] == ["gemini_flash"]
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
    gateway = scripted({"gemini_flash": [case]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Steht mir das zu?", Query("de", ("Strom",)), passages)
    assert result.status == INDIVIDUAL_CASE
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]


def test_prompts_without_history_stay_as_measured(passages) -> None:
    assert query_prompt("Strom?") == "<frage>\nStrom?\n</frage>"
    assert "bisheriges_gespraech" not in answer_prompt("Strom?", "de", False, passages)


def test_follow_up_sees_the_earlier_turn(
    scripted, passages, answered, query_reply, checked
) -> None:
    gateway = scripted({"haiku": [query_reply, checked], "gemini_flash": [answered]})
    earlier = Turn("Was ist mit Strom?", "Aus dem Regelbedarf.")
    helper = Helper(gateway, SearchIndex(passages))
    assert helper.ask("Und wer zahlt die Heizung?", [earlier]).status == ANSWERED
    assert "Was ist mit Strom?" in query_prompt("Und?", [earlier])
    assert "Aus dem Regelbedarf." in answer_prompt("Und?", "de", False, passages, [earlier])


def test_individual_flag_reaches_the_answer_prompt(passages) -> None:
    assert "Einzelfallfrage: ja" in answer_prompt("Wie viel?", "de", True, passages)
    assert "Einzelfallfrage: nein" in answer_prompt("Wie viel?", "de", False, passages)


@pytest.mark.parametrize(
    ("answer", "language", "expected"),
    [
        ("Ja, das Jobcenter zahlt die Miete, wenn sie angemessen ist.", "tr", True),
        ("Evet, Jobcenter kirayı öder (Kosten der Unterkunft und Heizung).", "tr", False),
        ("Ja, das Jobcenter zahlt die Miete, wenn sie angemessen ist.", "de", False),
    ],
)
def test_answer_in_german_to_a_foreign_question_is_a_problem(answer, language, expected) -> None:
    draft = Draft(ANSWERED, answer, (), True)
    assert bool(language_problems(draft, language)) is expected


def test_german_answer_to_a_turkish_question_goes_to_the_second_model(
    scripted, passages, query_reply, checked
) -> None:
    german = {
        "status": ANSWERED,
        "answer": "Ja, die Kosten für Unterkunft und Heizung werden übernommen, wenn sie passen.",
        "evidence": [
            {
                "source": "BA: Wohnen und Miete – Wohnen zur Miete",
                "quote": "übernimmt Ihr Jobcenter die Kosten für Unterkunft und Heizung",
            }
        ],
        "confident": True,
    }
    turkish = {**german, "answer": "Evet, Jobcenter konut ve ısınma masraflarını üstlenir."}
    query = {**query_reply, "language": "tr", "searches": ["Unterkunft Heizung"]}
    gateway = scripted({"haiku": [query, checked], "gemini_flash": [german], "sonnet": [turkish]})
    result = Helper(gateway, SearchIndex(passages)).ask("Kirayı kim öder?")
    assert result.answer == turkish["answer"]


class _FailingFirstModel:
    def __init__(self, second: dict[str, object]) -> None:
        self.calls: list[tuple[str, str]] = []
        self._second = second

    def ask(self, task: str, spec, system: str, user: str, max_tokens: int):
        self.calls.append((task, spec.key))
        if spec.key == "gemini_flash":
            raise ProviderError("status 429 from openrouter")
        if task == "verify":
            return Reply('{"sentences": []}', 1, 1, Decimal("0.001"), 1.0)
        return Reply(json.dumps(self._second, ensure_ascii=False), 1, 1, Decimal("0.001"), 1.0)


def test_unreachable_first_model_hands_the_question_to_the_second(passages, answered) -> None:
    gateway = _FailingFirstModel(answered)
    result = Helper(gateway, SearchIndex(passages)).answer(
        "Strom?", Query("de", ("Strom",)), passages
    )
    assert result.status == ANSWERED
    assert [(step.model, step.status) for step in result.steps] == [
        ("gemini_flash", "unavailable"),
        ("sonnet", "answered"),
    ]


def test_unreachable_last_model_raises(passages) -> None:
    gateway = _FailingFirstModel({})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    with pytest.raises(ProviderError):
        helper.answer("Strom?", Query("de", ("Strom",)), passages)


TWO_SENTENCES = "Strom zahlen Sie aus dem Regelbedarf. Die Miete übernimmt das Jobcenter."
ENERGY_QUOTE = "Haushaltsenergie ohne die auf die Heizung entfallenden Anteile"
RENT_SOURCE = "BA: Wohnen und Miete – Wohnen zur Miete"
RENT_QUOTE = "übernimmt Ihr Jobcenter die Kosten für Unterkunft und Heizung"


def _two_sentence_answer() -> dict[str, object]:
    evidence = [{"source": "SGB II § 20 Abs. 1", "quote": ENERGY_QUOTE}]
    return {"status": ANSWERED, "answer": TWO_SENTENCES, "evidence": evidence, "confident": True}


def _first_check() -> dict[str, object]:
    return {
        "sentences": [
            {
                "sentence": "Strom zahlen Sie aus dem Regelbedarf.",
                "source": "SGB II § 20 Abs. 1",
                "quote": ENERGY_QUOTE,
                "search": None,
            },
            {
                "sentence": "Die Miete übernimmt das Jobcenter.",
                "source": None,
                "quote": None,
                "search": "Unterkunft Heizung Miete",
            },
        ]
    }


def _second_check(backed: bool) -> dict[str, object]:
    entry = {"sentence": "Die Miete übernimmt das Jobcenter.", "search": None}
    entry |= (
        {"source": RENT_SOURCE, "quote": RENT_QUOTE} if backed else {"source": None, "quote": None}
    )
    return {"sentences": [entry]}


def test_unbacked_sentence_keeps_its_place_when_another_source_backs_it(scripted, passages) -> None:
    gateway = scripted(
        {"gemini_flash": [_two_sentence_answer()], "haiku": [_first_check(), _second_check(True)]}
    )
    energy = [passage for passage in passages if passage.id == "SGB II § 20 Abs. 1"]
    result = Helper(gateway, SearchIndex(passages)).answer(
        "Strom und Miete?", Query("de", ("Strom",)), energy
    )
    assert (result.status, result.answer) == (ANSWERED, TWO_SENTENCES)
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1", RENT_SOURCE]
    assert ("answer", "sonnet") not in gateway.calls


def test_sentence_no_source_backs_goes_to_the_second_model(
    scripted, passages, answered, checked
) -> None:
    gateway = scripted(
        {
            "gemini_flash": [_two_sentence_answer()],
            "haiku": [_first_check(), _second_check(False), checked],
            "sonnet": [answered],
        }
    )
    energy = [passage for passage in passages if passage.id == "SGB II § 20 Abs. 1"]
    result = Helper(gateway, SearchIndex(passages)).answer(
        "Strom und Miete?", Query("de", ("Strom",)), energy
    )
    assert result.answer == answered["answer"]
    assert gateway.calls[-2:] == [("answer", "sonnet"), ("verify", "haiku")]


def test_last_model_loses_only_the_sentence_no_source_backs(scripted, passages) -> None:
    gateway = scripted(
        {"gemini_flash": [_two_sentence_answer()], "haiku": [_first_check(), _second_check(False)]}
    )
    energy = [passage for passage in passages if passage.id == "SGB II § 20 Abs. 1"]
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom und Miete?", Query("de", ("Strom",)), energy)
    assert (result.status, result.answer) == (ANSWERED, "Strom zahlen Sie aus dem Regelbedarf.")
    assert result.steps[-1].escalate is True


def test_unreadable_check_means_no_answer(scripted, passages, answered) -> None:
    gateway = scripted({"gemini_flash": [answered], "haiku": ["kein JSON"]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom?", Query("de", ("Strom",)), passages)
    assert result.status == NOT_COVERED


@pytest.mark.parametrize(
    ("answer", "sentences", "expected"),
    [
        ("Eins. Zwei. Drei.", ["Zwei."], "Eins. Drei."),
        ("Eins. Zwei.", [], "Eins. Zwei."),
        ("Eins.", ["Eins."], ""),
    ],
)
def test_without_sentences(answer, sentences, expected) -> None:
    assert without_sentences(answer, sentences) == expected


def _ba(number: int) -> Passage:
    return Passage(
        f"BA: Miete {number}", "Miete", "Miete und Heizung zahlt das Jobcenter.", "u", "s"
    )


def _law(number: int, text: str) -> Passage:
    return Passage(f"SGB II § {number}", "Gesetz", text, "u", "s")


def test_search_adds_law_passages_when_the_ranking_has_too_few(scripted) -> None:
    others = [_ba(number) for number in range(20)]
    laws = [_law(22, "Miete wird übernommen."), _law(23, "Heizung wird übernommen.")]
    helper = Helper(scripted({}), SearchIndex([*others, *laws]))
    found = helper.search(Query("de", ("Miete Heizung",)))
    assert [p.id for p in found[-2:]] == ["SGB II § 22", "SGB II § 23"]
    assert len(found) == 16


def test_search_keeps_the_ranking_when_enough_law_passages_are_found(scripted) -> None:
    laws = [_law(number, "Miete und Heizung.") for number in range(20, 25)]
    helper = Helper(scripted({}), SearchIndex([*laws, _ba(1)]))
    found = helper.search(Query("de", ("Miete Heizung",)))
    assert len(found) == 6
