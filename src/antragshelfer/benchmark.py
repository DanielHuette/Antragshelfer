import hashlib
import json
import logging
import threading
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from antragshelfer.answering import ANSWERED, Helper, Query, Result
from antragshelfer.errors import BudgetExceededError, ProviderError, ResponseFormatError
from antragshelfer.models import HAIKU, SONNET, Gateway, ModelSpec
from antragshelfer.prompts import JUDGE_SYSTEM, judge_prompt
from antragshelfer.search import SearchIndex
from antragshelfer.sources import Passage
from antragshelfer.testset import ANSWERABLE, Question

logger = logging.getLogger(__name__)

QUERIES_FILE = "queries.jsonl"
JUDGE_FILE = "judge.jsonl"
JUDGE_MAX_TOKENS = 1000
JUDGE_ATTEMPTS = 2

MoneyLeft = Callable[[], Decimal]


def read_records(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    records: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                records[record["key"]] = record
    return records


class RecordFile:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.records = read_records(path)
        self._lock = threading.Lock()

    def add(self, record: dict[str, Any]) -> None:
        with self._lock:
            self.records[record["key"]] = record
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def result_record(item: Question, result: Result) -> dict[str, Any]:
    last = result.steps[-1]
    return {
        "key": item.id,
        "status": result.status,
        "answer": result.answer,
        "citations": [{"source": c.passage.id, "quote": c.quote} for c in result.citations],
        "escalate": last.escalate,
        "backed": last.backed,
        "steps": [
            {**asdict(step), "cost_usd": str(step.cost_usd), "problems": list(step.problems)}
            for step in result.steps
        ],
        "cost_usd": str(result.cost_usd),
        "latency_ms": round(result.latency_ms),
    }


def spent_usd(records: Iterable[dict[str, Any]]) -> Decimal:
    return sum((Decimal(record.get("cost_usd", "0")) for record in records), Decimal(0))


def anthropic_spent(raw: Path) -> Decimal:
    total = Decimal(0)
    for path in raw.glob("*.jsonl"):
        if path.stem in {SONNET.key, HAIKU.key} or path.name in {QUERIES_FILE, JUDGE_FILE}:
            total += spent_usd(read_records(path).values())
    return total


def prepare_queries(
    items: Sequence[Question], helper: Helper, raw: Path, money_left: MoneyLeft
) -> dict[str, Query]:
    store = RecordFile(raw / QUERIES_FILE)
    for item in items:
        if item.id in store.records:
            continue
        if money_left() <= 0:
            raise BudgetExceededError("Anthropic budget used up while preparing queries")
        query, cost, latency = helper.understand(item.question)
        store.add(
            {
                "key": item.id,
                "language": query.language,
                "searches": list(query.searches),
                "individual": query.individual,
                "cost_usd": str(cost),
                "latency_ms": round(latency),
            }
        )
    return {
        key: Query(record["language"], tuple(record["searches"]), record["individual"])
        for key, record in store.records.items()
    }


def run_model(
    spec: ModelSpec,
    items: Sequence[Question],
    queries: dict[str, Query],
    *,
    gateway: Gateway,
    index: SearchIndex,
    raw: Path,
    money_left: MoneyLeft,
    concurrency: int,
) -> int:
    store = RecordFile(raw / f"{spec.key}.jsonl")
    helper = Helper(gateway, index, first=spec, second=None)
    pending = [
        item for item in items if item.id not in store.records or "error" in store.records[item.id]
    ]

    def run(item: Question) -> None:
        if money_left() <= 0:
            raise BudgetExceededError(f"budget used up before {spec.key} answered {item.id}")
        query = queries[item.id]
        try:
            result = helper.answer(item.question, query, helper.search(query))
        except ProviderError as error:
            logger.warning("%s failed on %s: %s", spec.key, item.id, error)
            store.add({"key": item.id, "error": str(error), "cost_usd": "0"})
            return
        store.add(result_record(item, result))

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for future in [pool.submit(run, item) for item in pending]:
            future.result()
    return sum(1 for record in store.records.values() if "error" not in record)


def judge_key(item_id: str, answer: str) -> str:
    digest = hashlib.sha256(f"{JUDGE_SYSTEM}\n{answer}".encode()).hexdigest()[:16]
    return f"{item_id}:{digest}"


def judge_answers(
    items: Sequence[Question],
    passages: Sequence[Passage],
    *,
    raw: Path,
    gateway: Gateway,
    money_left: MoneyLeft,
    concurrency: int,
) -> int:
    by_passage = {passage.id: passage for passage in passages}
    store = RecordFile(raw / JUDGE_FILE)
    by_id = {item.id: item for item in items}
    wanted: dict[str, tuple[Question, dict[str, Any]]] = {}
    for path in raw.glob("*.jsonl"):
        if path.name in {QUERIES_FILE, JUDGE_FILE}:
            continue
        for record in read_records(path).values():
            item = by_id.get(record["key"])
            if item is None or item.kind != ANSWERABLE or record.get("status") != ANSWERED:
                continue
            key = judge_key(item.id, record["answer"])
            if key not in store.records:
                wanted[key] = (item, record)

    def judge(key: str, item: Question, record: dict[str, Any]) -> None:
        if money_left() <= 0:
            raise BudgetExceededError("Anthropic budget used up while judging")
        cited = list({c["source"]: by_passage[c["source"]] for c in record["citations"]}.values())
        prompt = judge_prompt(item.question, item.reference, record["answer"], cited)
        cost = Decimal(0)
        for attempt in range(1, JUDGE_ATTEMPTS + 1):
            reply = gateway.ask("judge", SONNET, JUDGE_SYSTEM, prompt, JUDGE_MAX_TOKENS)
            cost += reply.cost_usd
            try:
                verdict = reply.payload
                break
            except ResponseFormatError:
                if attempt == JUDGE_ATTEMPTS:
                    raise
        if not isinstance(verdict.get("correct"), bool) or not isinstance(
            verdict.get("invented"), bool
        ):
            raise ProviderError(f"unreadable verdict for {key}: {verdict}")
        store.add(
            {
                "key": key,
                "correct": verdict["correct"],
                "invented": verdict["invented"],
                "reason": str(verdict.get("reason", "")),
                "cost_usd": str(cost),
            }
        )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(judge, key, *value) for key, value in wanted.items()]
        for future in futures:
            future.result()
    return len(store.records)


def anthropic_money_left(raw: Path, budget: Decimal) -> MoneyLeft:
    return lambda: budget - anthropic_spent(raw)
