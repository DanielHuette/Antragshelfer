import json
from decimal import Decimal

import pytest

from antragshelfer.models import ModelSpec, Reply
from antragshelfer.sources import Passage

STROM_ANSWER = "Strom zahlen Sie aus dem Regelbedarf."


class ScriptedGateway:
    def __init__(self, answers: dict[str, list[dict[str, object] | str]]) -> None:
        self._answers = {key: iter(values) for key, values in answers.items()}
        self.calls: list[tuple[str, str]] = []

    def ask(self, task: str, spec: ModelSpec, system: str, user: str, max_tokens: int) -> Reply:
        self.calls.append((task, spec.key))
        answer = next(self._answers[spec.key])
        text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return Reply(text, 100, 20, Decimal("0.001"), 10.0)


@pytest.fixture
def passages() -> list[Passage]:
    return [
        Passage(
            "SGB II § 20 Abs. 1",
            "SGB II § 20 Regelbedarf",
            "(1) Der Regelbedarf umfasst insbesondere Ernährung, Kleidung, Körperpflege, Hausrat, "
            "Haushaltsenergie ohne die auf die Heizung entfallenden Anteile.",
            "https://www.gesetze-im-internet.de/sgb_2/__20.html",
            "Stand",
        ),
        Passage(
            "BA: Wohnen und Miete – Wohnen zur Miete",
            "Wohnen und Miete",
            "Wenn Sie Grundsicherungsgeld beziehen, übernimmt Ihr Jobcenter die Kosten für "
            "Unterkunft und Heizung in angemessener Höhe.",
            "https://www.arbeitsagentur.de/grundsicherung/wohnen",
            "abgerufen am 11.12.2026",
        ),
    ]


@pytest.fixture
def answered() -> dict[str, object]:
    return {
        "status": "answered",
        "sentences": [
            {
                "text": STROM_ANSWER,
                "de": STROM_ANSWER,
                "source": "SGB II § 20 Abs. 1",
                "quote": "Haushaltsenergie ohne die auf die Heizung entfallenden Anteile",
            }
        ],
        "confident": True,
    }


@pytest.fixture
def checked() -> dict[str, object]:
    return {"covered": [True]}


@pytest.fixture
def query_reply() -> dict[str, object]:
    return {
        "language": "de",
        "case": "general",
        "searches": ["Strom Haushaltsenergie", "Regelbedarf"],
        "core": "Wird Strom aus dem Regelbedarf bezahlt?",
    }


@pytest.fixture
def scripted() -> type[ScriptedGateway]:
    return ScriptedGateway
