import json
from pathlib import Path

import pytest

from antragshelfer.errors import HelperError
from antragshelfer.sources import read_passages
from antragshelfer.testset import (
    ANSWERABLE,
    cites_expected_source,
    item_from_row,
    load_testset,
    source_matches,
)

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.mark.parametrize(
    ("cited", "expected", "match"),
    [
        ("SGB II § 7 Abs. 1", "SGB II § 7", True),
        ("SGB II § 7a", "SGB II § 7", False),
        ("SGB II § 21 Abs. 2", "SGB II § 2", False),
        ("SGB II § 7", "SGB II § 7", True),
        ("SGB II § 22 Abs. 1 (Teil 2)", "SGB II § 22 Abs. 1", True),
        ("Merkblatt, Kapitel 8.7.1 Angemessene Kosten", "Merkblatt, Kapitel 8.7", True),
        ("Merkblatt, Kapitel 8.70 Neu", "Merkblatt, Kapitel 8.7", False),
        ("BA: Wohnen und Miete – Wohnen zur Miete", "BA: Wohnen und Miete", True),
        ("SGB II § 7 Abs. 1", "SGB II § 7 ", True),
    ],
)
def test_source_matches(cited: str, expected: str, match: bool) -> None:
    assert source_matches(cited, expected) is match


def test_cites_expected_source_needs_one_hit() -> None:
    assert cites_expected_source(["SGB II § 9", "SGB II § 20 Abs. 1"], ["SGB II § 20"])
    assert not cites_expected_source([], ["SGB II § 20"])


def _row(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": "x",
        "kind": ANSWERABLE,
        "language": "de",
        "question": "Frage?",
        "reference": "Antwort",
        "sources": ["SGB II § 20"],
        "origin": "o",
    }
    row.update(changes)
    return row


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "other"},
        {"sources": []},
        {"kind": "not_covered"},
        {"sources": "SGB II"},
        {"history": "Frage?"},
        {"history": [{"question": "Frage?"}]},
    ],
)
def test_item_from_row_rejects_inconsistent_rows(changes: dict[str, object]) -> None:
    with pytest.raises(HelperError):
        item_from_row(_row(**changes))


def test_every_expected_source_exists_in_the_passages() -> None:
    ids = [passage.id for passage in read_passages(DATA / "quellen.jsonl")]
    items = load_testset(DATA / "pruefsatz.jsonl")
    missing = [
        (item.id, prefix)
        for item in items
        for prefix in item.sources
        if not any(source_matches(passage_id, prefix) for passage_id in ids)
    ]
    assert missing == []


def test_testset_covers_all_kinds_and_languages() -> None:
    items = load_testset(DATA / "pruefsatz.jsonl")
    assert {item.kind for item in items} == {"answerable", "not_covered", "individual_case"}
    assert {item.language for item in items} == {"de", "en", "uk", "ar", "tr", "ru"}


def test_item_from_row_reads_the_conversation() -> None:
    item = item_from_row(_row(history=[{"question": "Wer zahlt?", "answer": "Das Amt."}]))
    assert [(turn.question, turn.answer) for turn in item.history] == [("Wer zahlt?", "Das Amt.")]
    assert item_from_row(_row()).history == ()


def test_load_testset_joins_files_and_rejects_duplicates(tmp_path: Path) -> None:
    first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    first.write_text(json.dumps(_row(id="a")) + "\n", encoding="utf-8")
    second.write_text(json.dumps(_row(id="b")) + "\n", encoding="utf-8")
    assert [item.id for item in load_testset(first, second)] == ["a", "b"]
    with pytest.raises(HelperError, match="duplicate"):
        load_testset(first, first)
