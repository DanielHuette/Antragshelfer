import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx
import uvicorn
from kostenwaechter import AnswerStore, Kostenwaechter

from antragshelfer.answering import Helper, memory_ask
from antragshelfer.api import MEMORY_FILE, create_app
from antragshelfer.benchmark import (
    anthropic_money_left,
    anthropic_spent,
    judge_answers,
    prepare_queries,
    read_records,
    run_model,
    spent_usd,
)
from antragshelfer.config import Settings
from antragshelfer.deploy import deploy, write_status
from antragshelfer.errors import HelperError
from antragshelfer.formulare import download, read_forms, read_hints, write_forms
from antragshelfer.models import (
    ANTHROPIC,
    COMPARED_MODELS,
    HAIKU,
    MODELS_BY_KEY,
    OPENROUTER,
    SONNET,
    CostLedger,
    Gateway,
    ModelSpec,
)
from antragshelfer.quality import (
    COMPARISON_FILE,
    Measurement,
    baseline_from,
    failures,
    false_recalls,
    load_baseline,
    measure,
    save_baseline,
    write_comparison,
)
from antragshelfer.report import evaluate, write_report
from antragshelfer.search import SearchIndex
from antragshelfer.sources import USER_AGENT, fetch, read_passages, summarize
from antragshelfer.testset import Question, load_near_misses, load_testset
from antragshelfer.tipps import TIP_TASKS, ledger_cost, write_page_files, write_tips
from antragshelfer.tipps import requests as tip_requests

logger = logging.getLogger("antragshelfer")

PASSAGES = Path("data/quellen.jsonl")
FAQ = Path("data/faq.jsonl")
TESTSET = Path("data/pruefsatz.jsonl")
MEMORY_SET = Path("data/speichersatz.jsonl")
NEAR_MISSES = Path("data/fastgleich.jsonl")
RESULTS = Path("results")
BASELINE = RESULTS / "quality_baseline.json"
QUALITY_WORK = Path("/opt/privat/antragshelfer/zustand/qualitaet")
COMPARISON_WORK = Path("/opt/privat/antragshelfer/zustand/kostenmessung")
LEDGER = Path("/opt/privat/antragshelfer/daten/kosten")
ENV_FILE = Path("/root/.env")
FORM_PDFS = Path("web/formulare")
FORM_DATA = Path("data/formulare.json")
TIP_RECORDS = Path("data/formular_tipps.jsonl")


def _settings(env_file: Path) -> Settings:
    return Settings(_env_file=env_file)


def _index(path: Path) -> SearchIndex:
    if not path.exists():
        raise HelperError(f"{path} does not exist; create it with 'antragshelfer sources'")
    return SearchIndex(list(read_passages(path)))


def _select(names: str) -> list[ModelSpec]:
    if names == "all":
        return [HAIKU, SONNET, *COMPARED_MODELS]
    unknown = [name for name in names.split(",") if name not in MODELS_BY_KEY]
    if unknown:
        raise HelperError(f"unknown systems {unknown}; choose from {', '.join(MODELS_BY_KEY)}")
    return [MODELS_BY_KEY[name] for name in names.split(",")]


def cmd_sources(args: argparse.Namespace) -> None:
    passages, faqs = fetch(args.passages, args.faq, date.today())
    print(f"{passages} passages written to {args.passages}, {faqs} questions to {args.faq}")


def cmd_forms(args: argparse.Namespace) -> None:
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=60, follow_redirects=True) as client:
        hints = download(client, args.pdfs)
    forms = read_forms(args.pdfs)
    write_forms(forms, hints, args.out)
    questions = sum(len(section.questions) for form in forms for section in form.sections)
    print(f"{len(forms)} forms, {questions} questions, {len(hints)} hints written to {args.out}")


