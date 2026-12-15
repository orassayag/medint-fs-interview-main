import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pymongo.asynchronous.database import AsyncDatabase

from app.trials import BACKOFF_SECONDS, TrialsClient, TrialsService, keep_recruiting, rank_trials
from tests.conftest import trial

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
TOPIC = "heart failure"


def raw_trial(nct_id: str, title: str, status: str = "RECRUITING", **fields: Any) -> dict[str, Any]:
    return {"nct_id": nct_id, "topic": TOPIC, "title": title, "status": status, **fields}


def ok(trials: list[dict[str, Any]]) -> httpx.Response:
    return httpx.Response(200, json={"condition": TOPIC, "count": len(trials), "trials": trials})


class Recorder:
    def __init__(self, *outcomes: httpx.Response | Exception) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)

    def service(self, now: Callable[[], datetime] = lambda: NOW) -> TrialsService:
        client = TrialsClient("http://trials.test", transport=httpx.MockTransport(self.handler), sleep=self.sleep)
        return TrialsService(client, now=now)


async def seed_cache(db: AsyncDatabase, age: timedelta) -> datetime:
    fetched_at = NOW - age
    await db["trials_cache"].insert_one(
        {"_id": TOPIC, "trials": [trial("NCT-CACHED", "Cached trial").model_dump()], "fetched_at": fetched_at}
    )
    return fetched_at


async def test_fresh_cache_is_served_without_calling_the_service(db: AsyncDatabase) -> None:
    fetched_at = await seed_cache(db, timedelta(hours=23))
    recorder = Recorder(ok([]))
    result = await recorder.service().get(db, TOPIC, "q")
    assert recorder.requests == []
    assert (result.status, result.stale, result.fetched_at) == ("ready", False, fetched_at)
    assert [item.nct_id for item in result.items] == ["NCT-CACHED"]


async def test_day_old_cache_triggers_a_fetch_and_is_replaced(db: AsyncDatabase) -> None:
    await seed_cache(db, timedelta(hours=25))
    recorder = Recorder(ok([raw_trial("NCT-NEW", "New trial")]))
    result = await recorder.service().get(db, TOPIC, "q")
    assert len(recorder.requests) == 1
    assert recorder.requests[0].url.params["condition"] == TOPIC
    assert (result.status, result.fetched_at, result.attempts) == ("ready", NOW, 1)
    cache = await db["trials_cache"].find_one({"_id": TOPIC})
    assert cache is not None and cache["fetched_at"] == NOW
    assert [item["nct_id"] for item in cache["trials"]] == ["NCT-NEW"]


async def test_503_then_200_succeeds_on_the_second_try(db: AsyncDatabase) -> None:
    recorder = Recorder(httpx.Response(503), ok([raw_trial("NCT1", "Trial")]))
    result = await recorder.service().get(db, TOPIC, "q")
    assert (result.status, result.attempts) == ("ready", 2)
    assert recorder.sleeps == [BACKOFF_SECONDS[0]]


async def test_three_timeouts_fall_back_to_the_cache_marked_stale(db: AsyncDatabase) -> None:
    fetched_at = await seed_cache(db, timedelta(days=3))
    recorder = Recorder(httpx.ReadTimeout("hung"))
    result = await recorder.service().get(db, TOPIC, "q")
    assert len(recorder.requests) == 3
    assert recorder.sleeps == list(BACKOFF_SECONDS)
    assert (result.status, result.stale, result.fetched_at, result.attempts) == ("ready", True, fetched_at, 3)


async def test_failures_with_no_cache_give_failed(db: AsyncDatabase) -> None:
    recorder = Recorder(httpx.ConnectError("refused"))
    result = await recorder.service().get(db, TOPIC, "q")
    assert result.status == "failed"
    assert result.error
    assert result.items == []


async def test_400_is_not_retried(db: AsyncDatabase) -> None:
    recorder = Recorder(httpx.Response(400, json={"error": "unknown condition"}))
    result = await recorder.service().get(db, TOPIC, "q")
    assert len(recorder.requests) == 1
    assert (result.status, result.attempts) == ("failed", 1)


async def test_overall_deadline_stops_a_hanging_service(db: AsyncDatabase) -> None:
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return ok([])

    client = TrialsClient("http://trials.test", transport=httpx.MockTransport(hang), overall_timeout=0.05)
    result = await TrialsService(client, now=lambda: NOW).get(db, TOPIC, "q")
    assert result.status == "failed"


async def test_concurrent_cold_lookups_share_one_fetch(db: AsyncDatabase) -> None:
    recorder = Recorder(ok([raw_trial("NCT1", "Trial")]))
    service = recorder.service()
    first, second = await asyncio.gather(service.get(db, TOPIC, "a"), service.get(db, TOPIC, "b"))
    assert len(recorder.requests) == 1
    assert first.status == second.status == "ready"


def test_only_recruiting_trials_are_kept() -> None:
    kept = keep_recruiting(
        [
            raw_trial("A", "Open", "RECRUITING"),
            raw_trial("B", "Soon", "NOT_YET_RECRUITING"),
            raw_trial("C", "Done", "COMPLETED"),
            {"title": "no id"},
        ]
    )
    assert [item.nct_id for item in kept] == ["A"]


def test_ranking_puts_question_word_matches_first() -> None:
    trials = [
        trial("NONE", "Exercise programme", interventions=["Walking"]),
        trial("ONE", "Dapagliflozin outcomes", conditions=["Heart Failure"]),
        trial("TWO", "Dapagliflozin in elderly", interventions=["Dapagliflozin"], conditions=["Elderly"]),
    ]
    ranked = rank_trials(trials, "Does dapagliflozin help elderly heart failure patients?")
    assert [item.nct_id for item in ranked] == ["TWO", "ONE", "NONE"]
