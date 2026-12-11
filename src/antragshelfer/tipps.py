import json
import logging
import re
from collections.abc import Callable, Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from antragshelfer.answering import Evidence, quote_key, quote_problem
from antragshelfer.benchmark import RecordFile
from antragshelfer.errors import ProviderError, ResponseFormatError
from antragshelfer.formulare import Form, Hint, Question, hint_key
from antragshelfer.models import HAIKU, SONNET, Gateway, ModelSpec
from antragshelfer.search import SearchIndex
from antragshelfer.sources import Passage

logger = logging.getLogger(__name__)

TARGET_LANGUAGES = ("en", "uk", "ar", "tr", "ru")
TRANSLATION_MAX_TOKENS = 1500
LANGUAGE_NAMES = {
    "en": "Englische",
    "uk": "Ukrainische",
    "ar": "Arabische",
    "tr": "Türkische",
    "ru": "Russische",
}
MOODS = ("erklaert", "warnt")
BACKGROUND_PASSAGES = 3
TIP_MAX_TOKENS = 3000
TIP_TASK = "tip"
TRANSLATION_TASK = "tip-translation"
TIP_TASKS = (TIP_TASK, TRANSLATION_TASK)
META_TALK = re.compile(r"\bQuelle|\bDatenabgleich", re.IGNORECASE)

TIP_SYSTEM = """Du begleitest Menschen beim Ausfüllen eines amtlichen Formulars zum \
Grundsicherungsgeld. Du bekommst eine Formularfrage und Quellen.

Schreibe einen kurzen, freundlichen Tipp in einfachem Deutsch (höchstens 2 Sätze, Sie-Form): \
was in das Feld gehört, worauf man achten sollte, welche Nachweise beizufügen sind. \
Jede Aussage muss durch ein wörtliches Zitat aus den Quellen gedeckt sein; erfinde nichts. \
Schreibe nur, was beim Ausfüllen hilft, nicht wofür das Jobcenter die Angabe braucht. \
Sprich nie über die Quellen oder darüber, was nicht in ihnen steht. \
Entscheide nicht über den Einzelfall und versprich keine Leistungen. \
Bieten die Quellen nichts Hilfreiches, schreibe genau einen Satz, was in das Feld gehört, \
gestützt auf die Formularquelle, zum Beispiel „Tragen Sie hier Ihren Vornamen ein.“ Schreibe \
nie, was die Quellen enthalten oder nicht enthalten, und nie, wofür Daten abgeglichen werden.

Übersetze außerdem die Frage, deinen Tipp und die Antwortmöglichkeiten (in derselben Reihenfolge) \
ins Englische (en), Ukrainische (uk), Arabische (ar), Türkische (tr) und Russische (ru). Amtliche \
deutsche Begriffe wie Grundsicherungsgeld oder Anlage KDU bleiben in Klammern erhalten.

Antworte nur mit JSON:
{"tip": "<Tipp auf Deutsch>",
 "evidence": [{"source": "<Quellen-ID>", "quote": "<wörtliches Zitat, mindestens 20 Zeichen>"}],
 "mood": "erklaert" | "warnt",
 "translations": {"en": {"question": "...", "tip": "...", "options": ["..."]}, "uk": {...}, \
"ar": {...}, "tr": {...}, "ru": {...}}}
"mood" ist "warnt", wenn der Tipp vor einem häufigen Fehler warnt oder Nachweise verlangt."""


TRANSLATION_SYSTEM = """Du übersetzt eine Frage aus einem amtlichen Formular zum \
Grundsicherungsgeld, einen Tipp dazu und die Antwortmöglichkeiten ins {language} ({code}). \
Übersetze genau, ohne etwas wegzulassen oder hinzuzufügen. Amtliche deutsche Begriffe wie \
Grundsicherungsgeld oder Anlage KDU bleiben in Klammern erhalten. Die Antwortmöglichkeiten \
behalten Anzahl und Reihenfolge.
Antworte nur mit JSON: {{"question": "...", "tip": "...", "options": ["..."]}}"""


@dataclass(frozen=True, slots=True)
class TipRequest:
    key: str
    question: Question
    sources: list[Passage]


def question_key(form: Form, question: Question) -> str:
    return f"{form.key}:{question.number}"


def form_passage(form: Form, question: Question) -> Passage:
    options = [f.label for f in question.fields if f.kind in {"check", "radio"}]
    text = " ".join(part for part in [question.note, question.text, *options] if part)
    return Passage(
        f"Formular {form.key}, Frage {question.number}", form.title, text, form.url, form.stand
    )


