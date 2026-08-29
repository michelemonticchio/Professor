"""Orchestrazione dell'ingestione: cartella -> documenti -> chunk -> embedding.

Idempotente: rilanciarla sulla stessa cartella non duplica nulla e riprende
solo i file nuovi (chiave: hash del contenuto).

Due passaggi preliminari prima dell'ingestione vera:

1. **Adapter.** Si chiede al registry se qualcuno riconosce la cartella. Se sì,
   si ottengono titoli e descrizioni scritti dal docente — materiale migliore
   di qualunque inferenza sul PDF.
2. **Boilerplate.** Se ci sono abbastanza pagine HTML, se ne deduce il template
   ricorrente e lo si rimuove. Senza, un export di un sito di corso riempie il
   grafo dei concetti con le voci del menu di navigazione.
"""
from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from professore import lang as langmod
from professore.config import get_settings
from professore.ingestion import formulas, parsers
from professore.ingestion.adapters import detect_source
from professore.ingestion.chunker import chunk_pages
from professore.ingestion.noise import BoilerplateFilter
from professore.ingestion.parsers import ParsedDoc, ParseOptions
from professore.ingestion.walker import FoundFile, walk
from professore.knowledge.embeddings import embed_passages
from professore.models import Chunk, Course, Document, Job

log = logging.getLogger(__name__)

EMBED_BATCH = 64
HTML_EXTS = {".html", ".htm"}


def ingest_course(db: Session, course_id: uuid.UUID, job_id: uuid.UUID | None = None) -> dict:
    course = db.get(Course, course_id)
    if course is None:
        raise ValueError(f"Corso {course_id} inesistente")

    job = db.get(Job, job_id) if job_id else None
    root = Path(course.source_path)
    files = walk(root)

    if job:
        job.status = "running"
        job.total = len(files)
        job.message = f"{len(files)} file da elaborare"
        db.commit()

    course.status = "ingesting"
    db.commit()

    opts = _parse_options(course.language)
    source_meta = detect_source(root)
    boilerplate, html_cache = _prepare_boilerplate(files, opts)
    text_config = langmod.pg_text_config(course.language)

    existing = {
        h for (h,) in db.execute(
            select(Document.sha256).where(Document.course_id == course_id)
        )
    }

    stats = {
        "files": len(files), "new": 0, "skipped": 0, "failed": 0, "empty": 0,
        "chunks": 0, "pages": 0, "ocr": 0,
        "adapter": source_meta.adapter or "nessuno",
        "with_metadata": 0,
        "boilerplate_lines": len(boilerplate.lines),
        "language": langmod.normalize(course.language),
        "text_config": text_config,
        "formula_recognition": opts.recognizer.name if opts.recognizer else "off",
    }

    for i, found in enumerate(files, start=1):
        if found.sha256 in existing:
            stats["skipped"] += 1
        else:
            try:
                outcome = _ingest_file(
                    db, course_id, found, source_meta, boilerplate, html_cache,
                    opts, text_config,
                )
                stats[outcome] += 1
                if outcome == "new" and not source_meta.for_path(found.rel_path).is_empty():
                    stats["with_metadata"] += 1
            except parsers.UnsupportedFormat:
                stats["skipped"] += 1
            except Exception as exc:
                log.exception("Ingestione fallita per %s", found.rel_path)
                db.rollback()
                db.add(Document(
                    course_id=course_id, rel_path=found.rel_path, filename=found.path.name,
                    display_name=found.clean_name, ext=found.ext, sha256=found.sha256,
                    size_bytes=found.size_bytes, status="failed", error=str(exc)[:2000],
                ))
                db.commit()
                stats["failed"] += 1
        if job:
            job.progress = i
            job.message = f"{i}/{len(files)} — {found.rel_path[:80]}"
            db.commit()

    ok_docs = db.execute(
        select(Document).where(Document.course_id == course_id, Document.status == "ok")
    ).scalars().all()
    stats["pages"] = sum(d.n_pages for d in ok_docs)
    stats["ocr"] = sum(1 for d in ok_docs if d.used_ocr)
    stats["chunks"] = db.query(Chunk).filter(Chunk.course_id == course_id).count()

    if source_meta.course_description and not (course.stats or {}).get("source_description"):
        course.stats = {**(course.stats or {}), "source_description": source_meta.course_description}

    course.stats = {**(course.stats or {}), "ingestion": stats}
    course.status = "ingested"
    db.commit()
    log.info("Ingestione completata: %s", stats)
    return stats


