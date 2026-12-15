import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

from app.llm import ClaudeOutput
from app.models import Trial
from app.trials import TrialsResult

TEST_DB = "medint_test"


@pytest.fixture
async def db() -> AsyncIterator[AsyncDatabase]:
    client: AsyncMongoClient = AsyncMongoClient(
        os.environ.get("MONGO_URI", "mongodb://localhost:27017"), serverSelectionTimeoutMS=2000, tz_aware=True
    )
    try:
        await client.admin.command("ping")
    except PyMongoError:
        await client.close()
        pytest.skip("MongoDB is not reachable on localhost:27017")
    await client.drop_database(TEST_DB)
    yield client[TEST_DB]
    await client.drop_database(TEST_DB)
    await client.close()


def article(pmid: str, title: str, **fields: Any) -> dict[str, Any]:
    return {
        "pmid": pmid,
        "topic": "glioblastoma",
        "title": title,
        "abstract": fields.pop("abstract", f"RESULTS: {title} results. CONCLUSIONS: {title} works."),
        "journal": "J Test",
        "year": fields.pop("year", 2020),
        "pub_types": fields.pop("pub_types", "Journal Article"),
        "mesh_terms": "Glioblastoma|Temozolomide",
        "comments_corrections": fields.pop("comments_corrections", ""),
        **fields,
    }


class FakeSummarizer:
    def __init__(self, output: ClaudeOutput | None = None, error: Exception | None = None) -> None:
        self.output = output or ClaudeOutput(answers_question=True, bottom_line="It helps [1].", cited=[1])
        self.error = error
        self.calls: list[tuple[str, str]] = []

    async def complete(self, system: str, prompt: str) -> ClaudeOutput:
        self.calls.append((system, prompt))
        if self.error is not None:
            raise self.error
        return self.output


class FakeTrials:
    def __init__(self, result: TrialsResult | None = None, delay: float = 0.0) -> None:
        self.result = result or TrialsResult(
            status="ready", items=[trial("NCT1", "Temozolomide trial")], fetched_at=datetime.now(UTC), attempts=1
        )
        self.delay = delay
        self.calls: list[tuple[str, str]] = []

    async def get(self, db: AsyncDatabase, topic: str, question: str) -> TrialsResult:
        self.calls.append((topic, question))
        await asyncio.sleep(self.delay)
        return self.result


def trial(nct_id: str, title: str, **fields: Any) -> Trial:
    return Trial(nct_id=nct_id, title=title, status=fields.pop("status", "RECRUITING"), **fields)
