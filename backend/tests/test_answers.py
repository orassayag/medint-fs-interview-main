import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app import answers
from app.llm import ClaudeOutput
from app.main import app
from app.studies import ensure_article_indexes
from app.trials import TrialsResult
from tests.conftest import FakeSummarizer, FakeTrials, article

ApiClient = tuple[httpx.AsyncClient, FakeSummarizer]


class StudiesCheckingSummarizer(FakeSummarizer):
    def __init__(self, db: AsyncDatabase, answer_id: ObjectId) -> None:
        super().__init__(ClaudeOutput(answers_question=True, bottom_line="Survival rose [2].", cited=[2]))
        self.db = db
        self.answer_id = answer_id
        self.studies_status_seen: str | None = None

    async def complete(self, system: str, prompt: str) -> ClaudeOutput:
        doc = await self.db["answers"].find_one({"_id": self.answer_id})
        assert doc is not None
        self.studies_status_seen = doc["studies"]["status"]
        return await super().complete(system, prompt)


@pytest.fixture
async def seeded(db: AsyncDatabase) -> AsyncDatabase:
    await db["articles"].insert_many(
        [
            article("1", "Temozolomide improves survival in glioblastoma", pub_types="Meta-Analysis"),
            article("2", "Radiotherapy with temozolomide survival trial", pub_types="Randomized Controlled Trial"),
            article("3", "Temozolomide toxicity review", pub_types="Review"),
        ]
    )
    await ensure_article_indexes(db)
    return db