def cmd_tips(args: argparse.Namespace) -> None:
    forms = read_forms(args.pdfs)
    items = tip_requests(forms, read_hints(args.forms), _index(args.passages))
    ledger = args.raw.parent / "kosten"
    gateway = Gateway(_settings(args.env_file), CostLedger(ledger))
    try:
        written, missing = write_tips(
            items,
            gateway,
            args.raw,
            budget_usd=Decimal(args.budget),
            spent=lambda: ledger_cost(ledger, TIP_TASKS),
            concurrency=args.concurrency,
        )
    finally:
        gateway.close()
    cost = ledger_cost(ledger, TIP_TASKS)
    write_page_files(forms, read_hints(args.forms), read_records(args.raw), args.pdfs, cost)
    print(f"{written} tips written, {missing} without a backed tip, page data in {args.pdfs}")


def cmd_ask(args: argparse.Namespace) -> None:
    gateway = Gateway(_settings(args.env_file), CostLedger(args.ledger))
    try:
        result = Helper(gateway, _index(args.passages)).ask(args.question)
    finally:
        gateway.close()
    print(f"[{result.status}] {result.answer}")
    for citation in result.citations:
        print(f"- {citation.passage.id}: „{citation.quote}“")
    for step in result.steps:
        print(f"{step.model}: {step.status} {'; '.join(step.problems)}".rstrip())
    print(f"cost: ${result.cost_usd:.6f}")


def cmd_benchmark(args: argparse.Namespace) -> None:
    items = load_testset(args.testset)[: args.limit or None]
    index = _index(args.passages)
    raw = args.results / "raw"
    gateway = Gateway(_settings(args.env_file), CostLedger(raw / "kosten"))
    anthropic_left = anthropic_money_left(raw, Decimal(args.anthropic_budget))
    reserve = Decimal(args.openrouter_reserve)
    try:
        queries = prepare_queries(items, Helper(gateway, index), raw, anthropic_left)
        for spec in _select(args.systems):
            money_left = (
                anthropic_left
                if spec.provider == ANTHROPIC
                else lambda: gateway.openrouter_remaining_usd() - reserve
            )
            answered = run_model(
                spec,
                items,
                queries,
                gateway=gateway,
                index=index,
                raw=raw,
                money_left=money_left,
                concurrency=args.concurrency,
            )
            print(f"{spec.key}: {answered} of {len(items)} questions answered")
        judged = judge_answers(
            items,
            index.passages,
            raw=raw,
            gateway=gateway,
            money_left=anthropic_left,
            concurrency=args.concurrency,
        )
        print(f"{judged} answers judged")
    finally:
        gateway.close()


def cmd_report(args: argparse.Namespace) -> None:
    items = load_testset(args.testset)
    raw = args.results / "raw"
    openrouter = sum(
        (spent_usd(read_records(raw / f"{spec.key}.jsonl").values()) for spec in COMPARED_MODELS),
        Decimal(0),
    )
    spending = {ANTHROPIC: f"{anthropic_spent(raw):.2f}", OPENROUTER: f"{openrouter:.2f}"}
    sources = summarize(read_passages(args.passages))
    write_report(evaluate(raw, items), items, sources, spending, args.results)
    print((args.results / "benchmark.md").read_text(encoding="utf-8"))


def _memory_helper(gateway: Gateway, index: SearchIndex, work: Path) -> tuple[Helper, AnswerStore]:
    store = AnswerStore(work / MEMORY_FILE)
    memory = Kostenwaechter(store, memory_ask(gateway), memory_ask(gateway, SONNET))
    return Helper(gateway, index, memory=memory), store


def _phases(args: argparse.Namespace) -> tuple[list[Question], list[Question]]:
    return load_testset(args.testset), load_testset(args.memory_set)


def _summary(name: str, result: Measurement) -> str:
    m = result.metrics
    return (
        f"{name}: {m.hit_rate} % correct, {m.source_rate} % right source, {m.invented} invented, "
        f"{m.abstained_correctly} % not-covered recognised, "
        f"{m.individual_cases_recognised} % individual cases recognised, "
        f"{result.memory.from_memory} of {result.memory.answers} from memory, "
        f"${m.cost_per_1000_usd} per 1000 questions"
    )


