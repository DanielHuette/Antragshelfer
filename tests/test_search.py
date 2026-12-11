import pytest

from antragshelfer.search import SearchIndex, stem, terms
from antragshelfer.sources import Passage


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("leistungen", "leist"),
        ("kosten", "kost"),
        ("geld", "geld"),
        ("miete", "miet"),
        ("amt", "amt"),
    ],
)
def test_stem(word: str, expected: str) -> None:
    assert stem(word) == expected


def test_terms_drop_stopwords_and_mark_paragraphs() -> None:
    assert terms("Wer zahlt die Miete nach § 22?") == ["zahlt", "miet", "paragraf", "22"]


def test_search_ranks_the_matching_passage_first() -> None:
    index = SearchIndex(
        [
            Passage("a", "Wohnen", "Das Jobcenter übernimmt die Miete und die Heizung.", "u", "s"),
            Passage("b", "Strom", "Haushaltsenergie gehört zum Regelbedarf.", "u", "s"),
            Passage("c", "Arbeit", "Jede zumutbare Arbeit ist anzunehmen.", "u", "s"),
        ]
    )
    assert [p.id for p in index.search("Wer bezahlt meine Mieten?", 2)] == ["a"]


def test_search_returns_nothing_without_a_shared_term() -> None:
    index = SearchIndex([Passage("a", "T", "Heizung", "u", "s")])
    assert index.search("Elterngeld", 5) == []


def test_search_many_ranks_passages_found_by_several_queries_first(passages) -> None:
    index = SearchIndex(passages)
    found = index.search_many(["Heizung", "Unterkunft Kosten"], 2)
    assert [p.id for p in found] == [
        "BA: Wohnen und Miete – Wohnen zur Miete",
        "SGB II § 20 Abs. 1",
    ]


def test_search_many_keeps_only_accepted_passages(passages) -> None:
    index = SearchIndex(passages)
    found = index.search_many(["Heizung", "Unterkunft Kosten"], 5, lambda p: p.id.startswith("SGB"))
    assert found
    assert all(p.id.startswith("SGB") for p in found)
