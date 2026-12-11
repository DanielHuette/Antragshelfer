import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from antragshelfer.config import Settings
from antragshelfer.errors import ProviderError, ResponseFormatError, TransientProviderError

logger = logging.getLogger(__name__)

ANTHROPIC = "Anthropic"
OPENROUTER = "OpenRouter"
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_KEY_URL = "https://openrouter.ai/api/v1/key"
TRANSIENT_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504, 529})
MILLION = Decimal(1_000_000)
PRICES_CHECKED = "2026-12-11"
LOW_REASONING: dict[str, Any] = {"effort": "low", "exclude": True}


@dataclass(frozen=True, slots=True)
class ModelSpec:
    key: str
    label: str
    provider: str
    model: str
    input_usd_per_million: Decimal | None = None
    output_usd_per_million: Decimal | None = None
    thinking: str = "disabled"


HAIKU = ModelSpec(
    "haiku", "Claude Haiku 5.5", ANTHROPIC, "claude-haiku-5-5", Decimal("0.10"), Decimal("0.50")
)
SONNET = ModelSpec(
    "sonnet",
    "Claude Sonnet 5.5",
    ANTHROPIC,
    "claude-sonnet-5-5",
    Decimal("2"),
    Decimal("10"),
    "between_tools",
)
GEMINI_FLASH = ModelSpec("gemini_flash", "Gemini 3.8 Flash", OPENROUTER, "google/gemini-3.8-flash")
FIRST_ANSWER = GEMINI_FLASH
COMPARED_MODELS = (
    ModelSpec("gpt_luna", "GPT-5.6 Luna", OPENROUTER, "openai/gpt-5.6-luna"),
    GEMINI_FLASH,
    ModelSpec("deepseek_flash", "DeepSeek V4.1 Flash", OPENROUTER, "deepseek/deepseek-v4.1-flash"),
    ModelSpec("mistral_small", "Mistral Small 2603", OPENROUTER, "mistralai/mistral-small-2603"),
    ModelSpec("gemma", "Gemma 4 31B", OPENROUTER, "google/gemma-4-31b-it"),
    ModelSpec("llama", "Llama 4 Maverick", OPENROUTER, "meta-llama/llama-4-maverick"),
    ModelSpec("qwen_flash", "Qwen 3.8 Flash", OPENROUTER, "qwen/qwen3.8-flash"),
)
MODELS_BY_KEY = {spec.key: spec for spec in (HAIKU, SONNET, *COMPARED_MODELS)}


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: float

    @property
    def payload(self) -> dict[str, Any]:
        return parse_json_object(self.text)


