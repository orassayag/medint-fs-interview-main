import asyncio
import logging
from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.llm import Paper, Summarizer, write_bottom_line
from app.models import Answer, RetryBlock, Study
from app.studies import load_extracts, mark_cited, search_studies

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "Interrupted before it finished — retry."
STUDIES_FAILED_MESSAGE = "The studies could not be loaded."
WAITING_FOR_STUDIES_MESSAGE = "Needs the studies first — retry the studies."
TRIALS_NOT_AVAILABLE = "Recruiting trials are not connected yet."

BLOCKS = ("studies", "bottom_line", "trials")

_running: set[asyncio.Task[None]] = set()


def _now() -> datetime:
    return datetime.now(UTC)


def parse_id(answer_id: str) -> ObjectId | None:
    try:
        return ObjectId(answer_id)
    except (InvalidId, TypeError):
        return None


async def ensure_answer_indexes(db: AsyncDatabase) -> None:
    await db["answers"].create_index([("created_at", DESCENDING)], name="created_at_desc")


async def create_answer(db: AsyncDatabase, question: str, topic: str) -> ObjectId:
    now = _now()
    result = await db["answers"].insert_one(
        {
            "question": question,
            "topic": topic,
            "created_at": now,
            "studies": {"status": "pending", "items": [], "error": None, "updated_at": now},
            "bottom_line": {"status": "pending", "text": "", "cited": [], "error": None, "updated_at": now},
            "trials": {
                "status": "empty",
                "items": [],
                "stale": False,
                "fetched_at": None,
                "attempts": 0,
                "error": TRIALS_NOT_AVAILABLE,
                "updated_at": now,
            },
        }
    )
    return result.inserted_id


async def get_answer(db: AsyncDatabase, answer_id: str) -> Answer | None:
    object_id = parse_id(answer_id)
    if object_id is None:
        return None
    doc = await db["answers"].find_one({"_id": object_id})
    if doc is None:
        return None
    doc["id"] = str(doc.pop("_id"))
    return Answer.model_validate(doc)


async def _set_block(db: AsyncDatabase, object_id: ObjectId, block: str, **fields: Any) -> None:
    update = {f"{block}.{name}": value for name, value in fields.items()}
    update[f"{block}.updated_at"] = _now()
    await db["answers"].update_one({"_id": object_id}, {"$set": update})


async def run_studies(db: AsyncDatabase, object_id: ObjectId) -> None:
    doc = await db["answers"].find_one({"_id": object_id}, {"question": 1, "topic": 1})
    if doc is None:
        return
    try:
        studies = await search_studies(db, doc["topic"], doc["question"])
    except Exception:
        logger.exception("study search failed", extra={"answer_id": str(object_id)})
        await _set_block(db, object_id, "studies", status="failed", error=STUDIES_FAILED_MESSAGE)
        return
    await _set_block(
        db,
        object_id,
        "studies",
        status="ready" if studies else "empty",
        items=[study.model_dump() for study in studies],
        error=None,
    )


async def run_bottom_line(db: AsyncDatabase, summarizer: Summarizer, object_id: ObjectId) -> None:
    doc = await db["answers"].find_one({"_id": object_id}, {"question": 1, "studies": 1})
    if doc is None:
        return
    studies_status = doc["studies"]["status"]
    if studies_status == "empty":
        await _set_block(db, object_id, "bottom_line", status="empty", text="", cited=[], error=None)
        return
    if studies_status != "ready":
        await _set_block(db, object_id, "bottom_line", status="failed", error=WAITING_FOR_STUDIES_MESSAGE)
        return

    studies = [Study.model_validate(item) for item in doc["studies"]["items"]]
    try:
        extracts = await load_extracts(db, [study.pmid for study in studies])
    except Exception:
        logger.exception("loading extracts failed", extra={"answer_id": str(object_id)})
        await _set_block(db, object_id, "bottom_line", status="failed", error=STUDIES_FAILED_MESSAGE)
        return
    papers = [
        Paper(
            ref=study.ref,
            title=study.title,
            year=study.year,
            study_type=study.study_type,
            extract=extracts.get(study.pmid, ""),
        )
        for study in sorted(studies, key=lambda study: study.ref)
    ]
    result = await write_bottom_line(summarizer, doc["question"], papers)
    await _set_block(
        db,
        object_id,
        "bottom_line",
        status=result.status,
        text=result.text,
        cited=result.cited,
        error=result.error,
    )
    if result.status == "ready":
        await _set_block(
            db,
            object_id,
            "studies",
            items=[study.model_dump() for study in mark_cited(studies, result.cited)],
        )


async def build_answer(db: AsyncDatabase, summarizer: Summarizer, object_id: ObjectId) -> None:
    await run_studies(db, object_id)
    await run_bottom_line(db, summarizer, object_id)


def start_background(work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
    # The event loop keeps only weak references to tasks; holding them here stops a
    # half-built answer from being garbage-collected mid-flight.
    task = asyncio.create_task(work)
    _running.add(task)
    task.add_done_callback(_running.discard)
    return task


def running_tasks() -> list[asyncio.Task[None]]:
    return list(_running)


async def recover_interrupted(db: AsyncDatabase) -> None:
    for block in BLOCKS:
        await db["answers"].update_many(
            {f"{block}.status": "pending"},
            {"$set": {
                f"{block}.status": "failed",
                f"{block}.error": INTERRUPTED_MESSAGE,
                f"{block}.updated_at": _now(),
            }},
        )


async def claim_retry(db: AsyncDatabase, object_id: ObjectId, block: RetryBlock) -> bool:
    """Atomically flip the block (and, for studies, the bottom line) to pending.

    Returns False when that work is already pending, so a double click or a second
    tab starts one rebuild, not two.
    """
    now = _now()
    blocks: tuple[str, ...] = ("studies", "bottom_line") if block == "studies" else ("bottom_line",)
    claimed = await db["answers"].find_one_and_update(
        {"_id": object_id, **{f"{name}.status": {"$ne": "pending"} for name in blocks}},
        {"$set": {
            **{f"{name}.status": "pending" for name in blocks},
            **{f"{name}.error": None for name in blocks},
            **{f"{name}.updated_at": now for name in blocks},
        }},
        return_document=ReturnDocument.AFTER,
    )
    return claimed is not None


async def run_retry(db: AsyncDatabase, summarizer: Summarizer, object_id: ObjectId, block: RetryBlock) -> None:
    if block == "studies":
        await build_answer(db, summarizer, object_id)
    else:
        await run_bottom_line(db, summarizer, object_id)
