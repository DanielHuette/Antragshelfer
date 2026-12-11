import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from antragshelfer.errors import ProviderError, ResponseFormatError
from antragshelfer.models import FIRST_ANSWER, HAIKU, SONNET, Gateway, ModelSpec
from antragshelfer.prompts import ANSWER_SYSTEM, QUERY_SYSTEM, Turn, answer_prompt, query_prompt
from antragshelfer.search import SearchIndex
from antragshelfer.sources import Passage, normalize

ANSWERED = "answered"
NOT_COVERED = "not_covered"
INDIVIDUAL_CASE = "individual_case"
UNDERSTOOD = "understood"
UNREADABLE = "unreadable"
UNAVAILABLE = "unavailable"
STATUSES = frozenset({ANSWERED, NOT_COVERED, INDIVIDUAL_CASE})
SEARCH_LIMIT = 14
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


@dataclass(frozen=True, slots=True)
class Evidence:
    source: str
    quote: str


@dataclass(frozen=True, slots=True)
class Draft:
    status: str
    answer: str
    evidence: tuple[Evidence, ...]
    confident: bool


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
    if not isinstance(searches, list) or not 1 <= len(searches) <= MAX_SEARCHES:
        raise ResponseFormatError(f"searches must list 1 to {MAX_SEARCHES} texts, got {searches!r}")
    if not all(isinstance(search, str) and search.strip() for search in searches):
        raise ResponseFormatError(f"every search must be non-empty text, got {searches!r}")
    case = payload.get("case")
    if case not in CASES:
        raise ResponseFormatError(f"case must be one of {sorted(CASES)}, got {case!r}")
    return Query(language, tuple(search.strip() for search in searches), case == INDIVIDUAL)


def draft_from_payload(payload: dict[str, Any]) -> Draft:
    status = _text(payload, "status")
    if status not in STATUSES:
        raise ResponseFormatError(f"status must be one of {sorted(STATUSES)}, got {status!r}")
    answer = _text(payload, "answer")
    if not answer:
        raise ResponseFormatError("answer must not be empty")
    confident = payload.get("confident")
    if not isinstance(confident, bool):
        raise ResponseFormatError(f"confident must be true or false, got {confident!r}")
    raw_evidence = payload.get("evidence", [])
    if not isinstance(raw_evidence, list):
        raise ResponseFormatError("evidence must be a list")
    evidence = []
    for item in raw_evidence:
        if not isinstance(item, dict):
            raise ResponseFormatError("every evidence entry must be an object")
        source = _text(item, "source").removeprefix("[").removesuffix("]").strip()
        evidence.append(Evidence(source, _text(item, "quote")))
    return Draft(status, answer, tuple(evidence), confident)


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


def abstain_message(language: str) -> str:
    return ABSTAIN_MESSAGES.get(language, ABSTAIN_MESSAGES[DEFAULT_LANGUAGE])


class Helper:
    def __init__(
        self,
        gateway: Gateway,
        index: SearchIndex,
        first: ModelSpec = FIRST_ANSWER,
        second: ModelSpec | None = SONNET,
        *,
        escalate_on_doubt: bool = True,
    ) -> None:
        self._gateway = gateway
        self._index = index
        self._chain = (first,) if second is None else (first, second)
        self._escalate_on_doubt = escalate_on_doubt

    def understand(
        self, question: str, history: Sequence[Turn] = ()
    ) -> tuple[Query, Decimal, float]:
        prompt = query_prompt(question, history)
        reply = self._gateway.ask("understand", HAIKU, QUERY_SYSTEM, prompt, QUERY_MAX_TOKENS)
        return query_from_payload(reply.payload), reply.cost_usd, reply.latency_ms

    def search(self, query: Query) -> list[Passage]:
        return self._index.search_many(query.searches, SEARCH_LIMIT)

    def ask(self, question: str, history: Sequence[Turn] = ()) -> Result:
        query, cost, latency = self.understand(question, history)
        result = self.answer(question, query, self.search(query), history)
        return Result(
            result.status,
            result.answer,
            result.language,
            result.citations,
            (Step(HAIKU.key, UNDERSTOOD, (), cost, latency), *result.steps),
            result.cost_usd + cost,
            result.latency_ms + latency,
        )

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
        for index, spec in enumerate(self._chain):
            try:
                draft, problems, step = self._draft(spec, question, query, passages, history)
            except ProviderError as error:
                if index == len(self._chain) - 1:
                    raise
                draft, problems = None, [str(error)]
                step = Step(spec.key, UNAVAILABLE, (str(error),), Decimal(0), 0.0, True, False)
            steps.append(step)
            if not needs_second_model(draft, problems, on_doubt=self._escalate_on_doubt):
                break
        cost = sum((step.cost_usd for step in steps), Decimal(0))
        latency = sum(step.latency_ms for step in steps)
        if draft is None or problems:
            return Result(
                NOT_COVERED,
                abstain_message(query.language),
                query.language,
                (),
                tuple(steps),
                cost,
                latency,
            )
        by_id = {passage.id: passage for passage in passages}
        citations = tuple(
            Citation(by_id[item.source], item.quote)
            for item in draft.evidence
            if quote_problem(item, by_id) is None
        )
        return Result(
            draft.status, draft.answer, query.language, citations, tuple(steps), cost, latency
        )

    def _draft(
        self,
        spec: ModelSpec,
        question: str,
        query: Query,
        passages: Sequence[Passage],
        history: Sequence[Turn],
    ) -> tuple[Draft | None, list[str], Step]:
        prompt = answer_prompt(question, query.language, query.individual, passages, history)
        reply = self._gateway.ask("answer", spec, ANSWER_SYSTEM, prompt, ANSWER_MAX_TOKENS)
        try:
            draft = draft_from_payload(reply.payload)
        except ResponseFormatError as error:
            step = Step(
                spec.key, UNREADABLE, (str(error),), reply.cost_usd, reply.latency_ms, True, False
            )
            return None, [str(error)], step
        problems = evidence_problems(draft, passages) + language_problems(draft, query.language)
        step = Step(
            spec.key,
            draft.status,
            tuple(problems),
            reply.cost_usd,
            reply.latency_ms,
            needs_second_model(draft, problems),
            not problems,
        )
        return draft, problems, step
