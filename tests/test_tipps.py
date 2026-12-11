import json
from decimal import Decimal

import pytest

from antragshelfer.formulare import Field, Question
from antragshelfer.sources import Passage
from antragshelfer.tipps import (
    TIP_TASKS,
    TipRequest,
    add_translations,
    ledger_cost,
    missing_languages,
    needs_tip,
    only_translations_missing,
    page_tips,
    tip_problems,
    write_tip,
    write_tips,
)

FORM_SOURCE = Passage("Formular HA, Frage 18", "Hauptantrag", "IBAN (22-stellig)", "u", "10/2026")
HINT_SOURCE = Passage(
    "Ausfüllhinweis: Konto",
    "Konto",
    "Die IBAN finden Sie in der Regel auf Ihrem Kontoauszug oder im Online-Banking.",
    "u",
    "10/2026",
)


def _request(options: int = 0) -> TipRequest:
    fields = [Field("txtfKontoIBAN", "text", 2, (0.0, 0.0, 1.0, 1.0), "IBAN")]
    fields += [
        Field("rbtn", "radio", 2, (0.0, 0.0, 1.0, 1.0), label, str(index))
        for index, label in enumerate(["Ja", "Nein"][:options])
    ]
    return TipRequest(
        "HA:18", Question(18, "IBAN (22-stellig)", 2, fields), [FORM_SOURCE, HINT_SOURCE]
    )


def _translation(options: int = 0) -> dict[str, object]:
    return {"question": "IBAN", "tip": "Tip", "options": ["Yes", "No"][:options]}


def _payload(**changes: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "tip": "Die IBAN steht auf Ihrem Kontoauszug.",
        "evidence": [
            {"source": "Ausfüllhinweis: Konto", "quote": "Die IBAN finden Sie in der Regel"}
        ],
        "mood": "erklaert",
        "translations": {language: _translation() for language in ("en", "uk", "ar", "tr", "ru")},
    }
    return {**payload, **changes}


def test_backed_tip_has_no_problems() -> None:
    assert tip_problems(_payload(), _request()) == []


def test_short_quote_is_accepted_when_it_is_the_whole_form_text() -> None:
    evidence = [{"source": "[Formular HA, Frage 18]", "quote": "IBAN (22-stellig)"}]
    assert tip_problems(_payload(evidence=evidence), _request()) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"evidence": []}, "tip without evidence"),
        (
            {"evidence": [{"source": "Ausfüllhinweis: Konto", "quote": "Bankkarte"}]},
            "quote from 'Ausfüllhinweis: Konto' is too short",
        ),
        (
            {
                "evidence": [
                    {
                        "source": "Ausfüllhinweis: Konto",
                        "quote": "Die IBAN steht auf der Bankkarte.",
                    }
                ]
            },
            "quote not found in 'Ausfüllhinweis: Konto'",
        ),
        ({"tip": " "}, "no tip"),
        ({"mood": "froh"}, "unknown mood"),
        (
            {"tip": "Die Quellen nennen dazu nichts weiter."},
            "tip talks about its sources instead of the form",
        ),
        (
            {"translations": {"en": _translation(), "uk": _translation(), "ar": _translation()}},
            "translation tr missing",
        ),
    ],
)
def test_unbacked_or_incomplete_tips_are_found(changes: dict[str, object], problem: str) -> None:
    assert problem in tip_problems(_payload(**changes), _request())


def test_translated_options_must_match_the_form_options() -> None:
    payload = _payload(translations={lang: _translation(1) for lang in ("en", "uk", "ar", "tr")})
    assert "translation en has the wrong number of options" in tip_problems(payload, _request(2))


def test_second_model_writes_the_tip_when_the_first_cannot_back_it(scripted) -> None:
    unbacked = _payload(evidence=[{"source": "Ausfüllhinweis: Konto", "quote": "erfundenes Zitat"}])
    gateway = scripted({"haiku": [unbacked], "sonnet": [_payload()]})
    record = write_tip(_request(), gateway)
    assert (record["model"], record["cost_usd"]) == ("sonnet", "0.002")


def test_tip_is_missing_when_no_model_can_back_it(scripted) -> None:
    gateway = scripted({"haiku": [_payload(evidence=[])], "sonnet": [_payload(mood="froh")]})
    record = write_tip(_request(), gateway)
    assert record == {"key": "HA:18", "missing": True, "cost_usd": str(Decimal("0.002"))}


