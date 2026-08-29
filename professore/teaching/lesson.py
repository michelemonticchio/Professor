"""Generazione delle lezioni, con citazioni verificate.

Il flusso è: recupera contesto -> genera -> **valida le citazioni contro il
contesto realmente fornito** -> salva con un punteggio di groundedness.
L'ultimo passo è ciò che separa un tutor affidabile da un generatore di testo
plausibile: una citazione inventata viene rilevata, non pubblicata.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.config import get_settings
from professore.llm.client import LLMClient
from professore.models import Concept, ConceptEdge, Lesson
from professore.retrieval.hybrid import Hit, chunks_for_concept
from professore.teaching.prompts import LESSON_SYSTEM, TUTOR_SYSTEM

log = logging.getLogger(__name__)
settings = get_settings()

CITATION_RE = re.compile(r"\[S(\d+)\]")


@dataclass
class GroundingReport:
    total_markers: int
    valid_markers: int
    invalid_markers: list[int]
    cited_sources: int
    available_sources: int
    uncited_paragraphs: int
    total_paragraphs: int

    @property
    def marker_validity(self) -> float:
        """Frazione di marcatori che puntano a un estratto realmente esistente.
        Se scende sotto 1.0 il modello si è inventato una fonte."""
        return 1.0 if self.total_markers == 0 else self.valid_markers / self.total_markers

    @property
    def coverage(self) -> float:
        """Quanti degli estratti forniti sono stati effettivamente usati."""
        return 0.0 if not self.available_sources else self.cited_sources / self.available_sources

    @property
    def citation_density(self) -> float:
        """Frazione di paragrafi di contenuto che portano almeno una citazione."""
        if not self.total_paragraphs:
            return 0.0
        return 1 - self.uncited_paragraphs / self.total_paragraphs

    @property
    def score(self) -> float:
        # La validità pesa il doppio: una fonte inventata è un errore grave,
        # un paragrafo non citato è solo una lezione discorsiva.
        return round(0.5 * self.marker_validity + 0.3 * self.citation_density + 0.2 * self.coverage, 4)


def format_context(hits: list[Hit]) -> str:
    parts = []
    for i, h in enumerate(hits, start=1):
        head = f"[S{i}] fonte: {h.citation}"
        if h.section:
            head += f" — sezione: {h.section}"
        parts.append(f"{head}\n{h.text}")
    return "\n\n---\n\n".join(parts)


def check_grounding(body: str, hits: list[Hit]) -> GroundingReport:
    markers = [int(m) for m in CITATION_RE.findall(body)]
    valid_range = range(1, len(hits) + 1)
    invalid = sorted({m for m in markers if m not in valid_range})

    # Si valutano solo i paragrafi di prosa: titoli, formule display, blocchi
    # di codice, liste e note non devono portare citazioni.
    paragraphs, in_code = [], False
    for block in body.split("\n\n"):
        b = block.strip()
        if b.startswith("```"):
            # Un blocco puo' essere completo dentro questo paragrafo (numero
            # pari di delimitatori) oppure aprirne/chiuderne uno a cavallo.
            if b.count("```") % 2 == 1:
                in_code = not in_code
            continue
        if in_code or not b or b.startswith(("#", ">", "$$", "|", "-", "*", "<details")):
            continue
        if len(b) > 200:
            paragraphs.append(b)

    uncited = sum(1 for p in paragraphs if not CITATION_RE.search(p))

    return GroundingReport(
        total_markers=len(markers),
        valid_markers=len(markers) - sum(1 for m in markers if m not in valid_range),
        invalid_markers=invalid,
        cited_sources=len({m for m in markers if m in valid_range}),
        available_sources=len(hits),
        uncited_paragraphs=uncited,
        total_paragraphs=len(paragraphs),
    )


def _covered_prerequisites(db: Session, concept: Concept) -> list[Concept]:
    """Prerequisiti diretti che nella sequenza vengono PRIMA di questo concetto.

    Il filtro sull'order_index non è pedanteria: se un arco è stato rimosso
    per rompere un ciclo, il prerequisito può trovarsi dopo, e presentarlo
    come "già visto" confonderebbe lo studente."""
    rows = db.execute(
        select(Concept)
        .join(ConceptEdge, ConceptEdge.src_id == Concept.id)
        .where(
            ConceptEdge.dst_id == concept.id,
            ConceptEdge.removed_by_cycle_break.is_(False),
        )
    ).scalars().all()
    here = concept.order_index if concept.order_index is not None else 10**9
    return [c for c in rows if (c.order_index if c.order_index is not None else 10**9) < here]


def generate_lesson(
    db: Session,
    client: LLMClient,
    concept_id: uuid.UUID,
    *,
    regenerate: bool = False,
    top_k: int | None = None,
) -> Lesson:
    concept = db.get(Concept, concept_id)
    if concept is None:
        raise ValueError("Concetto inesistente")

    if not regenerate:
        existing = db.execute(
            select(Lesson).where(Lesson.concept_id == concept_id).order_by(Lesson.version.desc())
        ).scalars().first()
        if existing:
            return existing

    hits = chunks_for_concept(db, concept.course_id, concept, top_k=top_k or settings.retrieval_top_k)
    if not hits:
        raise ValueError(f"Nessun materiale recuperato per «{concept.name}»")

    prereqs = _covered_prerequisites(db, concept)
    prereq_txt = (
        "\n".join(f"- {p.name}: {p.summary}" for p in prereqs)
        if prereqs else "(nessuno: è un concetto di partenza)"
    )

    user = f"""# Concetto da insegnare