def hint_passages(question: Question, hints: dict[str, Hint]) -> list[Passage]:
    found = [hints[key] for key in (hint_key(name) for name in question.hints) if key in hints]
    return [
        Passage(f"Ausfüllhinweis: {hint.title}", hint.title, hint.text, hint.url, hint.stand)
        for hint in found
    ]


def requests(forms: Sequence[Form], hints: dict[str, Hint], index: SearchIndex) -> list[TipRequest]:
    result = []
    for form in forms:
        for section in form.sections:
            for question in section.questions:
                background = index.search(f"{section.title} {question.text}", BACKGROUND_PASSAGES)
                sources = [
                    form_passage(form, question),
                    *hint_passages(question, hints),
                    *background,
                ]
                result.append(TipRequest(question_key(form, question), question, sources))
    return result


def tip_prompt(request: TipRequest) -> str:
    options = json.dumps(
        [f.label for f in request.question.fields if f.kind in {"check", "radio"}],
        ensure_ascii=False,
    )
    sources = "\n\n".join(
        f'<quelle id="{passage.id}">\n{passage.text}\n</quelle>' for passage in request.sources
    )
    return (
        f"<frage>{request.question.text}</frage>\n"
        f"<antwortmoeglichkeiten>{options}</antwortmoeglichkeiten>\n"
        f"<quellen>\n{sources}\n</quellen>"
    )


def quotes_whole_source(quote: Evidence, passages_by_id: dict[str, Passage]) -> bool:
    passage = passages_by_id.get(quote.source)
    return passage is not None and quote_key(quote.quote) == quote_key(passage.text)


def tip_problems(payload: dict[str, Any], request: TipRequest) -> list[str]:
    problems = []
    tip = str(payload.get("tip", ""))
    if not tip.strip():
        problems.append("no tip")
    if META_TALK.search(tip):
        problems.append("tip talks about its sources instead of the form")
    evidence = payload.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        problems.append("tip without evidence")
        evidence = []
    by_id = {passage.id: passage for passage in request.sources}
    for item in evidence:
        quote = Evidence(str(item.get("source", "")).strip("[] "), str(item.get("quote", "")))
        if not quotes_whole_source(quote, by_id) and (problem := quote_problem(quote, by_id)):
            problems.append(problem)
    translations = payload.get("translations")
    for language in TARGET_LANGUAGES:
        text = translations.get(language) if isinstance(translations, dict) else None
        if problem := translation_problem(text, request, language):
            problems.append(problem)
    if payload.get("mood") not in MOODS:
        problems.append("unknown mood")
    return problems


def translation_problem(text: object, request: TipRequest, language: str) -> str | None:
    if not isinstance(text, dict) or not text.get("question") or not text.get("tip"):
        return f"translation {language} missing"
    options = sum(1 for f in request.question.fields if f.kind in {"check", "radio"})
    if options and len(text.get("options") or []) != options:
        return f"translation {language} has the wrong number of options"
    return None


def missing_languages(record: dict[str, Any], request: TipRequest) -> list[str]:
    translations = record.get("translations") or {}
    return [
        language
        for language in TARGET_LANGUAGES
        if translation_problem(translations.get(language), request, language)
    ]


def translation_prompt(request: TipRequest, tip: str) -> str:
    options = json.dumps(
        [f.label for f in request.question.fields if f.kind in {"check", "radio"}],
        ensure_ascii=False,
    )
    return (
        f"<frage>{request.question.text}</frage>\n<tipp>{tip}</tipp>\n"
        f"<antwortmoeglichkeiten>{options}</antwortmoeglichkeiten>"
    )


def add_translations(
    record: dict[str, Any], request: TipRequest, languages: Sequence[str], gateway: Gateway
) -> dict[str, Any]:
    translations = dict(record["translations"])
    cost = Decimal(record["cost_usd"])
    for language in languages:
        system = TRANSLATION_SYSTEM.format(language=LANGUAGE_NAMES[language], code=language)
        for spec in (HAIKU, SONNET):
            try:
                reply = gateway.ask(
                    TRANSLATION_TASK,
                    spec,
                    system,
                    translation_prompt(request, record["tip"]),
                    TRANSLATION_MAX_TOKENS,
                )
            except ProviderError as error:
                logger.warning("%s failed on %s: %s", spec.key, request.key, error)
                continue
            cost += reply.cost_usd
            try:
                text = reply.payload
            except ResponseFormatError:
                continue
            if not translation_problem(text, request, language):
                translations[language] = text
                break
    return {**record, "translations": translations, "cost_usd": str(cost)}