def test_page_data_leaves_out_missing_tips() -> None:
    record = {
        "key": "HA:18",
        "tip": "T",
        "mood": "warnt",
        "translations": {},
        "evidence": [{"source": "B", "quote": "q"}, {"source": "A", "quote": "q"}],
    }
    tips = page_tips({"HA:18": record, "HA:19": {"key": "HA:19", "missing": True}})
    assert tips == {
        "HA:18": {"tip": "T", "mood": "warnt", "sources": ["A", "B"], "translations": {}}
    }


def test_stored_tips_are_written_again_when_missing_or_failing_todays_checks() -> None:
    passing = {"key": "HA:18", **_payload()}
    assert not needs_tip(passing, _request())
    assert needs_tip(None, _request())
    assert needs_tip({"key": "HA:18", "missing": True}, _request())
    assert needs_tip({**passing, "tip": "Laut Quelle steht hier die IBAN."}, _request())


def test_write_tips_rewrites_only_stored_tips_that_fail_the_checks(scripted, tmp_path) -> None:
    out = tmp_path / "tipps.jsonl"
    failing = {
        "key": "HA:18",
        **_payload(tip="Laut Quelle steht hier die IBAN."),
        "cost_usd": "0.5",
    }
    passing = {"key": "HA:19", **_payload(), "cost_usd": "0"}
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (failing, passing)) + "\n")
    second = TipRequest("HA:19", _request().question, _request().sources)
    gateway = scripted({"haiku": [_payload()]})
    written, missing = write_tips(
        [_request(), second],
        gateway,
        out,
        budget_usd=Decimal(1),
        spent=lambda: Decimal(0),
        concurrency=1,
    )
    assert (written, missing, gateway.calls) == (2, 0, [("tip", "haiku")])
    rewritten = [json.loads(line) for line in out.read_text().splitlines()][-1]
    assert (rewritten["key"], rewritten["cost_usd"]) == ("HA:18", "0.501")


def test_ledger_cost_adds_only_the_given_tasks(tmp_path) -> None:
    lines = [
        {"task": "tip", "cost_usd": "0.25"},
        {"task": "answer", "cost_usd": "1"},
        {"task": "tip", "cost_usd": "0.5"},
        {"task": "tip-translation", "cost_usd": "0.125"},
    ]
    (tmp_path / "2026-12-11.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    assert ledger_cost(tmp_path, TIP_TASKS) == Decimal("0.875")


def test_write_tips_stops_when_the_budget_is_spent(scripted, tmp_path) -> None:
    gateway = scripted({"haiku": []})
    written, missing = write_tips(
        [_request()],
        gateway,
        tmp_path / "tipps.jsonl",
        budget_usd=Decimal(1),
        spent=lambda: Decimal(1),
        concurrency=1,
    )
    assert (written, missing, gateway.calls) == (0, 0, [])


def test_stored_tip_without_a_new_language_gets_only_that_translation(scripted, tmp_path) -> None:
    out = tmp_path / "tipps.jsonl"
    old = _payload()
    old["translations"] = {k: v for k, v in old["translations"].items() if k != "ru"}
    out.write_text(json.dumps({"key": "HA:18", **old, "cost_usd": "0.5"}) + "\n")
    russian = {"question": "IBAN", "tip": "Совет", "options": []}
    gateway = scripted({"haiku": [russian]})
    written, missing = write_tips(
        [_request()],
        gateway,
        out,
        budget_usd=Decimal(1),
        spent=lambda: Decimal(0),
        concurrency=1,
    )
    record = json.loads(out.read_text().splitlines()[-1])
    assert (written, missing, gateway.calls) == (1, 0, [("tip-translation", "haiku")])
    assert record["translations"]["ru"] == russian
    assert (record["tip"], record["cost_usd"]) == (old["tip"], "0.501")


def test_translation_with_the_wrong_option_count_goes_to_the_second_model(scripted) -> None:
    record = {"key": "HA:18", **_payload(translations={}), "cost_usd": "0"}
    wrong = {"question": "Q", "tip": "T", "options": ["Да"]}
    right = {"question": "Q", "tip": "T", "options": ["Да", "Нет"]}
    gateway = scripted({"haiku": [wrong], "sonnet": [right]})
    result = add_translations(record, _request(options=2), ["ru"], gateway)
    assert result["translations"] == {"ru": right}


def test_failing_tip_is_rewritten_not_just_translated() -> None:
    record = {"key": "HA:18", **_payload(tip="Laut Quelle steht hier die IBAN."), "cost_usd": "0"}
    record["translations"] = {}
    assert not only_translations_missing(record, _request())
    assert missing_languages(record, _request()) == ["en", "uk", "ar", "tr", "ru"]