async def test_bottom_line_runs_only_after_studies(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    summarizer = StudiesCheckingSummarizer(seeded, object_id)
    await answers.build_answer(seeded, summarizer, FakeTrials(), object_id)

    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert summarizer.studies_status_seen == "ready"
    assert answer.studies.status == "ready"
    assert answer.bottom_line.status == "ready"
    assert answer.bottom_line.cited == [2]
    assert answer.studies.items[0].ref == 2 and answer.studies.items[0].cited
    assert "[1]" in summarizer.calls[0][1] and "CONCLUSIONS:" in summarizer.calls[0][1]


async def test_no_matching_papers_gives_empty_blocks_and_no_claude_call(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does melatonin cure it?", "sepsis")
    summarizer = FakeSummarizer()
    await answers.build_answer(seeded, summarizer, FakeTrials(), object_id)
    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert (answer.studies.status, answer.bottom_line.status) == ("empty", "empty")
    assert summarizer.calls == []


async def test_pending_blocks_become_failed_on_startup(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Q about temozolomide?", "glioblastoma")
    await answers.recover_interrupted(seeded)
    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert answer.studies.status == "failed"
    assert answer.bottom_line.status == "failed"
    assert answer.trials.status == "failed"
    assert answer.studies.error == answers.INTERRUPTED_MESSAGE


async def test_retrying_studies_reruns_search_then_bottom_line(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.recover_interrupted(seeded)

    assert await answers.claim_retry(seeded, object_id, "studies")
    summarizer = StudiesCheckingSummarizer(seeded, object_id)
    await answers.run_retry(seeded, summarizer, FakeTrials(), object_id, "studies")

    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert summarizer.studies_status_seen == "ready"
    assert (answer.studies.status, answer.bottom_line.status) == ("ready", "ready")


async def test_failed_bottom_line_retry_succeeds(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.build_answer(seeded, FakeSummarizer(error=RuntimeError("bad key")), FakeTrials(), object_id)
    failed = await answers.get_answer(seeded, str(object_id))
    assert failed is not None and failed.bottom_line.status == "failed"

    assert await answers.claim_retry(seeded, object_id, "bottom_line")
    await answers.run_retry(seeded, FakeSummarizer(), FakeTrials(), object_id, "bottom_line")
    fixed = await answers.get_answer(seeded, str(object_id))
    assert fixed is not None and fixed.bottom_line.status == "ready"


@pytest.fixture
async def api(seeded: AsyncDatabase) -> AsyncIterator[ApiClient]:
    summarizer = FakeSummarizer()
    app.state.db = seeded
    app.state.summarizer = summarizer
    app.state.trials = FakeTrials()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, summarizer


async def test_second_retry_while_pending_gets_409_and_runs_nothing(
    api: ApiClient, seeded: AsyncDatabase
) -> None:
    client, summarizer = api
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")

    response = await client.post(f"/api/questions/{object_id}/retry", params={"block": "studies"})
    assert response.status_code == 409
    response = await client.post(f"/api/questions/{object_id}/retry", params={"block": "bottom_line"})
    assert response.status_code == 409
    assert summarizer.calls == []
    assert answers.running_tasks() == []


async def test_double_retry_starts_one_rebuild(api: ApiClient, seeded: AsyncDatabase) -> None:
    client, summarizer = api
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.recover_interrupted(seeded)

    first, second = await asyncio.gather(
        client.post(f"/api/questions/{object_id}/retry", params={"block": "studies"}),
        client.post(f"/api/questions/{object_id}/retry", params={"block": "studies"}),
    )
    assert sorted([first.status_code, second.status_code]) == [202, 409]
    await asyncio.gather(*answers.running_tasks())
    assert len(summarizer.calls) == 1


async def test_ask_question_routes(api: ApiClient) -> None:
    client, _ = api
    response = await client.post("/api/questions", json={"question": "What helps with headaches?"})
    assert response.status_code == 422
    assert response.json()["detail"]["topics"] == ["glioblastoma", "type 2 diabetes", "heart failure", "sepsis"]

    response = await client.post("/api/questions", json={"question": "Does temozolomide improve survival in GBM?"})
    assert response.status_code == 201
    answer_id = response.json()["id"]
    await asyncio.gather(*answers.running_tasks())

    response = await client.get(f"/api/questions/{answer_id}")
    body = response.json()
    assert [body["studies"]["status"], body["bottom_line"]["status"]] == ["ready", "ready"]
    assert (await client.get("/api/questions/not-an-id")).status_code == 404


FAILED_TRIALS = TrialsResult(status="failed", attempts=3, error="Trials are unavailable right now.")


async def _wait_for(seeded: AsyncDatabase, object_id: ObjectId, block: str, status: str) -> dict:
    for _ in range(200):
        doc = await seeded["answers"].find_one({"_id": object_id})
        assert doc is not None
        if doc[block]["status"] == status:
            return doc
        await asyncio.sleep(0.01)
    raise AssertionError(f"{block} never became {status}")


async def test_slow_failing_trials_never_hold_back_or_change_the_other_blocks(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    build = asyncio.create_task(
        answers.build_answer(seeded, FakeSummarizer(), FakeTrials(FAILED_TRIALS, delay=0.5), object_id)
    )
    doc = await _wait_for(seeded, object_id, "bottom_line", "ready")
    assert doc["trials"]["status"] == "pending"
    await build

    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert (answer.studies.status, answer.bottom_line.status, answer.trials.status) == ("ready", "ready", "failed")
    assert answer.bottom_line.text == "It helps [1]."


async def test_trials_retry_reruns_only_trials(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    summarizer = FakeSummarizer()
    await answers.build_answer(seeded, summarizer, FakeTrials(FAILED_TRIALS), object_id)
    before = await seeded["answers"].find_one({"_id": object_id})
    assert before is not None

    assert await answers.claim_retry(seeded, object_id, "trials")
    trials = FakeTrials()
    await answers.run_retry(seeded, summarizer, trials, object_id, "trials")

    after = await seeded["answers"].find_one({"_id": object_id})
    assert after is not None
    assert after["trials"]["status"] == "ready"
    assert after["trials"]["items"][0]["nct_id"] == "NCT1"
    assert after["studies"] == before["studies"] and after["bottom_line"] == before["bottom_line"]
    assert len(summarizer.calls) == 1 and len(trials.calls) == 1


async def test_double_trials_retry_starts_one_fetch(api: ApiClient, seeded: AsyncDatabase) -> None:
    client, _ = api
    app.state.trials = FakeTrials(delay=0.2)
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.recover_interrupted(seeded)

    first, second = await asyncio.gather(
        client.post(f"/api/questions/{object_id}/retry", params={"block": "trials"}),
        client.post(f"/api/questions/{object_id}/retry", params={"block": "trials"}),
    )
    assert sorted([first.status_code, second.status_code]) == [202, 409]
    await asyncio.gather(*answers.running_tasks())
    assert len(app.state.trials.calls) == 1


async def test_third_question_retrieves_with_first_and_latest_question(
    seeded: AsyncDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    searched: list[str] = []
    real_search = answers.search_studies

    async def spy(db, topic, text, filters=None):  # type: ignore[no-untyped-def]
        searched.append(text)
        return await real_search(db, topic, text, filters)

    monkeypatch.setattr(answers, "search_studies", spy)
    summarizer, trials = FakeSummarizer(), FakeTrials()
    first = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.build_answer(seeded, summarizer, trials, first)
    first_doc = await seeded["answers"].find_one({"_id": first})
    second = await answers.create_answer(seeded, "What about patients over 70?", "glioblastoma", parent=first_doc)
    await answers.build_answer(seeded, summarizer, trials, second)
    second_doc = await seeded["answers"].find_one({"_id": second})
    third = await answers.create_answer(seeded, "And the side effects?", "glioblastoma", parent=second_doc)
    await answers.build_answer(seeded, summarizer, trials, third)

    assert searched[2] == "Does temozolomide improve survival? And the side effects?"
    third_prompt = summarizer.calls[2][1]
    assert "First question: Does temozolomide improve survival?" in third_prompt
    assert "Previous question: What about patients over 70?" in third_prompt

    answer = await answers.get_answer(seeded, str(third))
    assert answer is not None
    assert (answer.parent_id, answer.root_id) == (str(second), str(first))
    assert [entry.id for entry in answer.thread] == [str(first), str(second), str(third)]


async def test_follow_up_route_inherits_topic_and_filters(api: ApiClient, seeded: AsyncDatabase) -> None:
    client, _ = api
    response = await client.post(
        "/api/questions",
        json={"question": "Does temozolomide improve survival in GBM?", "filters": {"year_from": 2015}},
    )
    parent_id = response.json()["id"]
    await asyncio.gather(*answers.running_tasks())

    response = await client.post("/api/questions", json={"question": "What about patients over 70?", "parent_id": parent_id})
    assert response.status_code == 201
    await asyncio.gather(*answers.running_tasks())
    body = (await client.get(f"/api/questions/{response.json()['id']}")).json()
    assert body["topic"] == "glioblastoma"
    assert body["filters"]["year_from"] == 2015
    assert body["thread"][0]["id"] == parent_id

    missing = await client.post("/api/questions", json={"question": "And then?", "parent_id": str(ObjectId())})
    assert missing.status_code == 404


async def test_history_lists_newest_first_with_overall_status(api: ApiClient, seeded: AsyncDatabase) -> None:
    client, _ = api
    ids = []
    for question in ("Temozolomide survival in GBM?", "Temozolomide toxicity in GBM?", "Radiotherapy in GBM?"):
        ids.append((await client.post("/api/questions", json={"question": question})).json()["id"])
        await asyncio.gather(*answers.running_tasks())
    await answers.create_answer(seeded, "Still building in GBM?", "glioblastoma")

    items = (await client.get("/api/questions", params={"limit": 3})).json()
    assert [item["status"] for item in items] == ["pending", "ready", "ready"]
    assert [item["id"] for item in items[1:]] == [ids[2], ids[1]]
    assert set(items[0]) == {"id", "question", "topic", "created_at", "status", "is_follow_up"}
