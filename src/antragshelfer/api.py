import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from kostenwaechter import AnswerStore, Kostenwaechter
from pydantic import BaseModel, Field

from antragshelfer.answering import UNDERSTOOD, Helper, Result, memory_ask
from antragshelfer.config import Settings
from antragshelfer.errors import ProviderError
from antragshelfer.models import SONNET, CostLedger, Gateway
from antragshelfer.prompts import Turn
from antragshelfer.search import SearchIndex
from antragshelfer.sources import legal_reference, read_passages

logger = logging.getLogger(__name__)

API_PREFIX = "/antragshelfer/api"
MEMORY_FILE = "antwortspeicher.sqlite3"
MIN_QUESTION_CHARS = 5
MAX_QUESTION_CHARS = 500
MAX_ANSWER_CHARS = 2000
MAX_HISTORY_TURNS = 4
LEGAL_BASIS_LABELS = {
    "de": "Rechtsgrundlage",
    "en": "Legal basis",
    "uk": "Правова основа",
    "ru": "Правовая основа",
    "ar": "الأساس القانوني",
    "tr": "Yasal dayanak",
}
PERSONAL_DATA = (
    re.compile(r"\b[A-Z]{2}[0-9]{2}(?: ?[0-9A-Z]{4}){3,7}\b"),
    re.compile(r"[^\s@]+@[^\s@]+\.[a-z]{2,}", re.IGNORECASE),
    re.compile(r"(?:\+|\b0)[0-9][0-9 /-]{7,}[0-9]\b"),
    re.compile(r"\b[0-9]{3}[A-Z][0-9]{7}\b"),
)
PERSONAL_DATA_MESSAGE = (
    "Bitte geben Sie keine persönlichen Daten ein (Kontonummer, E-Mail, Telefonnummer, "
    "Nummer der Bedarfsgemeinschaft)."
)
BUDGET_MESSAGE = "Das Tagesbudget der Vorführung ist aufgebraucht. Bitte versuchen Sie es morgen."
LENGTH_MESSAGE = (
    f"Die Frage muss {MIN_QUESTION_CHARS} bis {MAX_QUESTION_CHARS} Zeichen lang sein, "
    f"das Gespräch darf höchstens {MAX_HISTORY_TURNS} frühere Fragen enthalten."
)
PROVIDER_MESSAGE = "Das Sprachmodell ist gerade nicht erreichbar. Bitte versuchen Sie es gleich."


class TurnIn(BaseModel):
    question: str = Field(max_length=MAX_QUESTION_CHARS)
    answer: str = Field(max_length=MAX_ANSWER_CHARS)


class QuestionIn(BaseModel):
    question: str = Field(min_length=MIN_QUESTION_CHARS, max_length=MAX_QUESTION_CHARS)
    history: list[TurnIn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)


class CitationOut(BaseModel):
    source: str
    title: str
    quote: str
    url: str
    stand: str


class AnswerOut(BaseModel):
    status: str
    answer: str
    language: str
    citations: list[CitationOut]
    models: list[str]
    cost_usd: str
    seconds: float


class SavingsOut(BaseModel):
    requests: int
    from_memory: int
    spent_usd: str
    saved_usd: str
    saved_share: float


def contains_personal_data(text: str) -> bool:
    return any(pattern.search(text) for pattern in PERSONAL_DATA)


def texts_of(body: QuestionIn) -> list[str]:
    return [body.question, *(turn.question for turn in body.history)]


def legal_basis(result: Result) -> str:
    references = dict.fromkeys(
        reference
        for citation in result.citations
        if (reference := legal_reference(citation.passage.id)) is not None
    )
    if not references:
        return ""
    label = LEGAL_BASIS_LABELS.get(result.language, LEGAL_BASIS_LABELS["de"])
    return f"{label}: {', '.join(references)}"


def answer_out(result: Result) -> AnswerOut:
    basis = legal_basis(result)
    return AnswerOut(
        status=result.status,
        answer=f"{result.answer}\n\n{basis}" if basis else result.answer,
        language=result.language,
        citations=[
            CitationOut(
                source=citation.passage.id,
                title=citation.passage.title,
                quote=citation.quote,
                url=citation.passage.url,
                stand=citation.passage.stand,
            )
            for citation in result.citations
        ],
        models=[step.model for step in result.steps if step.status != UNDERSTOOD],
        cost_usd=f"{result.cost_usd:.6f}",
        seconds=round(result.latency_ms / 1000, 1),
    )


def create_app(settings: Settings, passages_path: Path, ledger_dir: Path) -> FastAPI:
    index = SearchIndex(list(read_passages(passages_path)))
    ledger = CostLedger(ledger_dir)
    gateway = Gateway(settings, ledger)
    store = AnswerStore(ledger_dir / MEMORY_FILE)
    memory = Kostenwaechter(store, memory_ask(gateway), memory_ask(gateway, SONNET))
    helper = Helper(gateway, index, memory=memory)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        gateway.close()
        store.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get(f"{API_PREFIX}/gesund")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(f"{API_PREFIX}/ersparnis")
    def savings() -> SavingsOut:
        total = store.savings()
        return SavingsOut(
            requests=total.requests,
            from_memory=total.from_memory,
            spent_usd=f"{total.spent_usd:.6f}",
            saved_usd=f"{total.saved_usd:.6f}",
            saved_share=round(total.saved_share, 4),
        )

    @app.post(f"{API_PREFIX}/frage")
    def ask(body: QuestionIn) -> AnswerOut:
        if any(contains_personal_data(text) for text in texts_of(body)):
            raise HTTPException(status_code=422, detail=PERSONAL_DATA_MESSAGE)
        if ledger.spent_today() >= settings.antragshelfer_daily_budget_usd:
            raise HTTPException(status_code=503, detail=BUDGET_MESSAGE)
        try:
            history = [Turn(turn.question, turn.answer) for turn in body.history]
            return answer_out(helper.ask(body.question.strip(), history))
        except ProviderError as error:
            logger.warning("model call failed: %s", error)
            raise HTTPException(status_code=502, detail=PROVIDER_MESSAGE) from error

    @app.exception_handler(HTTPException)
    async def error_body(_: object, error: HTTPException) -> JSONResponse:
        return JSONResponse({"error": error.detail}, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(_: object, __: RequestValidationError) -> JSONResponse:
        return JSONResponse({"error": LENGTH_MESSAGE}, status_code=422)

    return app
