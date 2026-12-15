from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Topic = Literal["glioblastoma", "type 2 diabetes", "heart failure", "sepsis"]
BlockStatus = Literal["pending", "ready", "failed", "empty"]
BottomLineStatus = Literal["pending", "ready", "failed", "empty", "insufficient"]
OverallStatus = Literal["pending", "ready", "failed"]
RetryBlock = Literal["studies", "bottom_line", "trials"]
StudyType = Literal[
    "Meta-analysis",
    "Systematic review",
    "Randomized controlled trial",
    "Guideline",
    "Clinical trial",
    "Review",
    "Observational study",
    "Case report",
]


class Filters(BaseModel):
    year_from: int | None = Field(default=None, ge=1900, le=2100)
    year_to: int | None = Field(default=None, ge=1900, le=2100)
    study_types: list[StudyType] = []

    @model_validator(mode="after")
    def years_in_order(self) -> Self:
        if self.year_from is not None and self.year_to is not None and self.year_from > self.year_to:
            raise ValueError("year_from must not be after year_to")
        return self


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


class Trial(BaseModel):
    nct_id: str
    title: str
    status: str
    phases: list[str] = []
    conditions: list[str] = []
    interventions: list[str] = []
    countries: list[str] = []
    enrollment: int | None = None
    start_date: str | None = None
    summary: str = ""
    url: str = ""


class TrialsBlock(BaseModel):
    status: BlockStatus
    items: list[Trial] = []
    stale: bool = False
    fetched_at: datetime | None = None
    attempts: int = 0
    error: str | None = None
    updated_at: datetime


class QuestionCreate(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    topic: Topic | None = None
    filters: Filters | None = None
    parent_id: str | None = None


class QuestionCreated(BaseModel):
    id: str


class ThreadEntry(BaseModel):
    id: str
    question: str
    created_at: datetime
    bottom_line: str = ""


class Answer(BaseModel):
    id: str
    question: str
    topic: Topic
    filters: Filters = Filters()
    parent_id: str | None = None
    root_id: str | None = None
    created_at: datetime
    studies: StudiesBlock
    bottom_line: BottomLineBlock
    trials: TrialsBlock
    thread: list[ThreadEntry] = []


class HistoryItem(BaseModel):
    id: str
    question: str
    topic: Topic
    created_at: datetime
    status: OverallStatus
    is_follow_up: bool = False


class TopicRequired(BaseModel):
    message: str
    matched: list[str]
    topics: list[str]
