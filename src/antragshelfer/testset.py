import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from antragshelfer.errors import HelperError
from antragshelfer.prompts import Turn

ANSWERABLE = "answerable"
NOT_COVERED_ITEM = "not_covered"
INDIVIDUAL_CASE_ITEM = "individual_case"
KINDS = frozenset({ANSWERABLE, NOT_COVERED_ITEM, INDIVIDUAL_CASE_ITEM})
SOURCE_BOUNDARY = frozenset(" (.,")


@dataclass(frozen=True, slots=True)
class Question:
    id: str
    kind: str
    language: str
    question: str
    reference: str
    sources: tuple[str, ...]
    origin: str
    history: tuple[Turn, ...] = ()


@dataclass(frozen=True, slots=True)
class NearMiss:
    id: str
    question: str


def load_near_misses(path: Path) -> list[NearMiss]:
    with path.open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    return [NearMiss(str(row["id"]), str(row["question"])) for row in rows]


def item_from_row(row: dict[str, object]) -> Question:
    sources = row.get("sources")
    if not isinstance(sources, list) or not all(isinstance(source, str) for source in sources):
        raise HelperError(f"sources of {row.get('id')!r} must be a list of texts")
    history = row.get("history", [])
    if not isinstance(history, list) or not all(
        isinstance(turn, dict) and {"question", "answer"} <= turn.keys() for turn in history
    ):
        raise HelperError(f"history of {row.get('id')!r} must list questions with answers")
    item = Question(
        id=str(row["id"]),
        kind=str(row["kind"]),
        language=str(row["language"]),
        question=str(row["question"]),
        reference=str(row["reference"]),
        sources=tuple(sources),
        origin=str(row["origin"]),
        history=tuple(Turn(str(turn["question"]), str(turn["answer"])) for turn in history),
    )
    if item.kind not in KINDS:
        raise HelperError(f"unknown kind {item.kind!r} in {item.id}")
    if (item.kind == ANSWERABLE) != bool(item.sources):
        raise HelperError(f"{item.id}: only answerable items name expected sources")
    return item


def load_testset(*paths: Path) -> list[Question]:
    items = []
    for path in paths:
        with path.open(encoding="utf-8") as handle:
            items += [item_from_row(json.loads(line)) for line in handle if line.strip()]
    ids = [item.id for item in items]
    if len(ids) != len(set(ids)):
        raise HelperError(f"duplicate item ids in {', '.join(map(str, paths))}")
    return items


def source_matches(cited: str, expected: str) -> bool:
    if not cited.startswith(expected):
        return False
    rest = cited[len(expected) :]
    return not rest or expected[-1] in SOURCE_BOUNDARY or rest[0] in SOURCE_BOUNDARY


def cites_expected_source(cited: Iterable[str], expected: Sequence[str]) -> bool:
    return any(source_matches(source, prefix) for source in cited for prefix in expected)