def parse_json_object(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start >= 0:
        try:
            value, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
            continue
        if isinstance(value, dict):
            return value
        start = text.find("{", start + 1)
    raise ResponseFormatError(f"no JSON object in model output: {text[:120]!r}")


class CostLedger:
    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._lock = threading.Lock()

    def _path(self, day: datetime) -> Path:
        return self._directory / f"{day:%Y-%m-%d}.jsonl"

    def record(self, task: str, spec: ModelSpec, reply: Reply) -> None:
        now = datetime.now(UTC)
        line = json.dumps(
            {
                "time": now.isoformat(timespec="seconds"),
                "task": task,
                "model": spec.key,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "cost_usd": str(reply.cost_usd),
            }
        )
        with self._lock:
            self._directory.mkdir(parents=True, exist_ok=True)
            with self._path(now).open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    def spent_today(self) -> Decimal:
        path = self._path(datetime.now(UTC))
        if not path.exists():
            return Decimal(0)
        with self._lock, path.open(encoding="utf-8") as handle:
            return sum(
                (Decimal(json.loads(line)["cost_usd"]) for line in handle if line.strip()),
                Decimal(0),
            )


class Gateway:
    def __init__(self, settings: Settings, ledger: CostLedger) -> None:
        self._settings = settings
        self._ledger = ledger
        self._client = httpx.Client(timeout=settings.request_timeout_seconds)
        self._post = retry(
            retry=retry_if_exception_type(TransientProviderError),
            stop=stop_after_attempt(settings.max_attempts),
            wait=wait_exponential_jitter(multiplier=2, max=30),
            reraise=True,
        )(self._post_once)

    def close(self) -> None:
        self._client.close()

    def ask(self, task: str, spec: ModelSpec, system: str, user: str, max_tokens: int) -> Reply:
        if spec.provider == ANTHROPIC:
            reply = self._ask_anthropic(spec, system, user, max_tokens)
        else:
            reply = self._ask_openrouter(spec, system, user, max_tokens)
        self._ledger.record(task, spec, reply)
        return reply

    def openrouter_remaining_usd(self) -> Decimal:
        headers = {"Authorization": f"Bearer {self._settings.require('openrouter_api_key')}"}
        response = self._client.get(OPENROUTER_KEY_URL, headers=headers)
        if response.is_error:
            raise ProviderError(f"status {response.status_code} from {OPENROUTER_KEY_URL}")
        remaining = (response.json().get("data") or {}).get("limit_remaining")
        if remaining is None:
            raise ProviderError("the OpenRouter key has no spending limit; set one first")
        return Decimal(str(remaining))

    def _ask_anthropic(self, spec: ModelSpec, system: str, user: str, max_tokens: int) -> Reply:
        headers = {
            "x-api-key": self._settings.require("anthropic_api_key"),
            "anthropic-version": ANTHROPIC_VERSION,
        }
        body = {
            "model": spec.model,
            "max_tokens": max_tokens,
            "thinking": {"type": spec.thinking},
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        data, latency = self._post(ANTHROPIC_URL, headers, body)
        text = "".join(block.get("text", "") for block in data.get("content", []))
        usage = data.get("usage") or {}
        input_tokens = int(usage.get("input_tokens", 0))
        output_tokens = int(usage.get("output_tokens", 0))
        if spec.input_usd_per_million is None or spec.output_usd_per_million is None:
            raise ProviderError(f"no price known for {spec.model}")
        cost = (
            spec.input_usd_per_million * input_tokens + spec.output_usd_per_million * output_tokens
        ) / MILLION
        return Reply(text, input_tokens, output_tokens, cost, latency)

    def _ask_openrouter(self, spec: ModelSpec, system: str, user: str, max_tokens: int) -> Reply:
        headers = {"Authorization": f"Bearer {self._settings.require('openrouter_api_key')}"}
        body = {
            "model": spec.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "reasoning": LOW_REASONING,
            "response_format": {"type": "json_object"},
            "usage": {"include": True},
        }
        data, latency = self._post(OPENROUTER_URL, headers, body)
        choices = data.get("choices") or []
        if not choices:
            raise ResponseFormatError(f"no choices in answer of {spec.model}")
        text = choices[0].get("message", {}).get("content") or ""
        usage = data.get("usage") or {}
        if usage.get("cost") is None:
            raise ResponseFormatError(f"OpenRouter reported no cost for {spec.model}")
        return Reply(
            text,
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            Decimal(str(usage["cost"])),
            latency,
        )

    def _post_once(
        self, url: str, headers: dict[str, str], body: dict[str, Any]
    ) -> tuple[dict[str, Any], float]:
        started = time.perf_counter()
        try:
            response = self._client.post(url, headers=headers, json=body)
        except httpx.TimeoutException as error:
            raise TransientProviderError(f"timeout calling {url}") from error
        except httpx.TransportError as error:
            raise TransientProviderError(f"network error calling {url}: {error}") from error
        latency_ms = (time.perf_counter() - started) * 1000
        if response.status_code in TRANSIENT_STATUS:
            logger.warning("transient status %s from %s", response.status_code, url)
            raise TransientProviderError(f"status {response.status_code} from {url}")
        if response.is_error:
            raise ProviderError(f"status {response.status_code} from {url}: {response.text[:300]}")
        try:
            data = response.json()
        except json.JSONDecodeError as error:
            raise ResponseFormatError(f"non-JSON body from {url}") from error
        if not isinstance(data, dict):
            raise ResponseFormatError(f"unexpected body from {url}")
        return data, latency_ms
