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
    Sentence,
    abstain_message,
    draft_from_payload,
    evidence_problems,
    language_problems,
    needs_second_model,
    query_from_payload,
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
        {"confident": "yes"},
        {"sentences": []},
        {"sentences": "Strom."},
        {"sentences": ["Strom."]},
        {"sentences": [{"text": "Strom."}]},
        {"sentences": [{"text": "", "de": "Strom."}]},
    ],
)
def test_draft_from_payload_rejects_bad_fields(
    answered: dict[str, object], change: dict[str, object]
) -> None:
    with pytest.raises(ResponseFormatError):
        draft_from_payload({**answered, **change})


def _draft(source: str, quote: str, status: str = ANSWERED) -> Draft:
    return Draft(status, (Sentence("Antwort", "Antwort", Evidence(source, quote)),), True)


def _plain(status: str, confident: bool = True, text: str = "a") -> Draft:
    return Draft(status, (Sentence(text, text, None),), confident)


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
    assert evidence_problems(_plain(ANSWERED), passages) == ["answer without evidence"]
    assert evidence_problems(_plain(NOT_COVERED), passages) == []


@pytest.mark.parametrize(
    ("draft", "problems", "expected"),
    [
        (None, [], True),
        (_plain(ANSWERED), [], False),
        (_plain(ANSWERED), ["x"], True),
        (_plain(ANSWERED, False), [], True),
        (_plain(NOT_COVERED, False), [], True),
        (_plain(INDIVIDUAL_CASE, False), [], False),
        (_plain(INDIVIDUAL_CASE), ["x"], True),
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
    sentence = {"text": "Strom.", "de": "Strom.", "source": "SGB II § 20 Abs. 1"}
    wrong = {**answered, "sentences": [{**sentence, "quote": "erfunden " * 4}]}
    gateway = scripted(
        {"haiku": [query_reply, checked], "gemini_flash": [wrong], "sonnet": [answered]}
    )
    result = Helper(gateway, SearchIndex(passages)).ask("Was ist mit Strom?")
    assert result.status == ANSWERED
    assert [step.model for step in result.steps] == ["haiku", "gemini_flash", "sonnet"]


def test_helper_abstains_when_no_model_can_back_its_answer(
    scripted, passages, answered, query_reply
) -> None:
    wrong = {**answered, "sentences": [{"text": "Strom.", "de": "Strom."}]}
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
        "sentences": [{"text": "Fragen Sie Ihr Jobcenter.", "de": "Fragen Sie Ihr Jobcenter."}],
        "confident": False,
    }
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [case]})
    result = Helper(gateway, SearchIndex(passages)).ask("Steht mir Geld zu?")
    assert result.status == INDIVIDUAL_CASE
    assert ("answer", "sonnet") not in gateway.calls


def test_helper_lets_the_second_model_check_a_not_covered_draft(
    scripted, passages, query_reply
) -> None:
    gap = {
        "status": NOT_COVERED,
        "sentences": [{"text": "Weiß ich nicht.", "de": "Weiß ich nicht."}],
        "confident": True,
    }
    gateway = scripted({"haiku": [query_reply], "gemini_flash": [gap], "sonnet": [gap]})
    result = Helper(gateway, SearchIndex(passages)).ask("Was gilt?")
    assert result.status == NOT_COVERED
    assert gateway.calls[-1] == ("answer", "sonnet")


