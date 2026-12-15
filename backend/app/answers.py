import asyncio
import logging
from collections.abc import Coroutine, Mapping
from datetime import UTC, datetime
from typing import Any, Protocol

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from app.llm import Paper, Summarizer, ThreadContext, write_bottom_line
from app.models import Answer, Filters, HistoryItem, OverallStatus, RetryBlock, Study, ThreadEntry
from app.studies import load_extracts, mark_cited, search_studies
from app.trials import UNAVAILABLE_MESSAGE, TrialsResult

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "Interrupted before it finished — retry."
STUDIES_FAILED_MESSAGE = "The studies could not be loaded."
WAITING_FOR_STUDIES_MESSAGE = "Needs the studies first — retry the studies."

BLOCKS = ("studies", "bottom_line", "trials")
RETRY_CLAIMS: dict[str, tuple[str, ...]] = {
    "studies": ("studies", "bottom_line"),
    "bottom_line": ("bottom_line",),
    "trials": ("trials",),
}

_running: set[asyncio.Task[None]] = set()


class TrialsSource(Protocol):
    async def get(self, db: AsyncDatabase, topic: str, question: str) -> TrialsResult: ...


def _now() -> datetime:
    return datetime.now(UTC)


def parse_id(answer_id: str) -> ObjectId | None:
    try:
        return ObjectId(answer_id)
    except (InvalidId, TypeError):
        return None


async def ensure_answer_indexes(db: AsyncDatabase) -> None:
    await db["answers"].create_index([("created_at", DESCENDING)], name="created_at_desc")
    await db["answers"].create_index([("root_id", ASCENDING)], name="root_id", sparse=True)


async def find_answer_doc(db: AsyncDatabase, answer_id: str) -> dict[str, Any] | None:
    object_id = parse_id(answer_id)
    if object_id is None:
        return None
    return await db["answers"].find_one({"_id": object_id})


async def create_answer(
    db: AsyncDatabase,
    question: str,
    topic: str,
    filters: Filters | None = None,
    parent: Mapping[str, Any] | None = None,
) -> ObjectId:
    now = _now()
    thread_fields: dict[str, Any] = {}
    if parent is not None:
        thread_fields = {"parent_id": parent["_id"], "root_id": parent.get("root_id") or parent["_id"]}
    result = await db["answers"].insert_one(
        {
            "question": question,
            "topic": topic,
            "filters": (filters or Filters()).model_dump(),
            **thread_fields,
            "created_at": now,
            "studies": {"status": "pending", "items": [], "error": None, "updated_at": now},
            "bottom_line": {"status": "pending", "text": "", "cited": [], "error": None, "updated_at": now},
            "trials": {
                "status": "pending",
                "items": [],
                "stale": False,
                "fetched_at": None,
                "attempts": 0,
                "error": None,
                "updated_at": now,
            },
        }
    )
    return result.inserted_id


async def _thread(db: AsyncDatabase, doc: Mapping[str, Any]) -> list[ThreadEntry]:
    root_id = doc.get("root_id") or doc["_id"]
    cursor = (
        db["answers"]
        .find({"$or": [{"_id": root_id}, {"root_id": root_id}]}, {"question": 1, "created_at": 1, "bottom_line": 1})
        .sort("created_at", ASCENDING)
    )
    entries = [
        ThreadEntry(
            id=str(entry["_id"]),
            question=entry["question"],
            created_at=entry["created_at"],
            bottom_line=entry["bottom_line"]["text"] if entry["bottom_line"]["status"] == "ready" else "",
        )
        async for entry in cursor
    ]
    return entries if len(entries) > 1 else []


async def get_answer(db: AsyncDatabase, answer_id: str) -> Answer | None:
    doc = await find_answer_doc(db, answer_id)
    if doc is None:
        return None
    thread = await _thread(db, doc)
    doc["id"] = str(doc.pop("_id"))
    for key in ("parent_id", "root_id"):
        if doc.get(key) is not None:
            doc[key] = str(doc[key])
    return Answer.model_validate({**doc, "thread": thread})


def overall_status(doc: Mapping[str, Any]) -> OverallStatus:
    statuses = {doc[block]["status"] for block in BLOCKS}
    if "pending" in statuses:
        return "pending"
    return "failed" if "failed" in statuses else "ready"


