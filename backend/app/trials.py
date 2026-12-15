import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx
from pydantic import ValidationError
from pymongo.asynchronous.database import AsyncDatabase

from app.models import Trial

logger = logging.getLogger(__name__)

CACHE_MAX_AGE = timedelta(hours=24)
ATTEMPT_TIMEOUT_SECONDS = 20.0
BACKOFF_SECONDS = (1.0, 2.0)
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
OVERALL_TIMEOUT_SECONDS = 70.0
RECRUITING = "RECRUITING"

UNAVAILABLE_MESSAGE = "Trials are unavailable right now — the trials registry did not answer."

_STOP_WORDS = {
    "the", "and", "for", "with", "does", "did", "what", "which", "who", "how", "are", "was",
    "were", "can", "could", "would", "should", "about", "than", "that", "this", "from", "into",
    "patient", "patients", "help", "helps", "treatment", "treat", "therapy", "use", "using",
    "glioblastoma", "type", "diabetes", "heart", "failure", "sepsis", "septic",
}


class TrialsUnavailable(Exception):
    def __init__(self, message: str, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass
class TrialsResult:
    status: Literal["ready", "empty", "failed"]
    items: list[Trial] = field(default_factory=list)
    stale: bool = False
    fetched_at: datetime | None = None
    attempts: int = 0
    error: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def keep_recruiting(raw_trials: Iterable[Any]) -> list[Trial]:
    kept = []
    for raw in raw_trials:
        try:
            trial = Trial.model_validate(raw)
        except ValidationError:
            nct_id = raw.get("nct_id") if isinstance(raw, dict) else None
            logger.warning("skipping malformed trial", extra={"nct_id": nct_id})
            continue
        if trial.status == RECRUITING:
            kept.append(trial)
    return kept


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2}


def rank_trials(trials: list[Trial], question: str) -> list[Trial]:
    question_words = _words(question) - _STOP_WORDS

    def overlap(trial: Trial) -> int:
        trial_words = _words(" ".join([trial.title, *trial.conditions, *trial.interventions]))
        return len(question_words & trial_words)

    return sorted(trials, key=overlap, reverse=True)


class TrialsClient:
    def __init__(
        self,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        attempt_timeout: float = ATTEMPT_TIMEOUT_SECONDS,
        overall_timeout: float = OVERALL_TIMEOUT_SECONDS,
    ) -> None:
        self._base_url = base_url
        self._transport = transport
        self._sleep = sleep
        self._attempt_timeout = attempt_timeout
        self._overall_timeout = overall_timeout

    async def fetch(self, topic: str) -> tuple[list[Trial], int]:
        attempts = 0
        try:
            async with asyncio.timeout(self._overall_timeout):
                async with httpx.AsyncClient(
                    base_url=self._base_url, transport=self._transport, timeout=self._attempt_timeout
                ) as client:
                    while True:
                        attempts += 1
                        try:
                            response = await client.get("/trials", params={"condition": topic})
                        except (httpx.TimeoutException, httpx.TransportError) as error:
                            reason = f"{type(error).__name__}"
                        else:
                            if response.status_code < 500:
                                if response.status_code != 200:
                                    raise TrialsUnavailable(
                                        f"trials service answered {response.status_code}", attempts
                                    )
                                return keep_recruiting(response.json().get("trials", [])), attempts
                            reason = f"HTTP {response.status_code}"
                        logger.warning(
                            "trials attempt failed", extra={"topic": topic, "attempt": attempts, "reason": reason}
                        )
                        if attempts >= MAX_ATTEMPTS:
                            raise TrialsUnavailable(f"all attempts failed, last: {reason}", attempts)
                        await self._sleep(BACKOFF_SECONDS[attempts - 1])
        except TimeoutError as error:
            raise TrialsUnavailable("overall trials deadline passed", attempts) from error
        except ValueError as error:
            raise TrialsUnavailable("trials service sent unreadable JSON", attempts) from error


class TrialsService:
    """Cache-first trials lookup; concurrent cold-cache lookups for one topic share one fetch."""

    def __init__(self, client: TrialsClient, now: Callable[[], datetime] = _now) -> None:
        self._client = client
        self._now = now
        self._in_flight: dict[str, asyncio.Task[TrialsResult]] = {}

    async def get(self, db: AsyncDatabase, topic: str, question: str) -> TrialsResult:
        task = self._in_flight.get(topic)
        if task is None:
            task = asyncio.create_task(self._load(db, topic))
            self._in_flight[topic] = task
            task.add_done_callback(lambda _: self._in_flight.pop(topic, None))
        result = await asyncio.shield(task)
        return TrialsResult(
            status=result.status,
            items=rank_trials(result.items, question),
            stale=result.stale,
            fetched_at=result.fetched_at,
            attempts=result.attempts,
            error=result.error,
        )

    async def _load(self, db: AsyncDatabase, topic: str) -> TrialsResult:
        cache = await db["trials_cache"].find_one({"_id": topic})
        cached = [Trial.model_validate(item) for item in cache["trials"]] if cache else []
        if cache is not None and self._now() - cache["fetched_at"] < CACHE_MAX_AGE:
            return _from_list(cached, cache["fetched_at"], attempts=0)

        try:
            trials, attempts = await self._client.fetch(topic)
        except TrialsUnavailable as error:
            logger.warning(
                "trials unavailable",
                extra={"topic": topic, "reason": str(error), "has_cache": cache is not None},
            )
            if cache is None:
                return TrialsResult(status="failed", attempts=error.attempts, error=UNAVAILABLE_MESSAGE)
            stale = _from_list(cached, cache["fetched_at"], attempts=error.attempts)
            stale.stale = True
            return stale

        fetched_at = self._now()
        await db["trials_cache"].update_one(
            {"_id": topic},
            {"$set": {"trials": [trial.model_dump() for trial in trials], "fetched_at": fetched_at}},
            upsert=True,
        )
        return _from_list(trials, fetched_at, attempts=attempts)


def _from_list(trials: list[Trial], fetched_at: datetime, attempts: int) -> TrialsResult:
    return TrialsResult(
        status="ready" if trials else "empty", items=trials, fetched_at=fetched_at, attempts=attempts
    )