def test_helper_keeps_a_referral_when_doubt_is_ignored(scripted, passages, query_reply) -> None:
    case = {
        "status": NOT_COVERED,
        "sentences": [{"text": "Fragen Sie Ihr Jobcenter.", "de": "Fragen Sie Ihr Jobcenter."}],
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
    doubtful = _plain(ANSWERED, False)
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
    sentence = {"text": "a", "de": "a", "source": "[SGB II § 20 Abs. 1]", "quote": "q"}
    assert draft_from_payload({**answered, "sentences": [sentence]}).evidence[0].source == (
        "SGB II § 20 Abs. 1"
    )


def test_helper_shows_only_checked_quotes_beside_a_referral(scripted, passages) -> None:
    case = {
        "status": INDIVIDUAL_CASE,
        "sentences": [
            {
                "text": "Das hängt von Ihrem Fall ab.",
                "de": "Das hängt von Ihrem Fall ab.",
                "source": "SGB II § 99",
                "quote": "eine Regel, die es nicht gibt, gar nicht",
            },
            {
                "text": "Strom gehört zum Regelbedarf.",
                "de": "Strom gehört zum Regelbedarf.",
                "source": "SGB II § 20 Abs. 1",
                "quote": "Haushaltsenergie ohne die auf die Heizung",
            },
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
    assert bool(language_problems(_plain(ANSWERED, text=answer), language)) is expected


def test_german_answer_to_a_turkish_question_goes_to_the_second_model(
    scripted, passages, query_reply, checked
) -> None:
    sentence = {
        "text": "Ja, die Kosten für Unterkunft und Heizung werden übernommen, wenn sie passen.",
        "de": "Ja, die Kosten für Unterkunft und Heizung werden übernommen, wenn sie passen.",
        "source": "BA: Wohnen und Miete – Wohnen zur Miete",
        "quote": "übernimmt Ihr Jobcenter die Kosten für Unterkunft und Heizung",
    }
    german = {"status": ANSWERED, "sentences": [sentence], "confident": True}
    turkish_text = "Evet, Jobcenter konut ve ısınma masraflarını üstlenir."
    turkish = {**german, "sentences": [{**sentence, "text": turkish_text}]}
    query = {**query_reply, "language": "tr", "searches": ["Unterkunft Heizung"]}
    gateway = scripted({"haiku": [query, checked], "gemini_flash": [german], "sonnet": [turkish]})
    result = Helper(gateway, SearchIndex(passages)).ask("Kirayı kim öder?")
    assert result.answer == turkish_text


class _FailingFirstModel:
    def __init__(self, second: dict[str, object]) -> None:
        self.calls: list[tuple[str, str]] = []
        self._second = second

    def ask(self, task: str, spec, system: str, user: str, max_tokens: int):
        self.calls.append((task, spec.key))
        if spec.key == "gemini_flash":
            raise ProviderError("status 429 from openrouter")
        if task == "verify":
            return Reply('{"covered": [true]}', 1, 1, Decimal("0.001"), 1.0)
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


ENERGY = "Strom zahlen Sie aus dem Regelbedarf."
RENT = "Die Miete übernimmt das Jobcenter."
ENERGY_QUOTE = "Haushaltsenergie ohne die auf die Heizung entfallenden Anteile"
RENT_SOURCE = "BA: Wohnen und Miete – Wohnen zur Miete"
RENT_QUOTE = "übernimmt Ihr Jobcenter die Kosten für Unterkunft und Heizung"


def _two_sentence_answer(rent_quote: str | None = RENT_QUOTE) -> dict[str, object]:
    energy = {"text": ENERGY, "de": ENERGY, "source": "SGB II § 20 Abs. 1", "quote": ENERGY_QUOTE}
    rent = {"text": RENT, "de": RENT, "source": RENT_SOURCE, "quote": rent_quote}
    return {"status": ANSWERED, "sentences": [energy, rent], "confident": True}


def test_two_covered_sentences_stay_with_both_sources(scripted, passages) -> None:
    gateway = scripted(
        {"gemini_flash": [_two_sentence_answer()], "haiku": [{"covered": [True, True]}]}
    )
    result = Helper(gateway, SearchIndex(passages), second=None).answer(
        "Strom und Miete?", Query("de", ("Strom",)), passages
    )
    assert (result.status, result.answer) == (ANSWERED, f"{ENERGY} {RENT}")
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1", RENT_SOURCE]


def test_the_check_sees_each_german_sentence_beside_its_own_quote(passages) -> None:
    prompts: list[str] = []

    class Recording:
        def ask(self, task: str, spec, system: str, user: str, max_tokens: int) -> Reply:
            prompts.append(user)
            text = '{"covered": [true, true]}' if task == "verify" else ""
            if task == "answer":
                arabic = _two_sentence_answer()
                arabic["sentences"][0]["text"] = "الكهرباء من الاحتياج الأساسي."
                arabic["sentences"][1]["text"] = "يتحمل مركز العمل الإيجار."
                text = json.dumps(arabic, ensure_ascii=False)
            return Reply(text, 1, 1, Decimal("0.001"), 1.0)

    helper = Helper(Recording(), SearchIndex(passages), second=None)
    helper.answer("Strom?", Query("ar", ("Strom",)), passages)
    assert f"1. Satz: {ENERGY}\nZitat: {ENERGY_QUOTE}" in prompts[-1]
    assert f"2. Satz: {RENT}" in prompts[-1]
    assert "الكهرباء" not in prompts[-1]


def test_uncovered_later_sentence_is_dropped(scripted, passages) -> None:
    gateway = scripted(
        {"gemini_flash": [_two_sentence_answer()], "haiku": [{"covered": [True, False]}]}
    )
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom und Miete?", Query("de", ("Strom",)), passages)
    assert (result.status, result.answer) == (ANSWERED, ENERGY)
    assert [c.passage.id for c in result.citations] == ["SGB II § 20 Abs. 1"]
    assert result.steps[-1].escalate is True


def test_uncovered_first_sentence_means_no_answer(scripted, passages) -> None:
    gateway = scripted(
        {"gemini_flash": [_two_sentence_answer()], "haiku": [{"covered": [False, True]}]}
    )
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom und Miete?", Query("de", ("Strom",)), passages)
    assert (result.status, result.answer) == (NOT_COVERED, abstain_message("de"))


def test_quote_that_is_not_in_its_source_means_no_answer(scripted, passages) -> None:
    draft = _two_sentence_answer()
    draft["sentences"][1]["source"] = "SGB II § 20 Abs. 1"
    gateway = scripted({"gemini_flash": [draft], "haiku": [{"covered": [True, True]}]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom und Miete?", Query("de", ("Strom",)), passages)
    assert result.status == NOT_COVERED


def test_uncovered_sentence_goes_to_the_second_model(scripted, passages, answered, checked) -> None:
    gateway = scripted(
        {
            "gemini_flash": [_two_sentence_answer()],
            "haiku": [{"covered": [True, False]}, checked],
            "sonnet": [answered],
        }
    )
    result = Helper(gateway, SearchIndex(passages)).answer(
        "Strom und Miete?", Query("de", ("Strom",)), passages
    )
    assert result.answer == ENERGY
    assert gateway.calls[-2:] == [("answer", "sonnet"), ("verify", "haiku")]


@pytest.mark.parametrize("reply", ["kein JSON", {"covered": [True, True, True]}, {"covered": "ja"}])
def test_unreadable_check_means_no_answer(scripted, passages, answered, reply) -> None:
    gateway = scripted({"gemini_flash": [answered], "haiku": [reply]})
    helper = Helper(gateway, SearchIndex(passages), second=None)
    result = helper.answer("Strom?", Query("de", ("Strom",)), passages)
    assert result.status == NOT_COVERED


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