async def list_history(db: AsyncDatabase, limit: int) -> list[HistoryItem]:
    cursor = (
        db["answers"]
        .find({}, {"question": 1, "topic": 1, "created_at": 1, "parent_id": 1, **{block: 1 for block in BLOCKS}})
        .sort("created_at", DESCENDING)
        .limit(limit)
    )
    return [
        HistoryItem(
            id=str(doc["_id"]),
            question=doc["question"],
            topic=doc["topic"],
            created_at=doc["created_at"],
            status=overall_status(doc),
            is_follow_up=doc.get("parent_id") is not None,
        )
        async for doc in cursor
    ]


async def _set_block(db: AsyncDatabase, object_id: ObjectId, block: str, **fields: Any) -> None:
    update = {f"{block}.{name}": value for name, value in fields.items()}
    update[f"{block}.updated_at"] = _now()
    await db["answers"].update_one({"_id": object_id}, {"$set": update})


async def retrieval_text(db: AsyncDatabase, doc: Mapping[str, Any]) -> str:
    """A follow-up like "And the side effects?" names no treatment; the thread's first question does."""
    root_id = doc.get("root_id")
    if root_id is None:
        return str(doc["question"])
    root = await db["answers"].find_one({"_id": root_id}, {"question": 1})
    return f"{root['question']} {doc['question']}" if root else str(doc["question"])


async def run_studies(db: AsyncDatabase, object_id: ObjectId) -> None:
    doc = await db["answers"].find_one({"_id": object_id}, {"question": 1, "topic": 1, "filters": 1, "root_id": 1})
    if doc is None:
        return
    try:
        filters = Filters.model_validate(doc.get("filters") or {})
        studies = await search_studies(db, doc["topic"], await retrieval_text(db, doc), filters)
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


async def _thread_context(db: AsyncDatabase, doc: Mapping[str, Any]) -> ThreadContext | None:
    if doc.get("parent_id") is None:
        return None
    projection = {"question": 1, "bottom_line": 1}
    parent = await db["answers"].find_one({"_id": doc["parent_id"]}, projection)
    root = await db["answers"].find_one({"_id": doc.get("root_id") or doc["parent_id"]}, projection)
    if parent is None or root is None:
        return None
    parent_line = parent["bottom_line"]
    return ThreadContext(
        first_question=root["question"],
        parent_question=parent["question"],
        parent_bottom_line=parent_line["text"] if parent_line["status"] == "ready" else "",
    )


async def run_bottom_line(db: AsyncDatabase, summarizer: Summarizer, object_id: ObjectId) -> None:
    doc = await db["answers"].find_one(
        {"_id": object_id}, {"question": 1, "studies": 1, "parent_id": 1, "root_id": 1}
    )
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
        context = await _thread_context(db, doc)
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
    result = await write_bottom_line(summarizer, doc["question"], papers, context)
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


async def run_trials(db: AsyncDatabase, trials: TrialsSource, object_id: ObjectId) -> None:
    doc = await db["answers"].find_one({"_id": object_id}, {"question": 1, "topic": 1})
    if doc is None:
        return
    try:
        result = await trials.get(db, doc["topic"], doc["question"])
    except Exception:
        logger.exception("trials lookup failed", extra={"answer_id": str(object_id)})
        result = TrialsResult(status="failed", error=UNAVAILABLE_MESSAGE)
    await _set_block(
        db,
        object_id,
        "trials",
        status=result.status,
        items=[trial.model_dump() for trial in result.items],
        stale=result.stale,
        fetched_at=result.fetched_at,
        attempts=result.attempts,
        error=result.error,
    )


async def _studies_then_bottom_line(db: AsyncDatabase, summarizer: Summarizer, object_id: ObjectId) -> None:
    await run_studies(db, object_id)
    await run_bottom_line(db, summarizer, object_id)


async def build_answer(
    db: AsyncDatabase, summarizer: Summarizer, trials: TrialsSource, object_id: ObjectId
) -> None:
    await asyncio.gather(
        _studies_then_bottom_line(db, summarizer, object_id),
        run_trials(db, trials, object_id),
    )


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
    blocks = RETRY_CLAIMS[block]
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


async def run_retry(
    db: AsyncDatabase, summarizer: Summarizer, trials: TrialsSource, object_id: ObjectId, block: RetryBlock
) -> None:
    if block == "studies":
        await _studies_then_bottom_line(db, summarizer, object_id)
    elif block == "bottom_line":
        await run_bottom_line(db, summarizer, object_id)
    else:
        await run_trials(db, trials, object_id)
