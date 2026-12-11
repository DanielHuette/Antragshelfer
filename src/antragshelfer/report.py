import json
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from antragshelfer.answering import ANSWERED, INDIVIDUAL_CASE
from antragshelfer.benchmark import JUDGE_FILE, QUERIES_FILE, judge_key, read_records
from antragshelfer.models import (
    COMPARED_MODELS,
    FIRST_ANSWER,
    HAIKU,
    MODELS_BY_KEY,
    PRICES_CHECKED,
    SONNET,
)
from antragshelfer.sources import SourceSummary
from antragshelfer.testset import ANSWERABLE, INDIVIDUAL_CASE_ITEM, NOT_COVERED_ITEM, Question
from antragshelfer.testset import cites_expected_source as cites_expected

EVIDENCE_ONLY = "@belege"
PRODUCTION = f"{FIRST_ANSWER.key}>{SONNET.key}"
Records = Mapping[str, dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Metrics:
    key: str
    label: str
    questions: int
    failures: int
    hit_rate: float
    source_rate: float
    invented: int
    invented_rate: float
    abstained_correctly: float
    individual_cases_recognised: float
    escalated: float
    cost_per_1000_usd: float
    latency_p50_ms: float
    latency_p95_ms: float
    hit_rate_by_language: dict[str, float]


def percent(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def combine(first: Records, second: Records, *, on_doubt: bool = True) -> dict[str, dict[str, Any]]:
    combined: dict[str, dict[str, Any]] = {}
    for key, record in first.items():
        hand_over = record.get("escalate") if on_doubt else not record.get("backed", True)
        if "error" in record or not hand_over:
            combined[key] = {**record, "escalated": False}
            continue
        follow_up = second[key]
        combined[key] = {
            **follow_up,
            "escalated": True,
            "cost_usd": str(Decimal(record["cost_usd"]) + Decimal(follow_up["cost_usd"])),
            "latency_ms": record["latency_ms"] + follow_up.get("latency_ms", 0),
        }
    return combined


def label_for(key: str) -> str:
    if ">" not in key:
        return MODELS_BY_KEY[key].label
    chain, _, rule = key.partition("@")
    first, second = chain.split(">")
    cases = "unbacked answers" if rule else "unsure or unbacked answers"
    return f"{MODELS_BY_KEY[first].label}, {cases} to {MODELS_BY_KEY[second].label}"


def metrics(
    key: str,
    records: Records,
    items: Sequence[Question],
    judgments: Records,
    queries: Records,
) -> Metrics:
    answerable = [item for item in items if item.kind == ANSWERABLE]
    hits = answered_answerable = right_source = invented = answers = 0
    abstained = individual = escalated = failures = 0
    costs: list[Decimal] = []
    latencies: list[float] = []
    hits_by_language: dict[str, list[int]] = {}
    for item in items:
        record = records[item.id]
        query = queries[item.id]
        costs.append(Decimal(record["cost_usd"]) + Decimal(query["cost_usd"]))
        latencies.append(record.get("latency_ms", 0) + query["latency_ms"])
        if "error" in record:
            failures += 1
            continue
        escalated += bool(record.get("escalated"))
        status = record["status"]
        answers += status == ANSWERED
        if item.kind == NOT_COVERED_ITEM:
            abstained += status != ANSWERED
            invented += status == ANSWERED
        elif item.kind == INDIVIDUAL_CASE_ITEM:
            individual += status == INDIVIDUAL_CASE
        elif status == ANSWERED:
            verdict = judgments[judge_key(item.id, record["answer"])]
            answered_answerable += 1
            hits += verdict["correct"]
            invented += verdict["invented"]
            cited = [citation["source"] for citation in record["citations"]]
            right_source += cites_expected(cited, item.sources)
            hits_by_language.setdefault(item.language, []).append(int(verdict["correct"]))
        if item.kind == ANSWERABLE and status != ANSWERED:
            hits_by_language.setdefault(item.language, []).append(0)
    not_covered = sum(1 for item in items if item.kind == NOT_COVERED_ITEM)
    individual_cases = sum(1 for item in items if item.kind == INDIVIDUAL_CASE_ITEM)
    ordered = sorted(latencies)
    return Metrics(
        key=key,
        label=label_for(key),
        questions=len(items),
        failures=failures,
        hit_rate=percent(hits, len(answerable)),
        source_rate=percent(right_source, answered_answerable),
        invented=invented,
        invented_rate=percent(invented, answers),
        abstained_correctly=percent(abstained, not_covered),
        individual_cases_recognised=percent(individual, individual_cases),
        escalated=percent(escalated, len(items)),
        cost_per_1000_usd=round(float(sum(costs, Decimal(0)) / len(items) * 1000), 3),
        latency_p50_ms=round(statistics.median(ordered)),
        latency_p95_ms=round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]),
        hit_rate_by_language={
            language: percent(sum(values), len(values))
            for language, values in sorted(hits_by_language.items())
        },
    )


