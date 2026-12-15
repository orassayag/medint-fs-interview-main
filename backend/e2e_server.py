"""The real FastAPI app on a throwaway database, with Claude and the trials registry faked.

Used by the Playwright suite (frontend/e2e). Everything else — routes, MongoDB, text search,
background tasks, retries, caching — is the production code. The fakes are steered per test
through /api/__e2e/* routes that exist only in this process.

    MONGO_DB=medint_e2e python e2e_server.py   # serves on E2E_API_PORT (default 8001)
"""

import asyncio
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, Literal

os.environ.setdefault("MONGO_DB", "medint_e2e")
os.environ["ANTHROPIC_API_KEY"] = "e2e-fake-key"

import httpx
import uvicorn
from pydantic import BaseModel
from pymongo import AsyncMongoClient

from app import main
from app.config import get_settings
from app.llm import ClaudeOutput
from app.trials import TrialsClient

SOURCE_DB = "medint"


class Controls(BaseModel):
    summarizer: Literal["ok", "fail", "insufficient"] = "ok"
    summarizer_delay: float = 0.0
    trials: Literal["ok", "down", "empty"] = "ok"
    trials_delay: float = 0.0


class State:
    controls: ClassVar[Controls] = Controls()
    prompts: ClassVar[list[str]] = []
    trials_calls: ClassVar[int] = 0


def _trial(nct_id: str, title: str, status: str = "RECRUITING", **fields: Any) -> dict[str, Any]:
    return {
        "nct_id": nct_id,
        "title": title,
        "status": status,
        "phases": fields.get("phases", ["PHASE3"]),
        "conditions": fields.get("conditions", []),
        "interventions": fields.get("interventions", []),
        "countries": fields.get("countries", ["United States"]),
        "enrollment": fields.get("enrollment", 120),
        "start_date": "2025-01-01",
        "summary": "",
        "url": f"https://clinicaltrials.gov/study/{nct_id}",
    }


def trials_for(topic: str) -> list[dict[str, Any]]:
    recruiting = [
        _trial(f"NCT9{index:07d}", f"{topic.title()} trial {index}", interventions=[f"Drug {index}"])
        for index in range(1, 8)
    ]
    return [*recruiting, _trial("NCT90000099", f"{topic.title()} finished trial", status="COMPLETED")]


async def trials_handler(request: httpx.Request) -> httpx.Response:
    State.trials_calls += 1
    await asyncio.sleep(State.controls.trials_delay)
    if State.controls.trials == "down":
        return httpx.Response(503, json={"detail": "unavailable"})
    topic = request.url.params.get("condition", "")
    items = [] if State.controls.trials == "empty" else trials_for(topic)
    return httpx.Response(200, json={"trials": items})


async def _no_wait(_: float) -> None:
    return None


def fake_trials_client(base_url: str) -> TrialsClient:
    return TrialsClient(base_url, transport=httpx.MockTransport(trials_handler), sleep=_no_wait)


class FakeSummarizer:
    """Cites the first two papers and one number that matches no paper, which the app must drop."""

    def __init__(self, *_: Any) -> None:
        pass

    async def complete(self, system: str, prompt: str) -> ClaudeOutput:
        State.prompts.append(prompt)
        await asyncio.sleep(State.controls.summarizer_delay)
        mode = State.controls.summarizer
        if mode == "fail":
            raise RuntimeError("fake Claude outage")
        if mode == "insufficient":
            return ClaudeOutput(answers_question=False, bottom_line="", cited=[])
        refs = [int(ref) for ref in re.findall(r"^\[(\d+)\]", prompt, flags=re.MULTILINE)][:2]
        sentences = [f"Fake finding number {position} [{ref}]." for position, ref in enumerate(refs, start=1)]
        return ClaudeOutput(answers_question=True, bottom_line=" ".join(sentences) + " Phantom [99].", cited=refs)


main.ClaudeSummarizer = FakeSummarizer  # type: ignore[misc,assignment]
main.TrialsClient = fake_trials_client  # type: ignore[misc,assignment]
app = main.app


class TrialsCacheSeed(BaseModel):
    topic: str
    age_hours: float


@app.post("/api/__e2e/reset", include_in_schema=False)
async def reset(controls: Controls | None = None) -> dict[str, bool]:
    db = app.state.db
    await db["answers"].delete_many({})
    await db["trials_cache"].delete_many({})
    State.controls = controls or Controls()
    State.prompts = []
    State.trials_calls = 0
    return {"ok": True}


@app.post("/api/__e2e/controls", include_in_schema=False)
async def set_controls(controls: Controls) -> Controls:
    State.controls = controls
    return controls


@app.get("/api/__e2e/calls", include_in_schema=False)
async def calls() -> dict[str, Any]:
    return {"prompts": State.prompts, "trials_calls": State.trials_calls}


@app.post("/api/__e2e/trials-cache", include_in_schema=False)
async def seed_trials_cache(seed: TrialsCacheSeed) -> dict[str, bool]:
    fetched_at = datetime.now(UTC) - timedelta(hours=seed.age_hours)
    await app.state.db["trials_cache"].update_one(
        {"_id": seed.topic},
        {"$set": {"trials": trials_for(seed.topic)[:2], "fetched_at": fetched_at}},
        upsert=True,
    )
    return {"ok": True}


async def copy_articles() -> None:
    settings = get_settings()
    if settings.mongo_db == SOURCE_DB:
        raise SystemExit("Refusing to run the e2e server on the real database.")
    client: AsyncMongoClient = AsyncMongoClient(settings.mongo_uri)
    try:
        target = client[settings.mongo_db]
        source_count = await client[SOURCE_DB]["articles"].estimated_document_count()
        if source_count == 0:
            raise SystemExit("medint.articles is empty — run `docker compose up -d` first.")
        if await target["articles"].estimated_document_count() != source_count:
            await target["articles"].drop()
            await client[SOURCE_DB]["articles"].aggregate([{"$out": {"db": settings.mongo_db, "coll": "articles"}}])
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(copy_articles())
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_API_PORT", "8001")), log_level="warning")
