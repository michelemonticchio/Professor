"""Generazione esercizi e correzione delle risposte."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.config import get_settings
from professore.llm.client import LLMClient
from professore.models import Attempt, Concept, Lesson, Question
from professore.retrieval.hybrid import chunks_for_concept
from professore.student.bkt import register_attempt
from professore.teaching.lesson import format_context
from professore.teaching.prompts import GRADING_SYSTEM, PRACTICE_SYSTEM

log = logging.getLogger(__name__)
settings = get_settings()

VALID_KINDS = {"scelta_multipla", "vero_falso", "aperta", "esercizio"}


def generate_questions(
    db: Session, client: LLMClient, concept_id: uuid.UUID, n: int = 5, difficulty_hint: str | None = None
) -> list[Question]:
    concept = db.get(Concept, concept_id)
    if concept is None:
        raise ValueError("Concetto inesistente")

    lesson = db.execute(
        select(Lesson).where(Lesson.concept_id == concept_id).order_by(Lesson.version.desc())
    ).scalars().first()
    hits = chunks_for_concept(db, concept.course_id, concept)

    user = f"""# Concetto
**{concept.name}** — {concept.summary}

# Lezione tenuta allo studente
{lesson.body_md if lesson else "(nessuna lezione ancora)"}

# Materiale del corso
{format_context(hits)}

Genera {n} domande.{f' Taratura richiesta: {difficulty_hint}.' if difficulty_hint else ''}"""

    data, _ = client.complete_json(
        purpose="generate_questions",
        model=settings.model_teacher,
        system=PRACTICE_SYSTEM,
        messages=[{"role": "user", "content": user}],
        schema_hint="[",
        max_tokens=4000,
        temperature=0.5,
    )

    out: list[Question] = []
    for item in (data if isinstance(data, list) else [])[:n]:
        kind = item.get("kind", "aperta")
        if kind not in VALID_KINDS:
            kind = "aperta"
        prompt = (item.get("prompt") or "").strip()
        if not prompt:
            continue
        options = item.get("options") if kind == "scelta_multipla" else None
        if kind == "scelta_multipla" and (not isinstance(options, list) or len(options) < 2):
            continue        # scarto invece di salvare una MCQ malformata

        source_idx = [i for i in (item.get("source") or []) if isinstance(i, int) and 1 <= i <= len(hits)]
        q = Question(
            course_id=concept.course_id,
            concept_id=concept.id,
            lesson_id=lesson.id if lesson else None,
            kind=kind,
            prompt=prompt,
            options=options,
            answer=str(item.get("answer", "")),
            rubric=(item.get("rubric") or "").strip(),
            difficulty=max(1, min(5, int(item.get("difficulty", 3) or 3))),
            source_chunk_ids=[str(hits[i - 1].chunk_id) for i in source_idx],
        )
        db.add(q)
        out.append(q)
    db.commit()
    return out


def grade_answer(
    db: Session, client: LLMClient, question_id: uuid.UUID, student_id: uuid.UUID, response: str
) -> Attempt:
    question = db.get(Question, question_id)
    if question is None:
        raise ValueError("Domanda inesistente")
    concept = db.get(Concept, question.concept_id)

    # Le chiuse si correggono in locale: chiedere a un LLM se "B" == "B"
    # è spreco di soldi e di latenza.
    if question.kind in {"scelta_multipla", "vero_falso"}:
        score = 1.0 if _normalize(response) == _normalize(question.answer) else 0.0
        feedback = (
            "Corretto." if score
            else f"Non ci siamo. La risposta attesa era: {question.answer}.\n\n{question.rubric}"
        )
        attempt = Attempt(
            student_id=student_id, question_id=question.id, concept_id=question.concept_id,
            response=response, score=score, correct=bool(score), feedback=feedback,
        )
    else:
        user = f"""# Concetto
{concept.name} — {concept.summary}

# Domanda
{question.prompt}

# Risposta attesa / soluzione
{question.answer}

# Rubrica
{question.rubric}

# Risposta dello studente
{response}"""
        data, _ = client.complete_json(
            purpose="grade_answer",
            model=settings.model_cheap,
            system=GRADING_SYSTEM,
            messages=[{"role": "user", "content": user}],
            schema_hint="{",
            max_tokens=1200,
            temperature=0.0,
        )
        score = max(0.0, min(1.0, float(data.get("score", 0))))
        attempt = Attempt(
            student_id=student_id, question_id=question.id, concept_id=question.concept_id,
            response=response, score=score,
            correct=bool(data.get("correct", score >= 0.6)),
            feedback=(data.get("feedback") or "").strip(),
            misconceptions=data.get("misconceptions") or [],
        )

    db.add(attempt)
    db.flush()
    register_attempt(db, student_id, question.concept_id, attempt.score,
                     difficulty=question.difficulty, kind=question.kind)
    db.commit()
    return attempt


def _normalize(s: str) -> str:
    return (s or "").strip().lower().rstrip(".)")