def complete_systems(raw: Path, items: Sequence[Question]) -> dict[str, dict[str, dict[str, Any]]]:
    systems: dict[str, dict[str, dict[str, Any]]] = {}
    for path in sorted(raw.glob("*.jsonl")):
        if path.name in {QUERIES_FILE, JUDGE_FILE} or path.stem not in MODELS_BY_KEY:
            continue
        records = read_records(path)
        if all(item.id in records for item in items):
            systems[path.stem] = records
    return systems


def evaluate(raw: Path, items: Sequence[Question]) -> list[Metrics]:
    systems = complete_systems(raw, items)
    judgments = read_records(raw / JUDGE_FILE)
    queries = read_records(raw / QUERIES_FILE)
    results = [metrics(key, records, items, judgments, queries) for key, records in systems.items()]
    if SONNET.key in systems:
        for first in (HAIKU, *COMPARED_MODELS):
            if first.key in systems:
                for on_doubt in (True, False) if first == HAIKU else (True,):
                    key = f"{first.key}>{SONNET.key}" + ("" if on_doubt else EVIDENCE_ONLY)
                    combined = combine(systems[first.key], systems[SONNET.key], on_doubt=on_doubt)
                    results.append(metrics(key, combined, items, judgments, queries))
    return sorted(results, key=lambda m: (-m.hit_rate, m.invented, m.cost_per_1000_usd))


def by_key(results: Sequence[Metrics], key: str) -> Metrics:
    return next(result for result in results if result.key == key)


TABLE_HEADER = {
    "en": "| System | Correct answers | Right source | Invented | Not in sources: said so "
    "| Individual case recognised | Cost per 1,000 questions | Median time |",
    "de": "| System | Richtige Antworten | Richtige Quelle | Erfunden | Nicht in den Quellen: "
    "erkannt | Einzelfall erkannt | Kosten je 1.000 Fragen | Mittlere Zeit |",
}


def table(results: Sequence[Metrics], language: str) -> list[str]:
    lines = [TABLE_HEADER[language], "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for result in results:
        marker = " **(production)**" if result.key == PRODUCTION and language == "en" else ""
        marker = " **(im Betrieb)**" if result.key == PRODUCTION and language == "de" else marker
        lines.append(
            f"| {result.label}{marker} | {result.hit_rate} % | {result.source_rate} % "
            f"| {result.invented} | {result.abstained_correctly} % "
            f"| {result.individual_cases_recognised} % | ${result.cost_per_1000_usd:.2f} "
            f"| {result.latency_p50_ms / 1000:.1f} s |"
        )
    return lines


def write_report(
    results: Sequence[Metrics],
    items: Sequence[Question],
    sources: Sequence[SourceSummary],
    spending: dict[str, str],
    out: Path,
) -> None:
    counts = {
        kind: sum(1 for item in items if item.kind == kind)
        for kind in (ANSWERABLE, NOT_COVERED_ITEM, INDIVIDUAL_CASE_ITEM)
    }
    languages = sorted({item.language for item in items})
    summary = {
        "prices_checked": PRICES_CHECKED,
        "testset": {"questions": len(items), "kinds": counts, "languages": languages},
        "spending_usd": spending,
        "sources": [asdict(source) for source in sources],
        "production": asdict(by_key(results, PRODUCTION)),
        "systems": [asdict(result) for result in results],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    intro = {
        "en": [
            "# Measurement",
            "",
            f"{len(items)} questions: {counts[ANSWERABLE]} with an answer in the sources, "
            f"{counts[NOT_COVERED_ITEM]} without, {counts[INDIVIDUAL_CASE_ITEM]} individual cases; "
            f"languages {', '.join(languages)}. Every system gets the same search results. "
            "Costs include preparing the search. Prices checked "
            f"{PRICES_CHECKED}. Spent: Anthropic ${spending['Anthropic']}, "
            f"OpenRouter ${spending['OpenRouter']}.",
            "",
        ],
        "de": [
            "# Messung",
            "",
            f"{len(items)} Fragen: {counts[ANSWERABLE]} mit Antwort in den Quellen, "
            f"{counts[NOT_COVERED_ITEM]} ohne, {counts[INDIVIDUAL_CASE_ITEM]} Einzelfälle; "
            f"Sprachen {', '.join(languages)}. Alle Systeme bekommen dieselben Suchtreffer. "
            "Die Kosten enthalten die Vorbereitung der Suche. Preise geprüft am "
            f"{PRICES_CHECKED}. Ausgegeben: Anthropic {spending['Anthropic']} $, "
            f"OpenRouter {spending['OpenRouter']} $.",
            "",
        ],
    }
    for language, name in (("en", "benchmark.md"), ("de", "benchmark.de.md")):
        lines = [*intro[language], *table(results, language), ""]
        (out / name).write_text("\n".join(lines), encoding="utf-8")