# --------------------------------------------------------------------------
def _parse_options(language: str | None) -> ParseOptions:
    s = get_settings()
    return ParseOptions(
        # La lingua esplicita in .env vince; altrimenti la si deriva dal corso.
        ocr_lang=s.ocr_lang or langmod.ocr_lang(language),
        recognizer=formulas.get_recognizer(s.formula_recognition, s.formula_device),
        formula_threshold=s.formula_density_threshold,
        formula_max_pages=s.formula_max_pages_per_doc,
    )


def _prepare_boilerplate(
    files: list[FoundFile], opts: ParseOptions
) -> tuple[BoilerplateFilter, dict[str, ParsedDoc]]:
    """Pre-pass sulle sole pagine HTML per dedurne il template.

    Le pagine vengono parsate una volta sola e tenute in memoria: sono testo,
    e anche un sito da centinaia di pagine sta in pochi MB.
    """
    html_files = [f for f in files if f.ext in HTML_EXTS]
    if len(html_files) < BoilerplateFilter.min_pages:
        return BoilerplateFilter(), {}

    cache: dict[str, ParsedDoc] = {}
    for f in html_files:
        try:
            cache[f.rel_path] = parsers.parse(f.path, opts)
        except Exception as exc:
            log.warning("Parsing HTML fallito per %s: %s", f.rel_path, exc)

    corpus = ["\n".join(p.text for p in doc.pages) for doc in cache.values()]
    bf = BoilerplateFilter.from_corpus(corpus)
    if bf.active:
        log.info(
            "Boilerplate: %d righe ricorrenti su %d pagine HTML",
            len(bf.lines), len(corpus),
        )
    return bf, cache


def _ingest_file(
    db: Session,
    course_id: uuid.UUID,
    found: FoundFile,
    source_meta,
    boilerplate: BoilerplateFilter,
    html_cache: dict[str, ParsedDoc],
    opts: ParseOptions,
    text_config: str,
) -> str:
    """Ritorna la chiave di stat da incrementare: 'new' oppure 'empty'."""
    parsed = html_cache.get(found.rel_path) or parsers.parse(found.path, opts)

    if found.ext in HTML_EXTS and boilerplate.active:
        for page in parsed.pages:
            page.text = boilerplate.remove(page.text)
        if boilerplate.is_empty_after_strip("\n".join(p.text for p in parsed.pages)):
            # Pagina di sola navigazione: non vale nemmeno una riga in tabella.
            return "empty"

    meta = source_meta.for_path(found.rel_path)
    doc = Document(
        course_id=course_id,
        rel_path=found.rel_path,
        filename=found.path.name,
        display_name=meta.title or found.clean_name,
        description=meta.description,
        kind=meta.kind,
        ext=found.ext,
        sha256=found.sha256,
        size_bytes=found.size_bytes,
        n_pages=parsed.n_pages,
        used_ocr=parsed.used_ocr,
        status="ok" if parsed.total_chars > 0 else "empty",
    )
    db.add(doc)
    db.flush()

    if parsed.total_chars == 0:
        db.commit()
        return "empty"

    text_chunks = chunk_pages(parsed.pages)
    for start in range(0, len(text_chunks), EMBED_BATCH):
        batch = text_chunks[start:start + EMBED_BATCH]
        vectors = embed_passages([c.text for c in batch])
        for tc, vec in zip(batch, vectors, strict=True):
            db.add(Chunk(
                course_id=course_id, document_id=doc.id, ord=tc.ord, text=tc.text,
                section=tc.section, page_start=tc.page_start, page_end=tc.page_end,
                n_tokens=tc.n_tokens, embedding=vec.tolist(),
                # Indicizzazione full-text nella lingua del corso: farlo qui
                # e non in una colonna generata e' cio' che permette a corsi
                # in lingue diverse di convivere nello stesso database.
                tsv=func.to_tsvector(text_config, tc.text),
            ))
    db.commit()
    return "new"
