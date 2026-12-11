import json
from decimal import Decimal

import pytest

from antragshelfer.benchmark import JUDGE_FILE, judge_answers
from antragshelfer.errors import ResponseFormatError
from antragshelfer.testset import ANSWERABLE, Question

QUESTION = Question("faq38", ANSWERABLE, "de", "Strom?", "Aus dem Regelbedarf.", (), "u")
VERDICT = {"correct": True, "invented": False, "reason": "Trifft die Kernaussage."}
BROKEN = '{"correct": true, "invented": false, "reason": "Der Begriff „Strom" fehlt."}'


def _answer_file(tmp_path, passages) -> None:
    record = {
        "key": "faq38",
        "status": "answered",
        "answer": "Strom zahlen Sie aus dem Regelbedarf.",
        "citations": [{"source": passages[0].id, "quote": "Haushaltsenergie"}],
        "cost_usd": "0",
    }
    (tmp_path / "haiku.jsonl").write_text(json.dumps(record, ensure_ascii=False) + "\n")


def _judge(tmp_path, passages, gateway) -> int:
    return judge_answers(
        [QUESTION],
        passages,
        raw=tmp_path,
        gateway=gateway,
        money_left=lambda: Decimal(1),
        concurrency=1,
    )


def test_unreadable_verdict_is_asked_for_again(scripted, passages, tmp_path) -> None:
    _answer_file(tmp_path, passages)
    gateway = scripted({"sonnet": [BROKEN, VERDICT]})
    assert _judge(tmp_path, passages, gateway) == 1
    stored = json.loads((tmp_path / JUDGE_FILE).read_text().splitlines()[0])
    assert (stored["correct"], stored["cost_usd"]) == (True, "0.002")


def test_judging_stops_after_two_unreadable_verdicts(scripted, passages, tmp_path) -> None:
    _answer_file(tmp_path, passages)
    gateway = scripted({"sonnet": [BROKEN, BROKEN]})
    with pytest.raises(ResponseFormatError):
        _judge(tmp_path, passages, gateway)
    assert gateway.calls == [("judge", "sonnet"), ("judge", "sonnet")]
