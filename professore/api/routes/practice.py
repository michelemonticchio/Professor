"""Esercitazioni: generazione domande e correzione."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.api.deps import get_llm
from professore.db import get_db
from professore.llm.client import CostLimitExceeded, LLMClient
from professore.llm.recorder import flush_calls
from professore.models import Attempt, Question, Student
from professore.schemas import AnswerIn, AttemptOut, QuestionOut, StudentCreate, StudentOut
from professore.teaching.practice import generate_questions, grade_answer

router = APIRouter(prefix="/practice", tags=["pratica"])


@router.post("/students", response_model=StudentOut, status_code=201)
def create_student(payload: StudentCreate, db: Session = Depends(get_db)) -> Student:
    s = Student(name=payload.name)
    db.add(s)
    db.commit()
    return s


@router.post("/concept/{concept_id}/questions", response_model=list[QuestionOut])
def make_questions(
    concept_id: uuid.UUID,
    n: int = Query(5, ge=1, le=15),
    difficulty_hint: str | None = None,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> list[Question]:
    try:
        qs = generate_questions(db, llm, concept_id, n=n, difficulty_hint=difficulty_hint)
    except CostLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    finally:
        flush_calls(db, llm)
        db.commit()
    return qs


@router.get("/concept/{concept_id}/questions", response_model=list[QuestionOut])
def list_questions(concept_id: uuid.UUID, db: Session = Depends(get_db)) -> list[Question]:
    """Nota: risposta e rubrica non sono nello schema di output — lo studente
    non deve poter leggere la soluzione da una GET."""
    return db.execute(
        select(Question).where(Question.concept_id == concept_id).order_by(Question.created_at)
    ).scalars().all()


@router.post("/questions/{question_id}/answer", response_model=AttemptOut)
def answer(
    question_id: uuid.UUID,
    payload: AnswerIn,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> Attempt:
    if db.get(Student, payload.student_id) is None:
        raise HTTPException(404, "Studente inesistente")
    try:
        attempt = grade_answer(db, llm, question_id, payload.student_id, payload.response)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    finally:
        flush_calls(db, llm)
        db.commit()
    return attempt