def cmd_quality(args: argparse.Namespace) -> None:
    phases = _phases(args)
    near = load_near_misses(args.near)
    baseline = load_baseline(args.baseline)
    gateway = Gateway(_settings(args.env_file), CostLedger(args.work / "kosten"))
    problems: list[str] = []
    try:
        index = _index(args.passages)
        for attempt in range(1, args.attempts + 1):
            work = args.work / f"lauf{attempt}"
            helper, store = _memory_helper(gateway, index, work)
            try:
                result = measure(
                    phases,
                    helper,
                    passages=index.passages,
                    gateway=gateway,
                    work=work,
                    budget_usd=Decimal(args.budget),
                    concurrency=args.concurrency,
                )
                recalled = false_recalls(helper, near)
            finally:
                store.close()
            print(_summary(f"attempt {attempt}", result))
            problems = failures(result.metrics, baseline, recalled)
            if not problems:
                return
            logger.warning("attempt %s failed: %s", attempt, "; ".join(problems))
    finally:
        gateway.close()
    raise HelperError("quality check failed: " + "; ".join(problems))


def cmd_cost_comparison(args: argparse.Namespace) -> None:
    phases = _phases(args)
    near = load_near_misses(args.near)
    gateway = Gateway(_settings(args.env_file), CostLedger(args.work / "kosten"))
    try:
        index = _index(args.passages)
        options = {
            "passages": index.passages,
            "gateway": gateway,
            "budget_usd": Decimal(args.budget),
            "concurrency": args.concurrency,
        }
        old = measure(phases, Helper(gateway, index), work=args.work / "alt", **options)
        print(_summary("without memory", old))
        helper, store = _memory_helper(gateway, index, args.work / "neu")
        try:
            new = measure(phases, helper, work=args.work / "neu", **options)
            recalled = false_recalls(helper, near)
        finally:
            store.close()
        print(_summary("with memory", new))
    finally:
        gateway.close()
    write_comparison(old, new, near, recalled, args.results / COMPARISON_FILE)
    save_baseline(baseline_from(old.metrics), args.baseline)
    problems = failures(new.metrics, baseline_from(old.metrics), recalled)
    if problems:
        raise HelperError("memory is worse than answering anew: " + "; ".join(problems))


def cmd_serve(args: argparse.Namespace) -> None:
    app = create_app(Settings(), args.passages, args.ledger)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def cmd_clear_memory(args: argparse.Namespace) -> None:
    store = AnswerStore(args.ledger / MEMORY_FILE)
    try:
        print(f"{store.clear()} remembered answers removed")
    finally:
        store.close()


def cmd_deploy(args: argparse.Namespace) -> None:
    deploy(args.code, _settings(args.env_file))
    print("deployed")


def cmd_status(args: argparse.Namespace) -> None:
    write_status(args.result == "passed", args.commit)