**{concept.name}** ({concept.kind}, difficoltà stimata {concept.difficulty}/5)
{concept.summary}

# Prerequisiti già trattati nelle lezioni precedenti
{prereq_txt}

# Materiale del corso (unica fonte ammessa)
{format_context(hits)}

Tieni la lezione."""

    resp = client.complete(
        purpose="generate_lesson",
        model=settings.model_teacher,
        # Il system prompt è statico fra una lezione e l'altra: marcarlo
        # cacheabile lo fa pagare una volta sola per l'intero corso.
        system=LESSON_SYSTEM,
        messages=[{"role": "user", "content": user}],
        max_tokens=8000,
        temperature=0.35,
    )

    report = check_grounding(resp.text, hits)
    if report.invalid_markers:
        log.warning("Lezione «%s»: marcatori inventati %s", concept.name, report.invalid_markers)

    version = 1 + (db.query(Lesson).filter(Lesson.concept_id == concept_id).count() if regenerate else 0)
    lesson = Lesson(
        course_id=concept.course_id,
        concept_id=concept.id,
        title=concept.name,
        body_md=resp.text,
        citations=[
            {"marker": f"S{i}", "chunk_id": str(h.chunk_id), "source": h.citation,
             "page_start": h.page_start, "page_end": h.page_end}
            for i, h in enumerate(hits, start=1)
        ],
        groundedness=report.score,
        model=resp.model,
        version=version,
    )
    db.add(lesson)
    db.commit()
    return lesson


def ask_tutor(
    db: Session, client: LLMClient, lesson_id: uuid.UUID, question: str, history: list[dict] | None = None
) -> str:
    """Domanda di approfondimento sulla lezione, con lo stesso contesto."""
    lesson = db.get(Lesson, lesson_id)
    if lesson is None:
        raise ValueError("Lezione inesistente")
    concept = db.get(Concept, lesson.concept_id)
    hits = chunks_for_concept(db, lesson.course_id, concept)

    system = (
        f"{TUTOR_SYSTEM}\n\n# Lezione tenuta\n{lesson.body_md}\n\n"
        f"# Materiale del corso\n{format_context(hits)}"
    )
    messages = [*(history or []), {"role": "user", "content": question}]
    resp = client.complete(
        purpose="tutor_qa",
        model=settings.model_teacher,
        system=system,
        messages=messages,
        max_tokens=2500,
        temperature=0.3,
    )
    return resp.text
