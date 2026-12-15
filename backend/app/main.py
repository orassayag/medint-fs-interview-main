from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from anthropic import AsyncAnthropic
from fastapi import FastAPI, HTTPException, Query, Request, status
from pymongo import AsyncMongoClient

from app import answers
from app.config import get_settings
from app.llm import ClaudeSummarizer
from app.models import (
    Answer,
    Filters,
    HistoryItem,
    QuestionCreate,
    QuestionCreated,
    RetryBlock,
    TopicRequired,
)
from app.studies import ensure_article_indexes
from app.topics import TOPICS, detect_topics
from app.trials import TrialsClient, TrialsService


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    client: AsyncMongoClient = AsyncMongoClient(settings.mongo_uri, tz_aware=True)
    app.state.db = client[settings.mongo_db]
    app.state.summarizer = ClaudeSummarizer(
        AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=1), settings.claude_model
    )
    app.state.trials = TrialsService(TrialsClient(settings.trials_url))
    await ensure_article_indexes(app.state.db)
    await answers.ensure_answer_indexes(app.state.db)
    await answers.recover_interrupted(app.state.db)
    yield
    await client.close()


app = FastAPI(title="Medint FS assessment", lifespan=lifespan)


@app.get("/api/health")
async def health(request: Request) -> dict[str, int | str | bool]:
    articles = await request.app.state.db["articles"].estimated_document_count()
    return {
        "status": "ok",
        "articles": articles,
        "claude_key_set": bool(get_settings().anthropic_api_key),
    }


@app.post(
    "/api/questions",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"description": "parent_id names no stored answer"},
        422: {"model": TopicRequired, "description": "No single condition found"},
    },
)
async def ask_question(body: QuestionCreate, request: Request) -> QuestionCreated:
    db = request.app.state.db
    question = body.question.strip()
    parent = None
    if body.parent_id is not None:
        parent = await answers.find_answer_doc(db, body.parent_id)
        if parent is None:
            raise HTTPException(status_code=404, detail=f"No answer with id {body.parent_id!r} to follow up on.")

    if parent is not None:
        topic: str = parent["topic"]
        filters = body.filters if body.filters is not None else Filters.model_validate(parent.get("filters") or {})
    else:
        filters = body.filters or Filters()
        topic = body.topic or _single_topic(question)

    object_id = await answers.create_answer(db, question, topic, filters, parent)
    answers.start_background(
        answers.build_answer(db, request.app.state.summarizer, request.app.state.trials, object_id)
    )
    return QuestionCreated(id=str(object_id))


def _single_topic(question: str) -> str:
    matched = detect_topics(question)
    if len(matched) != 1:
        message = (
            "Pick the condition this question is about."
            if not matched
            else "This question mentions more than one condition — pick one."
        )
        raise HTTPException(
            status_code=422,
            detail=TopicRequired(message=message, matched=matched, topics=list(TOPICS)).model_dump(),
        )
    return matched[0]


@app.get("/api/questions")
async def list_questions(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> list[HistoryItem]:
    return await answers.list_history(request.app.state.db, limit)


@app.get("/api/questions/{answer_id}")
async def read_answer(answer_id: str, request: Request) -> Answer:
    answer = await answers.get_answer(request.app.state.db, answer_id)
    if answer is None:
        raise HTTPException(status_code=404, detail=f"No answer with id {answer_id!r}.")
    return answer


@app.post("/api/questions/{answer_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_block(answer_id: str, block: RetryBlock, request: Request) -> QuestionCreated:
    db = request.app.state.db
    object_id = answers.parse_id(answer_id)
    if object_id is None or await db["answers"].count_documents({"_id": object_id}, limit=1) == 0:
        raise HTTPException(status_code=404, detail=f"No answer with id {answer_id!r}.")
    if not await answers.claim_retry(db, object_id, block):
        raise HTTPException(status_code=409, detail=f"The {block} block is already being rebuilt.")
    answers.start_background(
        answers.run_retry(db, request.app.state.summarizer, request.app.state.trials, object_id, block)
    )
    return QuestionCreated(id=answer_id)
