import asyncio

import httpx
import pytest
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app import answers
from app.llm import ClaudeOutput
from app.main import app
from app.studies import ensure_article_indexes
from tests.conftest import FakeSummarizer, article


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
    await answers.build_answer(seeded, summarizer, object_id)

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
    await answers.build_answer(seeded, summarizer, object_id)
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
    assert answer.studies.error == answers.INTERRUPTED_MESSAGE


async def test_retrying_studies_reruns_search_then_bottom_line(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.recover_interrupted(seeded)

    assert await answers.claim_retry(seeded, object_id, "studies")
    summarizer = StudiesCheckingSummarizer(seeded, object_id)
    await answers.run_retry(seeded, summarizer, object_id, "studies")

    answer = await answers.get_answer(seeded, str(object_id))
    assert answer is not None
    assert summarizer.studies_status_seen == "ready"
    assert (answer.studies.status, answer.bottom_line.status) == ("ready", "ready")


async def test_failed_bottom_line_retry_succeeds(seeded: AsyncDatabase) -> None:
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")
    await answers.build_answer(seeded, FakeSummarizer(error=RuntimeError("bad key")), object_id)
    failed = await answers.get_answer(seeded, str(object_id))
    assert failed is not None and failed.bottom_line.status == "failed"

    assert await answers.claim_retry(seeded, object_id, "bottom_line")
    await answers.run_retry(seeded, FakeSummarizer(), object_id, "bottom_line")
    fixed = await answers.get_answer(seeded, str(object_id))
    assert fixed is not None and fixed.bottom_line.status == "ready"


@pytest.fixture
async def api(seeded: AsyncDatabase):
    summarizer = FakeSummarizer()
    app.state.db = seeded
    app.state.summarizer = summarizer
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, summarizer


async def test_second_retry_while_pending_gets_409_and_runs_nothing(api, seeded: AsyncDatabase) -> None:
    client, summarizer = api
    object_id = await answers.create_answer(seeded, "Does temozolomide improve survival?", "glioblastoma")

    response = await client.post(f"/api/questions/{object_id}/retry", params={"block": "studies"})
    assert response.status_code == 409
    response = await client.post(f"/api/questions/{object_id}/retry", params={"block": "bottom_line"})
    assert response.status_code == 409
    assert summarizer.calls == []
    assert answers.running_tasks() == []


async def test_double_retry_starts_one_rebuild(api, seeded: AsyncDatabase) -> None:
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


async def test_ask_question_routes(api) -> None:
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
