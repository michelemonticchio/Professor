"""Corsi, ingestione, costruzione del grafo."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.config import get_settings
from professore.db import get_db, session_scope
from professore.ingestion.pipeline import ingest_course
from professore.knowledge.extractor import build_knowledge_graph
from professore.llm.client import LLMClient
from professore.llm.recorder import flush_calls
from professore.models import Concept, ConceptEdge, Course, Job
from professore.schemas import ConceptOut, CourseCreate, CourseOut, CourseUpdate, GraphEdgeOut, GraphOut, JobOut

log = logging.getLogger(__name__)
router = APIRouter(prefix="/courses", tags=["corsi"])


@router.post("", response_model=CourseOut, status_code=201)
def create_course(payload: CourseCreate, db: Session = Depends(get_db)) -> Course:
    root = Path(payload.source_path).expanduser()
    if not root.is_dir():
        raise HTTPException(400, f"Cartella non trovata nel container: {payload.source_path}")
    course = Course(
        name=payload.name, source_path=str(root.resolve()), language=payload.language,
        area_id=payload.area_id,
    )
    db.add(course)
    db.commit()
    return course


@router.get("", response_model=list[CourseOut])
def list_courses(db: Session = Depends(get_db)) -> list[Course]:
    return db.execute(select(Course).order_by(Course.created_at.desc())).scalars().all()


@router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: uuid.UUID, db: Session = Depends(get_db)) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "Corso inesistente")
    return course


@router.patch("/{course_id}", response_model=CourseOut)
def update_course(course_id: uuid.UUID, payload: CourseUpdate, db: Session = Depends(get_db)) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "Corso inesistente")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        course.name = data["name"]
    if "area_id" in data:
        course.area_id = data["area_id"]
    db.commit()
    return course


# --------------------------------------------------------------------------
# Job lunghi
#
# BackgroundTasks basta finché gira un'istanza sola: lo stato del job vive in
# DB, non in memoria, quindi passare a RQ/Celery significa cambiare solo la
# riga che schedula, non il modello dati.
# --------------------------------------------------------------------------
@router.post("/{course_id}/ingest", response_model=JobOut, status_code=202)
def start_ingestion(course_id: uuid.UUID, bg: BackgroundTasks, db: Session = Depends(get_db)) -> Job:
    if db.get(Course, course_id) is None:
        raise HTTPException(404, "Corso inesistente")
    job = Job(course_id=course_id, kind="ingest", status="pending")
    db.add(job)
    db.commit()
    bg.add_task(_run_ingestion, course_id, job.id)
    return job


def _run_ingestion(course_id: uuid.UUID, job_id: uuid.UUID) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        try:
            stats = ingest_course(db, course_id, job_id=job_id)
            job.status, job.message = "completed", str(stats)
        except Exception as exc:
            log.exception("Job di ingestione fallito")
            job.status, job.message = "failed", str(exc)[:2000]
        finally:
            import datetime as dt

            from professore.models import Job as J
            db.get(J, job_id).finished_at = dt.datetime.now(dt.UTC)


@router.post("/{course_id}/build-graph", response_model=JobOut, status_code=202)
def start_graph(course_id: uuid.UUID, bg: BackgroundTasks, db: Session = Depends(get_db)) -> Job:
    if db.get(Course, course_id) is None:
        raise HTTPException(404, "Corso inesistente")
    job = Job(course_id=course_id, kind="build_graph", status="pending")
    db.add(job)
    db.commit()
    bg.add_task(_run_graph, course_id, job.id)
    return job


def _run_graph(course_id: uuid.UUID, job_id: uuid.UUID) -> None:
    import datetime as dt

    client = LLMClient(budget_usd=get_settings().max_job_cost_usd)
    with session_scope() as db:
        job = db.get(Job, job_id)
        try:
            stats = build_knowledge_graph(db, course_id, client, job_id=job_id)
            job.status, job.message = "completed", str(stats)
        except Exception as exc:
            log.exception("Job di costruzione grafo fallito")
            job.status, job.message = "failed", str(exc)[:2000]
        finally:
            flush_calls(db, client, job_id)
            db.get(Job, job_id).finished_at = dt.datetime.now(dt.UTC)


@router.get("/{course_id}/jobs", response_model=list[JobOut])
def list_jobs(course_id: uuid.UUID, db: Session = Depends(get_db)) -> list[Job]:
    return db.execute(
        select(Job).where(Job.course_id == course_id).order_by(Job.created_at.desc())
    ).scalars().all()


# --------------------------------------------------------------------------
@router.get("/{course_id}/graph", response_model=GraphOut)
def get_graph(course_id: uuid.UUID, db: Session = Depends(get_db)) -> GraphOut:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "Corso inesistente")
    concepts = db.execute(
        select(Concept).where(Concept.course_id == course_id)
        .order_by(Concept.order_index.nulls_last())
    ).scalars().all()
    edges = db.execute(select(ConceptEdge).where(ConceptEdge.course_id == course_id)).scalars().all()
    return GraphOut(
        concepts=[ConceptOut.model_validate(c) for c in concepts],
        edges=[GraphEdgeOut(src=e.src_id, dst=e.dst_id, confidence=e.confidence,
                            removed_by_cycle_break=e.removed_by_cycle_break) for e in edges],
        stats=(course.stats or {}).get("graph", {}),
    )


@router.get("/{course_id}/syllabus", response_model=list[ConceptOut])
def get_syllabus(course_id: uuid.UUID, db: Session = Depends(get_db)) -> list[Concept]:
    """La sequenza delle lezioni, nell'ordine prodotto dal topological sort."""
    return db.execute(
        select(Concept).where(Concept.course_id == course_id, Concept.order_index.isnot(None))
        .order_by(Concept.order_index)
    ).scalars().all()
