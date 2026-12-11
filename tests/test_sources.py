import pytest

from antragshelfer.sources import (
    MAX_PASSAGE_CHARS,
    LawSource,
    Passage,
    PdfSource,
    ba_page,
    chapter_passages,
    drop_repeated,
    law_passages,
    legal_reference,
    normalize,
    split_long,
    summarize,
)

LAW_XML = """<dokumente>
<norm><metadaten><jurabk>SGB 2</jurabk>
<standangabe><standtyp>Stand</standtyp>
<standkommentar>zuletzt geändert durch Art. 1 G v. 1.1.2026</standkommentar></standangabe>
</metadaten></norm>
<norm><metadaten><enbez>§ 20</enbez><titel>Regelbedarf</titel></metadaten>
<textdaten><text><Content>
<P>(1) Der Regelbedarf umfasst <DL><DT>1.</DT><DD><LA>Ernährung,</LA></DD></DL> und mehr.</P>
<P>Fortsetzung ohne Nummer.</P>
<P>(2) Zweiter Absatz.</P>
<P>(3) (weggefallen)</P>
</Content></text></textdaten></norm>
<norm><metadaten><enbez>§ 21</enbez><titel>Mehrbedarfe</titel></metadaten>
<textdaten><text><Content><P>Ohne Absatz.</P></Content></text></textdaten></norm>
</dokumente>""".encode()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Grundsiche-\nrung", "Grundsicherung"),
        ("Grundsicherungsgeld-\nAntrag", "Grundsicherungsgeld- Antrag"),
        ("Bezugs\xadzeit", "Bezugszeit"),
        ("Höhe .  Weiter ,", "Höhe. Weiter,"),
        ("a\xa0b\n\tc", "a b c"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_law_passages_follow_the_absaetze() -> None:
    passages = law_passages(LawSource("SGB II", "Zweites Buch", "sgb_2", None), LAW_XML)
    assert [p.id for p in passages] == ["SGB II § 20 Abs. 1", "SGB II § 20 Abs. 2", "SGB II § 21"]
    assert (
        passages[0].text
        == "(1) Der Regelbedarf umfasst 1. Ernährung, und mehr. Fortsetzung ohne Nummer."
    )
    assert passages[0].url == "https://www.gesetze-im-internet.de/sgb_2/__20.html"
    assert passages[0].stand == "zuletzt geändert durch Art. 1 G v. 1.1.2026"


def test_law_passages_keep_only_selected_paragraphs() -> None:
    passages = law_passages(
        LawSource("SGB II", "Zweites Buch", "sgb_2", frozenset({"§ 21"})), LAW_XML
    )
    assert [p.id for p in passages] == ["SGB II § 21"]


def _passage(text: str) -> Passage:
    return Passage("X", "T", text, "u", "s")


def test_split_long_keeps_a_passage_at_the_limit() -> None:
    assert len(split_long(_passage("a" * MAX_PASSAGE_CHARS))) == 1


def test_split_long_splits_above_the_limit_at_sentences() -> None:
    sentence = "Wort " * 100 + "Ende."
    parts = split_long(_passage(" ".join([sentence] * 5)))
    assert [p.id for p in parts] == ["X (Teil 1)", "X (Teil 2)"]
    assert all(len(p.text) <= MAX_PASSAGE_CHARS for p in parts)


BA_HTML = """<html><body><main>
<header><h1>Wohnen und Miete</h1></header>
<h2 class="sr-only">Branding</h2>
<section><h2>Wohnen zur Miete</h2>
<p>Ihr Jobcenter übernimmt die Kosten für Unterkunft und Heizung in angemessener Höhe .
Mehr Text folgt hier.</p>
<ul><li>Erster Punkt der Liste mit genug Text.</li></ul></section>
<section><h2>Antworten auf häufig gestellte Fragen</h2>
<div class="accordion-item"><div class="accordion-header">
<button>Was ist mit den Stromkosten?</button></div>
<div class="accordion-collapse"><div class="accordion-body">
<p>Strom gehört zum Regelbedarf.</p></div></div></div>
<div class="accordion-item"><div class="accordion-header">
<button>Ist der Inhalt der Seite hilfreich für Sie?</button></div>
<div class="accordion-collapse"><p>Ja oder nein</p></div></div></section>
<h2>Ist der Inhalt der Seite hilfreich für Sie?</h2>
<p>Bewertung abgeben und noch viel mehr Text, der nicht hinein soll, weil er nichts sagt.</p>
</main></body></html>"""


def test_ba_page_keeps_each_faq_as_its_own_passage() -> None:
    passages, faqs = ba_page(BA_HTML, "/grundsicherung/wohnen", "abgerufen")
    assert [p.id for p in passages] == [
        "BA: Wohnen und Miete – Wohnen zur Miete",
        "BA: Wohnen und Miete – Frage: Was ist mit den Stromkosten?",
    ]
    assert "angemessener Höhe." in passages[0].text
    assert "Erster Punkt" in passages[0].text
    assert "Strom" not in passages[0].text
    assert passages[1].text == "Was ist mit den Stromkosten? Strom gehört zum Regelbedarf."
    assert [(f.question, f.answer) for f in faqs] == [
        ("Was ist mit den Stromkosten?", "Strom gehört zum Regelbedarf.")
    ]
    assert faqs[0].url == "https://www.arbeitsagentur.de/grundsicherung/wohnen"


def test_ba_page_without_main_content_gives_nothing() -> None:
    assert ba_page("<html><body><div>app</div></body></html>", "/x", "s") == ([], [])


def test_chapter_passages_use_contents_and_skip_running_headers() -> None:
    contents = [
        "Inhaltsverzeichnis",
        "8 Ihr Anspruch 36",
        "8.1 Wer hat",
        "Anspruch? 36",
        "8.2 Bedarfsgemeinschaft 40",
    ]
    header = "8 Ihr Anspruch auf Grund sicherungsleistungen"
    body = [
        header,
        "36",
        "8.1 Wer hat Anspruch?",
        "Anspruch haben Sie, wenn Sie erwerbsfähig sind und im Alter von 15 Jahren bis zur Rente.",
        header,
        "37",
        "30 Prozent des Regelbedarfs bleiben im Text stehen und gehören zum Kapitel.",
        header,
        "8.2 Bedarfsgemeinschaft",
        "Zur Bedarfsgemeinschaft gehören Partnerin oder Partner und die Kinder im Haushalt.",
        "Stichwortverzeichnis A–Z",
        "Anspruch 36",
    ]
    passages = chapter_passages(PdfSource("Merkblatt", "/m.pdf", 9, True), contents, body, "Stand")
    assert [p.id for p in passages] == [
        "Merkblatt, Kapitel 8.1 Wer hat Anspruch?",
        "Merkblatt, Kapitel 8.2 Bedarfsgemeinschaft",
    ]
    assert "30 Prozent des Regelbedarfs" in passages[0].text
    assert header not in passages[0].text
    assert "Stichwortverzeichnis" not in passages[1].text


def test_drop_repeated_removes_copies_and_numbers_equal_ids() -> None:
    first = Passage("A", "T", "eins", "u", "s")
    copy = Passage("B", "T", "eins", "u", "s")
    same_id = Passage("A", "T", "zwei", "u", "s")
    assert [p.id for p in drop_repeated([first, copy, same_id])] == ["A", "A (2)"]


def test_summarize_groups_by_document() -> None:
    passages = [
        Passage("SGB II § 20 Abs. 1", "SGB II § 20", "a", "u1", "Gesetz"),
        Passage("SGB II § 21", "SGB II § 21", "b", "u2", "Gesetz"),
        Passage("BA: Wohnen – Miete", "Wohnen", "c", "u3", "abgerufen"),
        Passage("Merkblatt X, Seite 1", "Merkblatt X", "d", "u4", "Datei"),
    ]
    assert [(s.title, s.passages, s.stand) for s in summarize(passages)] == [
        ("Zweites Buch Sozialgesetzbuch (SGB II)", 2, "Gesetz"),
        ("Seiten der Bundesagentur für Arbeit", 1, "abgerufen"),
        ("Merkblatt X", 1, "Datei"),
    ]


ANNEX_XML = """<dokumente>
<norm><metadaten><enbez>§ 28</enbez><titel>Ermittlung</titel></metadaten>
<textdaten><text><Content><P>(1) Text.</P></Content></text></textdaten></norm>
<norm><metadaten><enbez>Anlage</enbez><titel>(zu § 28)<BR/>Stufen in Euro</titel></metadaten>
<textdaten><text><Content><P><table><tgroup>
<thead><row><entry>gültig ab</entry><entry>Regel-<BR/> bedarfsstufe 1</entry>
<entry>Regel-<BR/> bedarfsstufe 2</entry></row></thead>
<tbody><row><entry>1. Januar 2025</entry><entry>563</entry><entry>506</entry></row>
<row><entry>1. Januar 2026</entry><entry>570</entry><entry>510</entry></row></tbody>
</tgroup></table></P>
<P>Regelbedarfsstufe 1:<BR/>Für jede erwachsene Person.</P></Content></text></textdaten></norm>
<norm><metadaten><enbez>Anlage</enbez><titel>(zu § 34)<BR/>Bedarf in Euro</titel></metadaten>
<textdaten><text><Content><P><noindex>(Fundstelle: BGBl.)</noindex></P><P><table><tgroup>
<thead><row><entry>gültig im<BR/> Kalenderjahr</entry><entry>erstes Halbjahr</entry></row></thead>
<tbody><row><entry>2026</entry><entry>130 Euro</entry></row></tbody>
</tgroup></table></P></Content></text></textdaten></norm>
</dokumente>""".encode()


def test_annex_passages_take_the_latest_table_row_and_the_definitions() -> None:
    source = LawSource("SGB XII", "Zwölftes Buch", "sgb_12", frozenset({"Anlage zu § 28"}))
    passages = law_passages(source, ANNEX_XML)
    assert [(p.id, p.text, p.url) for p in passages] == [
        (
            "SGB XII Anlage zu § 28 (1)",
            "Stufen in Euro, gültig ab 1. Januar 2026: "
            "Regelbedarfsstufe 1: 570 Euro; Regelbedarfsstufe 2: 510 Euro.",
            "https://www.gesetze-im-internet.de/sgb_12/anlage.html",
        ),
        (
            "SGB XII Anlage zu § 28 (2)",
            "Regelbedarfsstufe 1: Für jede erwachsene Person.",
            "https://www.gesetze-im-internet.de/sgb_12/anlage.html",
        ),
    ]


def test_annex_passages_skip_the_finding_note_and_count_the_annex_position() -> None:
    source = LawSource("SGB XII", "Zwölftes Buch", "sgb_12", frozenset({"Anlage zu § 34"}))
    passages = law_passages(source, ANNEX_XML)
    assert [(p.id, p.text, p.url) for p in passages] == [
        (
            "SGB XII Anlage zu § 34 (1)",
            "Bedarf in Euro, gültig im Kalenderjahr 2026: erstes Halbjahr: 130 Euro.",
            "https://www.gesetze-im-internet.de/sgb_12/anlage_1.html",
        )
    ]


def test_annexes_are_skipped_for_a_law_taken_whole() -> None:
    passages = law_passages(LawSource("SGB XII", "Zwölftes Buch", "sgb_12", None), ANNEX_XML)
    assert [p.id for p in passages] == ["SGB XII § 28 Abs. 1"]


@pytest.mark.parametrize(
    ("passage_id", "reference"),
    [
        ("SGB II § 20 Abs. 2", "§ 20 Abs. 2 SGB II"),
        ("SGB II § 22 Abs. 1 (Teil 2)", "§ 22 Abs. 1 SGB II"),
        ("SGB I § 60", "§ 60 SGB I"),
        ("SGB XII Anlage zu § 28 (1)", "Anlage zu § 28 SGB XII"),
        ("SGB X § 44 (2)", "§ 44 SGB X"),
        ("BA: Wohnen und Miete – Wohnen zur Miete", None),
        ("Merkblatt Grundsicherungsgeld, Kapitel 10", None),
    ],
)
def test_legal_reference(passage_id: str, reference: str | None) -> None:
    assert legal_reference(passage_id) == reference


def test_summarize_names_the_law_of_an_annex() -> None:
    passages = [Passage("SGB XII Anlage zu § 28 (1)", "SGB XII Anlage zu § 28", "a", "u", "G")]
    assert [(s.title, s.passages) for s in summarize(passages)] == [
        ("Zwölftes Buch Sozialgesetzbuch, Anlagen zu § 28 und § 34 (SGB XII)", 1)
    ]
