"""Contratti dell'API."""
from __future__ import annotations

import datetime as dt
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- aree tematiche ---------------------------------------------------------
class AreaCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class AreaOut(ORM):
    id: uuid.UUID
    name: str
    order_index: int
    created_at: dt.datetime


# --- corsi -----------------------------------------------------------------
class CourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    source_path: str = Field(description="Cartella con il materiale; le sottocartelle vengono esplorate")
    language: str = "it"
    area_id: uuid.UUID | None = None


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    area_id: uuid.UUID | None = None


class CourseOut(ORM):
    id: uuid.UUID
    area_id: uuid.UUID | None
    name: str
    source_path: str
    status: str
    language: str
    stats: dict
    created_at: dt.datetime


# --- job -------------------------------------------------------------------
class JobOut(ORM):
    id: uuid.UUID
    course_id: uuid.UUID | None
    kind: str
    status: str
    progress: int
    total: int
    message: str
    cost_usd: float
    created_at: dt.datetime
    finished_at: dt.datetime | None


# --- concetti --------------------------------------------------------------
class ConceptOut(ORM):
    id: uuid.UUID
    slug: str
    name: str
    summary: str
    kind: str
    difficulty: int
    order_index: int | None
    depth: int


class GraphEdgeOut(BaseModel):
    src: uuid.UUID
    dst: uuid.UUID
    confidence: float
    removed_by_cycle_break: bool


class GraphOut(BaseModel):
    concepts: list[ConceptOut]
    edges: list[GraphEdgeOut]
    stats: dict


# --- lezioni ---------------------------------------------------------------
class LessonOut(ORM):
    id: uuid.UUID
    concept_id: uuid.UUID
    title: str
    body_md: str
    citations: list
    groundedness: float | None
    model: str
    version: int
    created_at: dt.datetime


class TutorAsk(BaseModel):
    question: str = Field(min_length=1)
    history: list[dict] = Field(default_factory=list)


class TutorReply(BaseModel):
    answer: str


# --- pratica ---------------------------------------------------------------
class QuestionOut(ORM):
    id: uuid.UUID
    concept_id: uuid.UUID
    kind: str
    prompt: str
    options: list | None
    difficulty: int


class QuestionWithSolution(QuestionOut):
    answer: str
    rubric: str


class AnswerIn(BaseModel):
    student_id: uuid.UUID
    response: str


class AttemptOut(ORM):
    id: uuid.UUID
    question_id: uuid.UUID
    concept_id: uuid.UUID
    score: float
    correct: bool
    feedback: str
    misconceptions: list


# --- chat per materia --------------------------------------------------------
class ChatMessageOut(ORM):
    id: uuid.UUID
    role: str
    content: str
    citations: list
    created_at: dt.datetime


class ChatAsk(BaseModel):
    student_id: uuid.UUID
    message: str = Field(min_length=1)


# --- studente --------------------------------------------------------------
class StudentCreate(BaseModel):
    name: str = "studente"


class StudentOut(ORM):
    id: uuid.UUID
    name: str
