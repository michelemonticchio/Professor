"""Lezioni e domande al professore."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.api.deps import get_llm
from professore.db import get_db
from professore.llm.client import CostLimitExceeded, LLMClient
from professore.llm.recorder import flush_calls
from professore.models import Lesson
from professore.schemas import LessonOut, TutorAsk, TutorReply
from professore.teaching.lesson import ask_tutor, generate_lesson

router = APIRouter(prefix="/lessons", tags=["lezioni"])


@router.post("/concept/{concept_id}", response_model=LessonOut)
def create_lesson(
    concept_id: uuid.UUID,
    regenerate: bool = Query(False, description="Rigenera anche se esiste già"),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> Lesson:
    try:
        lesson = generate_lesson(db, llm, concept_id, regenerate=regenerate)
    except CostLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    finally:
        flush_calls(db, llm)
        db.commit()
    return lesson


@router.get("/{lesson_id}", response_model=LessonOut)
def get_lesson(lesson_id: uuid.UUID, db: Session = Depends(get_db)) -> Lesson:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise HTTPException(404, "Lezione inesistente")
    return lesson


@router.get("/course/{course_id}", response_model=list[LessonOut])
def list_lessons(course_id: uuid.UUID, db: Session = Depends(get_db)) -> list[Lesson]:
    return db.execute(
        select(Lesson).where(Lesson.course_id == course_id).order_by(Lesson.created_at)
    ).scalars().all()


@router.post("/{lesson_id}/ask", response_model=TutorReply)
def ask(
    lesson_id: uuid.UUID,
    payload: TutorAsk,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> TutorReply:
    try:
        answer = ask_tutor(db, llm, lesson_id, payload.question, payload.history)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    finally:
        flush_calls(db, llm)
        db.commit()
    return TutorReply(answer=answer)
