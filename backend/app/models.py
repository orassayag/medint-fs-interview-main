from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Topic = Literal["glioblastoma", "type 2 diabetes", "heart failure", "sepsis"]
BlockStatus = Literal["pending", "ready", "failed", "empty"]
BottomLineStatus = Literal["pending", "ready", "failed", "empty", "insufficient"]
RetryBlock = Literal["studies", "bottom_line"]


class Study(BaseModel):
    ref: int
    pmid: str
    title: str
    year: int | None = None
    journal: str = ""
    study_type: str
    cited: bool = False


class StudiesBlock(BaseModel):
    status: BlockStatus
    items: list[Study] = []
    error: str | None = None
    updated_at: datetime


class BottomLineBlock(BaseModel):
    status: BottomLineStatus
    text: str = ""
    cited: list[int] = []
    error: str | None = None
    updated_at: datetime


class TrialsBlock(BaseModel):
    status: BlockStatus
    items: list[dict[str, object]] = []
    stale: bool = False
    fetched_at: datetime | None = None
    attempts: int = 0
    error: str | None = None
    updated_at: datetime


class QuestionCreate(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    topic: Topic | None = None


class QuestionCreated(BaseModel):
    id: str


class Answer(BaseModel):
    id: str
    question: str
    topic: Topic
    created_at: datetime
    studies: StudiesBlock
    bottom_line: BottomLineBlock
    trials: TrialsBlock


class TopicRequired(BaseModel):
    message: str
    matched: list[str]
    topics: list[str]
