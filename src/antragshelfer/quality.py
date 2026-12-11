import json
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from antragshelfer.answering import RECALLED, Helper
from antragshelfer.benchmark import (
    JUDGE_FILE,
    RecordFile,
    judge_answers,
    read_records,
    result_record,
)
from antragshelfer.errors import HelperError
from antragshelfer.models import SONNET, Gateway
from antragshelfer.report import PRODUCTION, Metrics, metrics
from antragshelfer.sources import Passage
from antragshelfer.testset import NearMiss, Question

RECORDS_FILE = "production.jsonl"
COMPARISON_FILE = "kostenwaechter.json"
HIT_RATE_TOLERANCE = 2.0
SOURCE_RATE_TOLERANCE = 2.0
INVENTED_TOLERANCE = 0
REFUSAL_TOLERANCE = 2.0


@dataclass(frozen=True, slots=True)
class Baseline:
    hit_rate: float
    source_rate: float
    invented: int
    abstained_correctly: float
    individual_cases_recognised: float


@dataclass(frozen=True, slots=True)
class MemoryUse:
    answers: int
    from_memory: int
    memory_cost_usd: Decimal
    fresh_cost_usd: Decimal


@dataclass(frozen=True, slots=True)
class Measurement:
    metrics: Metrics
    memory: MemoryUse


def memory_use(records: Sequence[dict[str, Any]]) -> MemoryUse:
    answered = [record for record in records if "error" not in record]
    recalled = [Decimal(record["cost_usd"]) for record in answered if record.get("memory")]
    fresh = [Decimal(record["cost_usd"]) for record in answered if not record.get("memory")]
    return MemoryUse(
        len(answered),
        len(recalled),
        sum(recalled, Decimal(0)) / len(recalled) if recalled else Decimal(0),
        sum(fresh, Decimal(0)) / len(fresh) if fresh else Decimal(0),
    )


def measure(
    phases: Sequence[Sequence[Question]],
    helper: Helper,
    *,
    passages: Sequence[Passage],
    gateway: Gateway,
    work: Path,
    budget_usd: Decimal,
    concurrency: int,
) -> Measurement:
    store = RecordFile(work / RECORDS_FILE)

    def run(item: Question) -> None:
        if item.id not in store.records:
            result = helper.ask(item.question, item.history)
            escalated = any(step.model == SONNET.key for step in result.steps)
            recalled = any(step.status == RECALLED for step in result.steps)
            store.add({**result_record(item, result), "escalated": escalated, "memory": recalled})

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for phase in phases:
            for future in [pool.submit(run, item) for item in phase]:
                future.result()

    def money_left() -> Decimal:
        spent = sum(
            (Decimal(r["cost_usd"]) for r in read_records(work / JUDGE_FILE).values()), Decimal(0)
        )
        return budget_usd - spent

    items = [item for phase in phases for item in phase]
    judge_answers(
        items, passages, raw=work, gateway=gateway, money_left=money_left, concurrency=concurrency
    )
    queries = {item.id: {"cost_usd": "0", "latency_ms": 0} for item in items}
    records = store.records
    result = metrics(PRODUCTION, records, items, read_records(work / JUDGE_FILE), queries)
    return Measurement(result, memory_use([records[item.id] for item in items]))


def false_recalls(helper: Helper, near_misses: Sequence[NearMiss]) -> list[str]:
    recalled = []
    for near in near_misses:
        query, _, _ = helper.understand(near.question)
        result, _ = helper.recall(query)
        if result is not None:
            recalled.append(near.id)
    return recalled


def write_comparison(
    old: Measurement,
    new: Measurement,
    near_misses: Sequence[NearMiss],
    recalled_wrongly: Sequence[str],
    path: Path,
) -> None:
    use = new.memory
    hit_share = use.memory_cost_usd / use.fresh_cost_usd if use.fresh_cost_usd else Decimal(0)
    old_cost = old.metrics.cost_per_1000_usd
    summary = {
        "questions": new.metrics.questions,
        "without_memory": asdict(old.metrics),
        "with_memory": asdict(new.metrics),
        "from_memory": use.from_memory,
        "memory_answer_cost_usd": f"{use.memory_cost_usd:.6f}",
        "fresh_answer_cost_usd": f"{use.fresh_cost_usd:.6f}",
        "memory_answer_cost_share": round(float(hit_share), 4),
        "saved_share": round(1 - new.metrics.cost_per_1000_usd / old_cost, 4) if old_cost else 0.0,
        "near_misses": len(near_misses),
        "recalled_wrongly": list(recalled_wrongly),
    }
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def failures(
    result: Metrics, baseline: Baseline, recalled_wrongly: Sequence[str] = ()
) -> list[str]:
    problems = []
    if recalled_wrongly:
        problems.append(f"memory answered different questions: {', '.join(recalled_wrongly)}")
    if result.failures:
        problems.append(f"{result.failures} questions failed")
    if result.hit_rate < baseline.hit_rate - HIT_RATE_TOLERANCE:
        problems.append(f"correct answers {result.hit_rate} % < baseline {baseline.hit_rate} %")
    if result.source_rate < baseline.source_rate - SOURCE_RATE_TOLERANCE:
        problems.append(f"right sources {result.source_rate} % < baseline {baseline.source_rate} %")
    if result.invented > baseline.invented + INVENTED_TOLERANCE:
        problems.append(f"{result.invented} invented answers > baseline {baseline.invented}")
    if result.abstained_correctly < baseline.abstained_correctly - REFUSAL_TOLERANCE:
        problems.append(
            f"not-covered questions recognised {result.abstained_correctly} % "
            f"< baseline {baseline.abstained_correctly} %"
        )
    if result.individual_cases_recognised < (
        baseline.individual_cases_recognised - REFUSAL_TOLERANCE
    ):
        problems.append(
            f"individual cases recognised {result.individual_cases_recognised} % "
            f"< baseline {baseline.individual_cases_recognised} %"
        )
    return problems


def baseline_from(result: Metrics) -> Baseline:
    return Baseline(
        result.hit_rate,
        result.source_rate,
        result.invented,
        result.abstained_correctly,
        result.individual_cases_recognised,
    )


def load_baseline(path: Path) -> Baseline:
    if not path.exists():
        raise HelperError(f"{path} does not exist; create it with 'antragshelfer kostenmessung'")
    return Baseline(**json.loads(path.read_text(encoding="utf-8")))


def save_baseline(baseline: Baseline, path: Path) -> None:
    path.write_text(json.dumps(asdict(baseline), indent=2) + "\n", encoding="utf-8")
