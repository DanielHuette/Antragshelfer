import json
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from antragshelfer.answering import Helper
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
from antragshelfer.testset import Question

RECORDS_FILE = "production.jsonl"
HIT_RATE_TOLERANCE = 8.0
SOURCE_RATE_TOLERANCE = 10.0
INVENTED_TOLERANCE = 4
REFUSAL_TOLERANCE = 10.0


@dataclass(frozen=True, slots=True)
class Baseline:
    hit_rate: float
    source_rate: float
    invented: int
    abstained_correctly: float
    individual_cases_recognised: float


def measure(
    items: Sequence[Question],
    helper: Helper,
    *,
    passages: Sequence[Passage],
    gateway: Gateway,
    work: Path,
    budget_usd: Decimal,
    concurrency: int,
) -> Metrics:
    store = RecordFile(work / RECORDS_FILE)

    def run(item: Question) -> None:
        if item.id not in store.records:
            result = helper.ask(item.question)
            escalated = any(step.model == SONNET.key for step in result.steps)
            store.add({**result_record(item, result), "escalated": escalated})

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for future in [pool.submit(run, item) for item in items]:
            future.result()

    def money_left() -> Decimal:
        spent = sum(
            (Decimal(r["cost_usd"]) for r in read_records(work / JUDGE_FILE).values()), Decimal(0)
        )
        return budget_usd - spent

    judge_answers(
        items, passages, raw=work, gateway=gateway, money_left=money_left, concurrency=concurrency
    )
    queries = {item.id: {"cost_usd": "0", "latency_ms": 0} for item in items}
    return metrics(PRODUCTION, store.records, items, read_records(work / JUDGE_FILE), queries)


def failures(result: Metrics, baseline: Baseline) -> list[str]:
    problems = []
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
        raise HelperError(f"{path} does not exist; create it with 'antragshelfer quality --save'")
    return Baseline(**json.loads(path.read_text(encoding="utf-8")))


def save_baseline(baseline: Baseline, path: Path) -> None:
    path.write_text(json.dumps(asdict(baseline), indent=2) + "\n", encoding="utf-8")
