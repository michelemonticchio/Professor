"""Progressi dello studente e costi del sistema."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from professore.db import get_db
from professore.models import Concept, LLMCall, Mastery
from professore.student.bkt import next_activities

router = APIRouter(prefix="/progress", tags=["progressi"])


@router.get("/{student_id}/course/{course_id}")
def get_progress(student_id: uuid.UUID, course_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    plan = next_activities(db, student_id, course_id)
    rows = db.execute(
        select(Concept.slug, Concept.name, Concept.order_index, Mastery.p_known,
               Mastery.n_attempts, Mastery.n_correct, Mastery.next_review)
        .join(Mastery, Mastery.concept_id == Concept.id)
        .where(Mastery.student_id == student_id, Concept.course_id == course_id)
        .order_by(Concept.order_index)
    ).all()
    plan["detail"] = [
        {"slug": r[0], "name": r[1], "order_index": r[2], "p_known": round(r[3], 3),
         "attempts": r[4], "correct": r[5],
         "next_review": r[6].isoformat() if r[6] else None}
        for r in rows
    ]
    return plan


@router.get("/costs")
def costs(db: Session = Depends(get_db)) -> dict:
    """Spesa aggregata per scopo. Utile per capire dove finiscono i soldi
    prima che lo faccia la fattura."""
    rows = db.execute(
        select(
            LLMCall.purpose,
            LLMCall.model,
            func.count().label("calls"),
            func.sum(LLMCall.input_tokens),
            func.sum(LLMCall.output_tokens),
            func.sum(LLMCall.cache_read_tokens),
            func.sum(LLMCall.cost_usd),
        ).group_by(LLMCall.purpose, LLMCall.model).order_by(func.sum(LLMCall.cost_usd).desc())
    ).all()
    total = sum(float(r[6] or 0) for r in rows)
    return {
        "total_usd": round(total, 4),
        "by_purpose": [
            {"purpose": r[0], "model": r[1], "calls": r[2], "input_tokens": int(r[3] or 0),
             "output_tokens": int(r[4] or 0), "cache_read_tokens": int(r[5] or 0),
             "cost_usd": round(float(r[6] or 0), 4)}
            for r in rows
        ],
    }
