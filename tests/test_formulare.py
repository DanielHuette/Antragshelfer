from pathlib import Path

import pytest

from antragshelfer.formulare import (
    FORMS_BY_KEY,
    ausfuellhinweise,
    hint_key,
    parse_blocks,
    parse_tooltip,
    read_form,
)

FORMS_DIR = Path("web/formulare")


@pytest.mark.parametrize(
    ("tooltip", "expected"),
    [
        (
            "1 - Vorname der antragstellenden Person",
            (1, "Vorname der antragstellenden Person", "Vorname der antragstellenden Person"),
        ),
        (
            "8 - Option 2 von 4 - Geschlecht der antragstellenden Person - Weiblich",
            (8, "Geschlecht der antragstellenden Person", "Weiblich", 2),
        ),
        ("18 - Bargeld - Name der Person - Zeile 3", (18, "Bargeld", "Name der Person", None, 3)),
        (
            "Tabelle 43, 45: Angaben zu Betriebseinnahmen - Kalendermonat",
            (43, "Tabelle 43, 45: Angaben zu Betriebseinnahmen", "Kalendermonat"),
        ),
        (
            "Ende des laufenden Bewilligungszeitraums",
            (
                None,
                "Ende des laufenden Bewilligungszeitraums",
                "Ende des laufenden Bewilligungszeitraums",
            ),
        ),
    ],
)
def test_tooltips_give_question_label_option_and_row(
    tooltip: str, expected: tuple[object, ...]
) -> None:
    tip = parse_tooltip(tooltip)
    padded = (*expected, None, None)[:5]
    assert (tip.number, tip.question, tip.label, tip.option, tip.row) == padded


@pytest.mark.parametrize(
    ("form_reference", "hint_title"),
    [
        ("Schule/Studium/Ausbildung", "Schule, Studium, Ausbildung"),
        ("Vertreter/in", "Vertreterin, Vertreter"),
        ("Kranken- und Pflegeversicherung", "Kranken- und Pflegeversicherung"),
    ],
)
def test_form_hint_references_match_hint_titles(form_reference: str, hint_title: str) -> None:
    assert hint_key(form_reference) == hint_key(hint_title)


def test_blocks_split_question_options_hints_skips_and_lead_in() -> None:
    page = (
        "Seite 2 von 8Jobcenter-HA - 10/2026\n"
        "D. Angaben zur Lebenssituation\n"
        "Geben Sie bitte Ihre Bankverbindung an. (Hinweis Konto)\n"
        "17 Kontoinhaberin/Kontoinhaber\n"
        "39 Sind Sie Schülerin/Schüler? \n"
        "(Hinweis Schule/Studium/Ausbildung)\n"
        " Ja (bitte fügen Sie Nachweise bei)\n"
        " Nein (weiter mit 42)\n"
        "57 Postleitzahl 58 Ort\n"
        "Bitte geben Sie an, was zutrifft.\n"
        "59 Waren Sie angestellt?\n"
        "  Männlich  Weiblich\n"
    )
    blocks = parse_blocks([page]).blocks
    assert blocks[17].note == "Geben Sie bitte Ihre Bankverbindung an. (Hinweis Konto)"
    assert blocks[17].hints == ["Konto"]
    assert blocks[17].section == ("D", "Angaben zur Lebenssituation")
    assert blocks[39].text == "Sind Sie Schülerin/Schüler?"
    assert blocks[39].hints == ["Schule/Studium/Ausbildung"]
    assert blocks[39].options == ["Ja (bitte fügen Sie Nachweise bei)", "Nein (weiter mit 42)"]
    assert blocks[39].skip_to == 42
    assert blocks[57].text == "Postleitzahl"
    assert blocks[58].text == "Ort"
    assert blocks[59].note == "Bitte geben Sie an, was zutrifft."
    assert blocks[59].options == ["Männlich", "Weiblich"]


def test_official_hints_are_read_per_topic() -> None:
    html = (
        "<main><div class='accordion-item'><button>Konto</button>"
        "<div class='accordion-collapse'>Die IBAN finden Sie auf dem Kontoauszug. "
        "Stand: 10/2026</div></div></main>"
    )
    hint = ausfuellhinweise(html)["konto"]
    assert (hint.title, hint.text, hint.stand) == (
        "Konto",
        "Die IBAN finden Sie auf dem Kontoauszug.",
        "10/2026",
    )


@pytest.mark.skipif(not (FORMS_DIR / FORMS_BY_KEY["HA"].file).exists(), reason="forms not loaded")
def test_main_application_is_read_with_fields_options_and_follow_up_forms() -> None:
    form = read_form(FORMS_BY_KEY["HA"], FORMS_DIR / FORMS_BY_KEY["HA"].file)
    questions = {q.number: q for section in form.sections for q in section.questions}
    assert form.stand == "10/2026"
    assert len(questions) == 83
    assert [f.label for f in questions[8].fields] == [
        "Männlich",
        "Weiblich",
        "Divers",
        "Keine Angabe",
    ]
    assert [(f.kind, f.value) for f in questions[15].fields] == [("radio", "0"), ("radio", "1")]
    assert questions[39].skip_to == 42
    assert questions[44].forms == ["MEB"]
    assert questions[3].fields[0].kind == "date"
    assert "H" in {section.letter for section in form.sections if not section.questions}
