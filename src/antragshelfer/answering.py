import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from kostenwaechter import MEMORY, Ask, Kostenwaechter
from kostenwaechter import Reply as MemoryReply

from antragshelfer.errors import ProviderError, ResponseFormatError
from antragshelfer.models import FIRST_ANSWER, HAIKU, SONNET, Gateway, ModelSpec
from antragshelfer.prompts import (
    ANSWER_SYSTEM,
    QUERY_SYSTEM,
    VERIFY_SYSTEM,
    Turn,
    answer_prompt,
    query_prompt,
    verify_prompt,
)
from antragshelfer.search import SearchIndex
from antragshelfer.sources import Passage, law_of, normalize

ANSWERED = "answered"
NOT_COVERED = "not_covered"
INDIVIDUAL_CASE = "individual_case"
UNDERSTOOD = "understood"
UNREADABLE = "unreadable"
UNAVAILABLE = "unavailable"
RECALLED = "recalled"
NOT_RECALLED = "not_recalled"
ANSWERED_ANEW = "model"
STATUSES = frozenset({ANSWERED, NOT_COVERED, INDIVIDUAL_CASE})
SEARCH_LIMIT = 14
MIN_LAW_PASSAGES = 3
MAX_SEARCHES = 4
GENERAL = "general"
INDIVIDUAL = "individual"
CASES = frozenset({GENERAL, INDIVIDUAL})
GERMAN_WORDS = frozenset(
    {"und", "oder", "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "nicht"}
    | {"sie", "ihr", "ihre", "ist", "sind", "wird", "werden", "wenn", "mit", "für", "auf"}
    | {"bei", "zu", "von", "im", "dann", "auch"}
)
PARENTHESES = re.compile(r"\([^)]*\)")
GERMAN_SHARE_LIMIT = 0.15
QUERY_MAX_TOKENS = 400
ANSWER_MAX_TOKENS = 2500
VERIFY_MAX_TOKENS = 3000
VERIFY_TASK = "verify"
MEMORY_MAX_TOKENS = 2500
MIN_QUOTE_CHARS = 20
LANGUAGE_CODE = re.compile(r"[a-z]{2}")
DEFAULT_LANGUAGE = "de"
QUOTE_MARKS = str.maketrans({"„": '"', "“": '"', "”": '"', "‚": "'", "‘": "'", "’": "'", "–": "-"})
ABSTAIN_MESSAGES = {
    "de": "Dazu finde ich in den Quellen keine sichere Antwort. Bitte fragen Sie Ihr Jobcenter.",
    "en": "I cannot find a reliable answer to this in the sources. Please ask your Jobcenter.",
    "uk": "У джерелах я не знаходжу надійної відповіді на це питання. Будь ласка, зверніться до "
    "свого Jobcenter.",
    "ar": "لا أجد في المصادر إجابة موثوقة على هذا السؤال. يرجى السؤال في الـ Jobcenter الخاص بك.",
    "tr": "Kaynaklarda bu soruya güvenilir bir yanıt bulamıyorum. Lütfen Jobcenter'ınıza sorun.",
    "ru": "В источниках я не нахожу надёжного ответа на этот вопрос. Пожалуйста, обратитесь в "
    "свой Jobcenter.",
}


@dataclass(frozen=True, slots=True)
class Query:
    language: str
    searches: tuple[str, ...]
    individual: bool = False
    core: str = ""


@dataclass(frozen=True, slots=True)
class Evidence:
    source: str
    quote: str


@dataclass(frozen=True, slots=True)
class Sentence:
    text: str
    german: str
    evidence: Evidence | None


@dataclass(frozen=True, slots=True)
class Verification:
    unbacked: tuple[str, ...]
    cost_usd: Decimal
    latency_ms: float


@dataclass(frozen=True, slots=True)
class Draft:
    status: str
    sentences: tuple[Sentence, ...]
    confident: bool

    @property
    def answer(self) -> str:
        return " ".join(sentence.text for sentence in self.sentences)

    @property
    def evidence(self) -> tuple[Evidence, ...]:
        return tuple(dict.fromkeys(s.evidence for s in self.sentences if s.evidence is not None))

    def without(self, texts: Sequence[str]) -> str:
        return " ".join(s.text for s in self.sentences if s.text not in texts)


@dataclass(frozen=True, slots=True)
class Step:
    model: str
    status: str
    problems: tuple[str, ...]
    cost_usd: Decimal
    latency_ms: float
    escalate: bool = False
    backed: bool = True


@dataclass(frozen=True, slots=True)
class Citation:
    passage: Passage
    quote: str


@dataclass(frozen=True, slots=True)
class Result:
    status: str
    answer: str
    language: str
    citations: tuple[Citation, ...]
    steps: tuple[Step, ...]
    cost_usd: Decimal
    latency_ms: float


def _text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise ResponseFormatError(f"field {key!r} must be text, got {value!r}")
    return value.strip()


def query_from_payload(payload: dict[str, Any]) -> Query:
    language = _text(payload, "language").lower()
    if not LANGUAGE_CODE.fullmatch(language):
        raise ResponseFormatError(f"language must be a two-letter code, got {language!r}")
    searches = payload.get("searches")
    if not isinstance(searches, list) or not searches:
        raise ResponseFormatError(f"searches must list at least one text, got {searches!r}")
    searches = searches[:MAX_SEARCHES]
    if not all(isinstance(search, str) and search.strip() for search in searches):
        raise ResponseFormatError(f"every search must be non-empty text, got {searches!r}")
    case = payload.get("case")
    if case not in CASES:
        raise ResponseFormatError(f"case must be one of {sorted(CASES)}, got {case!r}")
    core = _text(payload, "core")
    if not core:
        raise ResponseFormatError("core must not be empty")
    searches_text = tuple(search.strip() for search in searches)
    return Query(language, searches_text, case == INDIVIDUAL, core)


def _sentence(item: object) -> Sentence:
    if not isinstance(item, dict):
        raise ResponseFormatError("every sentence entry must be an object")
    text, german = _text(item, "text"), _text(item, "de")
    if not text or not german:
        raise ResponseFormatError("every sentence needs its text and its German version")
    source, quote = item.get("source"), item.get("quote")
    if isinstance(source, str) and isinstance(quote, str) and source.strip() and quote.strip():
        source = source.strip().removeprefix("[").removesuffix("]").strip()
        return Sentence(text, german, Evidence(source, quote.strip()))
    return Sentence(text, german, None)


def draft_from_payload(payload: dict[str, Any]) -> Draft:
    status = _text(payload, "status")
    if status not in STATUSES:
        raise ResponseFormatError(f"status must be one of {sorted(STATUSES)}, got {status!r}")
    confident = payload.get("confident")
    if not isinstance(confident, bool):
        raise ResponseFormatError(f"confident must be true or false, got {confident!r}")
    raw = payload.get("sentences")
    if not isinstance(raw, list) or not raw:
        raise ResponseFormatError("sentences must be a non-empty list")
    return Draft(status, tuple(_sentence(item) for item in raw), confident)


def coverage_from_payload(payload: dict[str, Any], expected: int) -> list[bool]:
    covered = payload.get("covered")
    if not isinstance(covered, list) or not all(isinstance(item, bool) for item in covered):
        raise ResponseFormatError(f"covered must be a list of true or false, got {covered!r}")
    if len(covered) != expected:
        raise ResponseFormatError(f"covered has {len(covered)} entries for {expected} sentences")
    return covered


def quote_key(text: str) -> str:
    return normalize(text.translate(QUOTE_MARKS)).casefold()


def quote_problem(item: Evidence, passages_by_id: dict[str, Passage]) -> str | None:
    passage = passages_by_id.get(item.source)
    if passage is None:
        return f"unknown source {item.source!r}"
    if len(item.quote) < MIN_QUOTE_CHARS:
        return f"quote from {item.source!r} is too short"
    if quote_key(item.quote) not in quote_key(passage.text):
        return f"quote not found in {item.source!r}"
    return None


def german_share(text: str) -> float:
    words = re.findall(r"\w+", PARENTHESES.sub(" ", text).casefold())
    return sum(word in GERMAN_WORDS for word in words) / len(words) if words else 0.0


def language_problems(draft: Draft, language: str) -> list[str]:
    if language == DEFAULT_LANGUAGE or german_share(draft.answer) <= GERMAN_SHARE_LIMIT:
        return []
    return [f"answer is in German, the question in {language!r}"]


def evidence_problems(draft: Draft, passages: Sequence[Passage]) -> list[str]:
    if draft.status != ANSWERED:
        return []
    if not draft.evidence:
        return ["answer without evidence"]
    by_id = {passage.id: passage for passage in passages}
    return [
        problem for item in draft.evidence if (problem := quote_problem(item, by_id)) is not None
    ]


def needs_second_model(
    draft: Draft | None, problems: Sequence[str], *, on_doubt: bool = True
) -> bool:
    if draft is None:
        return True
    if problems:
        return True
    if draft.status == INDIVIDUAL_CASE:
        return False
    return on_doubt and (draft.status == NOT_COVERED or not draft.confident)


def is_law(passage: Passage) -> bool:
    return law_of(passage.id) is not None


def abstain_message(language: str) -> str:
    return ABSTAIN_MESSAGES.get(language, ABSTAIN_MESSAGES[DEFAULT_LANGUAGE])


def memory_ask(gateway: Gateway, spec: ModelSpec = HAIKU) -> Ask:
    def ask(task: str, system: str, user: str) -> MemoryReply:
        reply = gateway.ask(task, spec, system, user, MEMORY_MAX_TOKENS)
        return MemoryReply(reply.text, reply.cost_usd)

    return ask


class Helper:
    def __init__(
        self,
        gateway: Gateway,
        index: SearchIndex,
        first: ModelSpec = FIRST_ANSWER,
        second: ModelSpec | None = SONNET,
        *,
        escalate_on_doubt: bool = True,
        memory: Kostenwaechter | None = None,
    ) -> None:
        self._gateway = gateway
        self._index = index
        self._memory = memory
        self._passages_by_id = {passage.id: passage for passage in index.passages}
        self._chain = (first,) if second is None else (first, second)
        self._escalate_on_doubt = escalate_on_doubt

    def understand(
        self, question: str, history: Sequence[Turn] = ()
    ) -> tuple[Query, Decimal, float]:
        prompt = query_prompt(question, history)
        reply = self._gateway.ask("understand", HAIKU, QUERY_SYSTEM, prompt, QUERY_MAX_TOKENS)
        return query_from_payload(reply.payload), reply.cost_usd, reply.latency_ms

    def search(self, query: Query) -> list[Passage]:
        found = self._index.search_many(query.searches, SEARCH_LIMIT)
        missing = MIN_LAW_PASSAGES - sum(1 for passage in found if is_law(passage))
        if missing <= 0:
            return found
        known = {passage.id for passage in found}
        laws = self._index.search_many(query.searches, MIN_LAW_PASSAGES, is_law)
        return found + [passage for passage in laws if passage.id not in known][:missing]

    def ask(self, question: str, history: Sequence[Turn] = ()) -> Result:
        query, cost, latency = self.understand(question, history)
        recalled, memory_step = self.recall(query)
        result = recalled or self.answer(question, query, self.search(query), history)
        steps = [Step(HAIKU.key, UNDERSTOOD, (), cost, latency)]
        if memory_step is not None:
            steps.append(memory_step)
        if recalled is None:
            steps += result.steps
            self._remember(query, result)
        total = Result(
            result.status,
            result.answer,
            result.language,
            result.citations,
            tuple(steps),
            sum((step.cost_usd for step in steps), Decimal(0)),
            sum(step.latency_ms for step in steps),
        )
        if self._memory is not None:
            self._memory.record(MEMORY if recalled else ANSWERED_ANEW, total.cost_usd)
        return total

    def recall(self, query: Query) -> tuple[Result | None, Step | None]:
        if self._memory is None or query.individual:
            return None, None
        started = time.perf_counter()
        found = self._memory.lookup(query.core, query.language)
        latency = (time.perf_counter() - started) * 1000
        citations = None if found.entry is None else self._stored_citations(found.entry.data)
        if found.entry is None or citations is None:
            return None, Step(MEMORY, NOT_RECALLED, (), found.cost_usd, latency)
        step = Step(MEMORY, RECALLED, (), found.cost_usd, latency)
        result = Result(
            ANSWERED, found.answer, query.language, citations, (step,), found.cost_usd, latency
        )
        return result, step

    def _stored_citations(self, data: dict[str, Any]) -> tuple[Citation, ...] | None:
        citations = []
        for item in data.get("citations", []):
            passage = self._passages_by_id.get(item["source"])
            evidence = Evidence(item["source"], item["quote"])
            if passage is None or quote_problem(evidence, self._passages_by_id) is not None:
                return None
            citations.append(Citation(passage, item["quote"]))
        return tuple(citations) or None

    def _remember(self, query: Query, result: Result) -> None:
        if self._memory is None or query.individual or result.status != ANSWERED:
            return
        last = result.steps[-1]
        if not result.citations or not last.backed or last.escalate:
            return
        data = {
            "citations": [
                {"source": citation.passage.id, "quote": citation.quote}
                for citation in result.citations
            ]
        }
        self._memory.remember(query.core, result.language, result.answer, data)

    def answer(
        self,
        question: str,
        query: Query,
        passages: Sequence[Passage],
        history: Sequence[Turn] = (),
    ) -> Result:
        steps: list[Step] = []
        draft: Draft | None = None
        problems: list[str] = []
        unbacked: tuple[str, ...] = ()
        known = {passage.id: passage for passage in passages}
        for index, spec in enumerate(self._chain):
            try:
                draft, problems, verification, step = self._draft(
                    spec, question, query, passages, history
                )
            except ProviderError as error:
                if index == len(self._chain) - 1:
                    raise
                draft, problems, verification = None, [str(error)], None
                step = Step(spec.key, UNAVAILABLE, (str(error),), Decimal(0), 0.0, True, False)
            steps.append(step)
            unbacked = () if verification is None else verification.unbacked
            if not needs_second_model(
                draft, [*problems, *unbacked], on_doubt=self._escalate_on_doubt
            ):
                break
        cost = sum((step.cost_usd for step in steps), Decimal(0))
        latency = sum(step.latency_ms for step in steps)
        lead_dropped = draft is not None and draft.sentences[0].text in unbacked
        answer = "" if draft is None or lead_dropped else draft.without(unbacked)
        if draft is None or problems or not answer:
            return Result(
                NOT_COVERED,
                abstain_message(query.language),
                query.language,
                (),
                tuple(steps),
                cost,
                latency,
            )
        citations = tuple(
            Citation(known[s.evidence.source], s.evidence.quote)
            for s in draft.sentences
            if s.evidence is not None
            and s.text not in unbacked
            and quote_problem(s.evidence, known) is None
        )
        return Result(draft.status, answer, query.language, citations, tuple(steps), cost, latency)

    def verify(self, draft: Draft, passages: Sequence[Passage]) -> Verification:
        known = {passage.id: passage for passage in passages}
        pairs = [
            (s.german, None if s.evidence is None else s.evidence.quote) for s in draft.sentences
        ]
        reply = self._gateway.ask(
            VERIFY_TASK, HAIKU, VERIFY_SYSTEM, verify_prompt(pairs), VERIFY_MAX_TOKENS
        )
        covered = coverage_from_payload(reply.payload, len(draft.sentences))
        unbacked = tuple(
            sentence.text
            for sentence, backed in zip(draft.sentences, covered, strict=True)
            if not backed
            or (sentence.evidence is not None and quote_problem(sentence.evidence, known))
        )
        return Verification(unbacked, reply.cost_usd, reply.latency_ms)

    def _draft(
        self,
        spec: ModelSpec,
        question: str,
        query: Query,
        passages: Sequence[Passage],
        history: Sequence[Turn],
    ) -> tuple[Draft | None, list[str], Verification | None, Step]:
        prompt = answer_prompt(question, query.language, query.individual, passages, history)
        reply = self._gateway.ask("answer", spec, ANSWER_SYSTEM, prompt, ANSWER_MAX_TOKENS)
        try:
            draft = draft_from_payload(reply.payload)
        except ResponseFormatError as error:
            step = Step(
                spec.key, UNREADABLE, (str(error),), reply.cost_usd, reply.latency_ms, True, False
            )
            return None, [str(error)], None, step
        problems = evidence_problems(draft, passages) + language_problems(draft, query.language)
        verification = None
        cost, latency = reply.cost_usd, reply.latency_ms
        if draft.status == ANSWERED and not problems:
            try:
                verification = self.verify(draft, passages)
            except ResponseFormatError as error:
                problems.append(f"verification unreadable: {error}")
            else:
                cost += verification.cost_usd
                latency += verification.latency_ms
        unbacked = () if verification is None else verification.unbacked
        notes = [*problems, *(f"unbacked: {sentence}" for sentence in unbacked)]
        step = Step(
            spec.key,
            draft.status,
            tuple(notes),
            cost,
            latency,
            needs_second_model(draft, [*problems, *unbacked]),
            not notes,
        )
        return draft, problems, verification, step