def tip_record(
    request: TipRequest, spec: ModelSpec, payload: dict[str, Any], cost: Decimal
) -> dict[str, Any]:
    return {
        "key": request.key,
        "model": spec.key,
        "tip": payload["tip"],
        "mood": payload["mood"],
        "evidence": [
            {"source": str(item["source"]).strip("[] "), "quote": item["quote"]}
            for item in payload["evidence"]
        ],
        "translations": payload["translations"],
        "cost_usd": str(cost),
    }


def write_tip(request: TipRequest, gateway: Gateway) -> dict[str, Any]:
    cost = Decimal(0)
    for spec in (HAIKU, SONNET):
        try:
            reply = gateway.ask(TIP_TASK, spec, TIP_SYSTEM, tip_prompt(request), TIP_MAX_TOKENS)
        except ProviderError as error:
            logger.warning("%s failed on %s: %s", spec.key, request.key, error)
            continue
        cost += reply.cost_usd
        try:
            payload = reply.payload
        except ResponseFormatError:
            continue
        problems = tip_problems(payload, request)
        if not problems:
            return tip_record(request, spec, payload, cost)
        logger.info("%s on %s: %s", spec.key, request.key, "; ".join(problems))
    return {"key": request.key, "missing": True, "cost_usd": str(cost)}


def needs_tip(record: dict[str, Any] | None, request: TipRequest) -> bool:
    return record is None or bool(record.get("missing")) or bool(tip_problems(record, request))


def only_translations_missing(record: dict[str, Any] | None, request: TipRequest) -> bool:
    if record is None or record.get("missing"):
        return False
    gaps = {f"translation {language} missing" for language in missing_languages(record, request)}
    problems = tip_problems(record, request)
    return bool(gaps) and set(problems) <= gaps


def write_tips(
    items: Sequence[TipRequest],
    gateway: Gateway,
    out: Path,
    *,
    budget_usd: Decimal,
    spent: Callable[[], Decimal],
    concurrency: int,
) -> tuple[int, int]:
    store = RecordFile(out)
    pending = [item for item in items if needs_tip(store.records.get(item.key), item)]

    def run(item: TipRequest) -> None:
        if spent() >= budget_usd:
            return
        previous = store.records.get(item.key)
        if previous is not None and only_translations_missing(previous, item):
            store.add(add_translations(previous, item, missing_languages(previous, item), gateway))
            return
        record = write_tip(item, gateway)
        if previous is not None:
            record["cost_usd"] = str(Decimal(record["cost_usd"]) + Decimal(previous["cost_usd"]))
        store.add(record)

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for future in [pool.submit(run, item) for item in pending]:
            future.result()
    missing = sum(1 for record in store.records.values() if record.get("missing"))
    return len(store.records) - missing, missing


def ledger_cost(directory: Path, tasks: Collection[str]) -> Decimal:
    total = Decimal(0)
    for path in sorted(directory.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry["task"] in tasks:
                total += Decimal(entry["cost_usd"])
    return total


def write_page_files(
    forms: Sequence[Form],
    hints: dict[str, Hint],
    records: dict[str, dict[str, Any]],
    directory: Path,
    cost_usd: Decimal,
) -> None:
    tips = page_tips(records)
    overview = []
    for form in forms:
        questions = [question for section in form.sections for question in section.questions]
        used = {hint_key(name) for question in questions for name in question.hints}
        payload = {
            "form": asdict(form),
            "tips": {key: tip for key, tip in tips.items() if key.split(":")[0] == form.key},
            "hints": {key: asdict(hints[key]) for key in sorted(used) if key in hints},
        }
        (directory / f"{form.key}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )
        overview.append(
            {
                "key": form.key,
                "title": form.title,
                "file": form.file,
                "stand": form.stand,
                "url": form.url,
                "questions": len(questions),
                "tips": len(payload["tips"]),
            }
        )
    (directory / "index.json").write_text(
        json.dumps({"forms": overview, "cost_usd": str(cost_usd)}, ensure_ascii=False),
        encoding="utf-8",
    )


def page_tips(records: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        key: {
            "tip": record["tip"],
            "mood": record["mood"],
            "sources": sorted({item["source"] for item in record["evidence"]}),
            "translations": record["translations"],
        }
        for key, record in records.items()
        if not record.get("missing")
    }