def _add_measurement_commands(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    bench = commands.add_parser("benchmark", help="answer the test set with each model")
    bench.add_argument("--systems", default="all", help="'all' or keys separated by commas")
    bench.add_argument("--testset", type=Path, default=TESTSET)
    bench.add_argument("--passages", type=Path, default=PASSAGES)
    bench.add_argument("--results", type=Path, default=RESULTS)
    bench.add_argument("--env-file", type=Path, default=ENV_FILE)
    bench.add_argument("--limit", type=int, default=0)
    bench.add_argument("--concurrency", type=int, default=4)
    bench.add_argument("--anthropic-budget", default="8.00", help="US dollars for Claude calls")
    bench.add_argument(
        "--openrouter-reserve",
        default="4.40",
        help="US dollars that must stay on the OpenRouter key",
    )
    bench.set_defaults(handler=cmd_benchmark)

    report = commands.add_parser("report", help="write results/summary.json and the tables")
    report.add_argument("--testset", type=Path, default=TESTSET)
    report.add_argument("--passages", type=Path, default=PASSAGES)
    report.add_argument("--results", type=Path, default=RESULTS)
    report.set_defaults(handler=cmd_report)

    quality = commands.add_parser(
        "quality", help="measure the production setup against the baseline"
    )
    _add_memory_measurement_options(quality)
    quality.add_argument("--work", type=Path, default=QUALITY_WORK)
    quality.add_argument("--budget", default="2.00", help="US dollars for judging per attempt")
    quality.add_argument("--attempts", type=int, default=2)
    quality.set_defaults(handler=cmd_quality)

    comparison = commands.add_parser(
        "kostenmessung", help="answer the test sets with and without memory and compare"
    )
    _add_memory_measurement_options(comparison)
    comparison.add_argument("--work", type=Path, default=COMPARISON_WORK)
    comparison.add_argument("--results", type=Path, default=RESULTS)
    comparison.add_argument("--budget", default="5.00", help="US dollars for judging per run")
    comparison.set_defaults(handler=cmd_cost_comparison)


def _add_memory_measurement_options(command: argparse.ArgumentParser) -> None:
    command.add_argument("--testset", type=Path, default=TESTSET)
    command.add_argument("--memory-set", type=Path, default=MEMORY_SET)
    command.add_argument("--near", type=Path, default=NEAR_MISSES)
    command.add_argument("--passages", type=Path, default=PASSAGES)
    command.add_argument("--baseline", type=Path, default=BASELINE)
    command.add_argument("--env-file", type=Path, default=ENV_FILE)
    command.add_argument("--concurrency", type=int, default=4)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="antragshelfer",
        description="Answers questions about Grundsicherungsgeld from official sources only.",
    )
    commands = root.add_subparsers(dest="command", required=True)

    sources = commands.add_parser("sources", help="download laws, pages and leaflets")
    sources.add_argument("--passages", type=Path, default=PASSAGES)
    sources.add_argument("--faq", type=Path, default=FAQ)
    sources.set_defaults(handler=cmd_sources)

    ask = commands.add_parser("ask", help="answer one question")
    ask.add_argument("question")
    ask.add_argument("--passages", type=Path, default=PASSAGES)
    ask.add_argument("--env-file", type=Path, default=ENV_FILE)
    ask.add_argument("--ledger", type=Path, default=RESULTS / "raw" / "kosten")
    ask.set_defaults(handler=cmd_ask)

    forms = commands.add_parser(
        "formulare", help="download the official forms and read their questions"
    )
    forms.add_argument("--pdfs", type=Path, default=FORM_PDFS)
    forms.add_argument("--out", type=Path, default=FORM_DATA)
    forms.set_defaults(handler=cmd_forms)

    tips = commands.add_parser(
        "tipps", help="write backed tips and translations for every form question"
    )
    tips.add_argument("--pdfs", type=Path, default=FORM_PDFS)
    tips.add_argument("--forms", type=Path, default=FORM_DATA)
    tips.add_argument("--passages", type=Path, default=PASSAGES)
    tips.add_argument("--raw", type=Path, default=TIP_RECORDS)
    tips.add_argument("--budget", default="3")
    tips.add_argument("--concurrency", type=int, default=4)
    tips.add_argument("--env-file", type=Path, default=ENV_FILE)
    tips.set_defaults(handler=cmd_tips)

    _add_measurement_commands(commands)

    serve = commands.add_parser("serve", help="run the web API")
    serve.add_argument("--passages", type=Path, default=PASSAGES)
    serve.add_argument("--ledger", type=Path, default=LEDGER)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(handler=cmd_serve)

    clear = commands.add_parser(
        "speicher-leeren", help="forget all remembered answers, keep the cost log"
    )
    clear.add_argument("--ledger", type=Path, default=LEDGER)
    clear.set_defaults(handler=cmd_clear_memory)

    deploy_command = commands.add_parser("deploy", help="start the demo on the server")
    deploy_command.add_argument("--code", type=Path, required=True)
    deploy_command.add_argument("--env-file", type=Path, default=ENV_FILE)
    deploy_command.set_defaults(handler=cmd_deploy)

    status = commands.add_parser("status", help="write the test badge")
    status.add_argument("result", choices=["passed", "failed"])
    status.add_argument("commit")
    status.set_defaults(handler=cmd_status)
    return root


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "dotenv.main"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    args = parser().parse_args(argv)
    try:
        args.handler(args)
    except HelperError as error:
        logger.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
