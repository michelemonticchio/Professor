"""Pipeline completa da riga di comando: cartella -> corso pronto.

    python -m scripts.ingest --path /data/AnalisiMatematica --course "Analisi 1"
    python -m scripts.ingest --path /data/Reti --course "Reti" --skip-graph
"""
from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path

from professore.config import get_settings
from professore.db import session_scope
from professore.ingestion.pipeline import ingest_course
from professore.knowledge.extractor import build_knowledge_graph
from professore.llm.client import LLMClient
from professore.llm.recorder import flush_calls
from professore.models import Concept, Course

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s | %(message)s")


def main() -> None:
    ap = argparse.ArgumentParser(description="Ingerisce una cartella di materiale e costruisce il corso")
    ap.add_argument("--path", required=True, help="Cartella radice del materiale")
    ap.add_argument("--course", required=True, help="Nome del corso")
    ap.add_argument("--skip-graph", action="store_true", help="Solo ingestione, niente estrazione concetti")
    ap.add_argument("--budget", type=float, default=None, help="Tetto di spesa in USD per questa esecuzione")
    args = ap.parse_args()

    root = Path(args.path).expanduser()
    if not root.is_dir():
        raise SystemExit(f"Cartella inesistente: {root}")

    settings = get_settings()
    t0 = time.perf_counter()

    with session_scope() as db:
        course = Course(name=args.course, source_path=str(root.resolve()))
        db.add(course)
        db.flush()
        course_id = course.id
        print(f"Corso creato: {course_id}")

        print("\n[1/2] Ingestione del materiale...")
        stats = ingest_course(db, course_id)
        for k, v in stats.items():
            print(f"   {k:>10}: {v}")

    if args.skip_graph:
        print(f"\nFatto in {time.perf_counter() - t0:.1f}s (grafo saltato).")
        return

    client = LLMClient(budget_usd=args.budget or settings.max_job_cost_usd)
    with session_scope() as db:
        print("\n[2/2] Estrazione concetti e prerequisiti...")
        try:
            gstats = build_knowledge_graph(db, course_id, client)
            for k, v in gstats.items():
                print(f"   {k:>14}: {v}")
        finally:
            spent = flush_calls(db, client)
            print(f"\n   Costo LLM: ${spent:.4f}")

    with session_scope() as db:
        first = db.query(Concept).filter(
            Concept.course_id == course_id, Concept.order_index.isnot(None)
        ).order_by(Concept.order_index).limit(12).all()
        print("\nPrime lezioni in programma:")
        for c in first:
            print(f"   {c.order_index + 1:>3}. [d{c.difficulty}] {c.name}")

    print(f"\nCorso pronto in {time.perf_counter() - t0:.1f}s — id {course_id}")


if __name__ == "__main__":
    main()
