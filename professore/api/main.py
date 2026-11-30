"""Applicazione FastAPI."""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from professore.api.routes import areas, chat, courses, lessons, practice, progress
from professore.db import engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
)

app = FastAPI(
    title="Professore",
    version="0.1.0",
    description=(
        "Tutor che impara da una cartella di materiale didattico: la analizza, "
        "ne estrae un grafo di concetti con i prerequisiti, e ne deriva lezioni "
        "dettagliate con citazioni verificabili."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # dev; in produzione va ristretto
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(areas.router)
app.include_router(courses.router)
app.include_router(chat.router)
app.include_router(lessons.router)
app.include_router(practice.router)
app.include_router(progress.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok}
