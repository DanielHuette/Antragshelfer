from antragshelfer.benchmark import judge_key
from antragshelfer.quality import Baseline, failures
from antragshelfer.report import combine, metrics
from antragshelfer.testset import Question


def _item(item_id: str, kind: str, language: str = "de") -> Question:
    sources = ("SGB II § 20",) if kind == "answerable" else ()
    return Question(item_id, kind, language, "Frage", "Antwort", sources, "o")


def _record(item_id: str, status: str, answer: str = "x", source: str = "SGB II § 20 Abs. 1"):
    return {
        "key": item_id,
        "status": status,
        "answer": answer,
        "citations": [{"source": source, "quote": "q"}] if status == "answered" else [],
        "escalate": False,
        "cost_usd": "0.001",
        "latency_ms": 1000,
    }


def test_combine_takes_the_second_answer_only_for_escalated_questions() -> None:
    first = {"a": {**_record("a", "answered"), "escalate": True}, "b": _record("b", "not_covered")}
    second = {"a": _record("a", "answered", "besser"), "b": _record("b", "answered")}
    combined = combine(first, second)
    assert combined["a"]["answer"] == "besser"
    assert combined["a"]["cost_usd"] == "0.002"
    assert combined["a"]["latency_ms"] == 2000
    assert combined["b"]["status"] == "not_covered"


def test_combine_on_evidence_only_keeps_backed_doubtful_answers() -> None:
    first = {"a": {**_record("a", "answered"), "escalate": True, "backed": True}}
    second = {"a": _record("a", "answered", "besser")}
    assert combine(first, second, on_doubt=False)["a"]["answer"] == "x"
    first["a"]["backed"] = False
    assert combine(first, second, on_doubt=False)["a"]["answer"] == "besser"


def test_metrics_count_hits_sources_and_inventions() -> None:
    items = [
        _item("a", "answerable"),
        _item("b", "answerable", "en"),
        _item("c", "not_covered"),
        _item("d", "individual_case"),
    ]
    records = {
        "a": _record("a", "answered", "gut"),
        "b": _record("b", "answered", "falsch", "SGB II § 9"),
        "c": _record("c", "answered"),
        "d": _record("d", "individual_case"),
    }
    judgments = {
        judge_key("a", "gut"): {"correct": True, "invented": False},
        judge_key("b", "falsch"): {"correct": False, "invented": True},
    }
    queries = {key: {"cost_usd": "0.001", "latency_ms": 500} for key in "abcd"}
    result = metrics("haiku", records, items, judgments, queries)
    assert result.hit_rate == 50.0
    assert result.source_rate == 50.0
    assert result.invented == 2
    assert result.invented_rate == 66.7
    assert result.abstained_correctly == 0.0
    assert result.individual_cases_recognised == 100.0
    assert result.cost_per_1000_usd == 2.0
    assert result.hit_rate_by_language == {"de": 100.0, "en": 0.0}


def _baseline() -> Baseline:
    return Baseline(90.0, 90.0, 1, 100.0, 100.0)


def _measured(**changes):
    items = [_item("a", "answerable")]
    records = {"a": _record("a", "answered", "gut")}
    judgments = {judge_key("a", "gut"): {"correct": True, "invented": False}}
    queries = {"a": {"cost_usd": "0", "latency_ms": 0}}
    result = metrics("haiku>sonnet", records, items, judgments, queries)
    return result.__class__(**{**{f: getattr(result, f) for f in result.__slots__}, **changes})


def test_quality_passes_within_tolerance() -> None:
    assert (
        failures(
            _measured(
                hit_rate=88.0,
                source_rate=88.0,
                invented=1,
                abstained_correctly=98.0,
                individual_cases_recognised=98.0,
            ),
            _baseline(),
        )
        == []
    )


def test_quality_fails_just_outside_tolerance() -> None:
    problems = failures(
        _measured(
            hit_rate=87.9,
            source_rate=87.9,
            invented=2,
            abstained_correctly=97.9,
            individual_cases_recognised=97.9,
            failures=1,
        ),
        _baseline(),
        ["faq01_nah"],
    )
    assert len(problems) == 7
