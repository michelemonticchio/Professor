"""Modello dello studente: Bayesian Knowledge Tracing + scheduling di ripasso.

BKT (Corbett & Anderson, 1995) è un HMM a due stati per concetto: lo studente
"sa" o "non sa", lo stato non è osservabile, si osserva solo la correttezza
delle risposte. Quattro parametri:

  p_init   P(sa già prima di iniziare)
  p_learn  P(transizione non-sa -> sa dopo un'occasione di apprendimento)
  p_slip   P(sbaglia pur sapendo)          — distrazione, calcolo sbagliato
  p_guess  P(indovina senza sapere)        — su 4 opzioni vale circa 0.25

Perché non basta la percentuale di risposte corrette: la media non distingue
"3 su 4 all'inizio, poi sempre giusto" da "sempre giusto, poi 3 sbagliate",
non tiene conto del fatto che una risposta a scelta multipla è indovinabile,
e non dà una probabilità con cui decidere se andare avanti. BKT sì, ed è
abbastanza semplice da restare interpretabile.

Modulo puro tranne le due funzioni finali di persistenza: gli aggiornamenti
sono testabili senza database.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.models import Concept, ConceptEdge, Mastery

MASTERY_THRESHOLD = 0.90     # oltre questa P(sa), il concetto è considerato acquisito
PREREQ_THRESHOLD = 0.70      # sotto questa, un prerequisito blocca ciò che dipende da esso


@dataclass(frozen=True)
class BKTParams:
    p_init: float = 0.15
    p_learn: float = 0.18
    p_slip: float = 0.10
    p_guess: float = 0.22


def guess_rate(kind: str, difficulty: int) -> float:
    """Probabilità di azzeccare senza sapere, per tipo di domanda.

    Ignorarla è l'errore classico: senza questa correzione una raffica di
    vero/falso indovinati porta la padronanza stimata quasi a 1."""
    base = {"scelta_multipla": 0.25, "vero_falso": 0.5, "aperta": 0.08, "esercizio": 0.05}.get(kind, 0.15)
    # Più la domanda è difficile, meno è plausibile azzeccarla per caso.
    return round(base * (1.0 - 0.08 * (difficulty - 3)), 4)


def bkt_update(p_known: float, correct: bool, params: BKTParams = BKTParams()) -> float:
    """Un passo di BKT: posterior dopo l'osservazione, poi transizione.

    Passo 1 — Bayes su ciò che si è osservato:
        P(sa | giusto)     = p(1-slip) / [p(1-slip) + (1-p)guess]
        P(sa | sbagliato)  = p·slip    / [p·slip    + (1-p)(1-guess)]
    Passo 2 — l'occasione di esercizio può aver insegnato qualcosa:
        P'(sa) = P(sa|obs) + (1 - P(sa|obs))·p_learn
    """
    p = min(max(p_known, 1e-6), 1 - 1e-6)
    if correct:
        num = p * (1 - params.p_slip)
        den = num + (1 - p) * params.p_guess
    else:
        num = p * params.p_slip
        den = num + (1 - p) * (1 - params.p_guess)
    posterior = num / den if den > 0 else p
    return min(1.0, posterior + (1 - posterior) * params.p_learn)


def sm2_schedule(interval_days: float, ease: float, score: float) -> tuple[float, float]:
    """Intervallo di ripasso, variante semplificata di SM-2.

    `score` in 0..1 al posto della qualità 0-5 dell'originale. Sotto la
    sufficienza l'intervallo si azzera: il concetto torna in coda a breve.
    """
    quality = score * 5
    ease = max(1.3, ease + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
    if score < 0.6:
        return 0.5, ease
    if interval_days <= 0:
        return 1.0, ease
    if interval_days < 2:
        return 6.0, ease
    return round(interval_days * ease, 2), ease


# --------------------------------------------------------------------------
# Persistenza
# --------------------------------------------------------------------------
def register_attempt(
    db: Session, student_id: uuid.UUID, concept_id: uuid.UUID, score: float,
    difficulty: int = 3, kind: str = "aperta",
) -> Mastery:
    m = db.execute(
        select(Mastery).where(Mastery.student_id == student_id, Mastery.concept_id == concept_id)
    ).scalars().first()
    if m is None:
        m = Mastery(student_id=student_id, concept_id=concept_id, p_known=BKTParams().p_init)
        db.add(m)
        db.flush()

    correct = score >= 0.6
    params = BKTParams(p_guess=guess_rate(kind, difficulty))
    m.p_known = round(bkt_update(m.p_known, correct, params), 4)
    m.n_attempts += 1
    m.n_correct += int(correct)

    m.interval_days, m.ease = sm2_schedule(m.interval_days, m.ease, score)
    now = dt.datetime.now(dt.UTC)
    m.last_seen = now
    m.next_review = now + dt.timedelta(days=m.interval_days)
    db.flush()
    return m


def mastery_map(db: Session, student_id: uuid.UUID, course_id: uuid.UUID) -> dict[uuid.UUID, float]:
    rows = db.execute(
        select(Mastery.concept_id, Mastery.p_known)
        .join(Concept, Concept.id == Mastery.concept_id)
        .where(Mastery.student_id == student_id, Concept.course_id == course_id)
    ).all()
    return {cid: p for cid, p in rows}


def next_activities(
    db: Session, student_id: uuid.UUID, course_id: uuid.UUID, limit: int = 5
) -> dict:
    """Cosa proporre adesso.

    Due code, con priorità ai ripassi scaduti: se si lascia decadere ciò che
    è già stato studiato, andare avanti serve a poco.
    """
    now = dt.datetime.now(dt.UTC)
    known = mastery_map(db, student_id, course_id)

    concepts = db.execute(
        select(Concept).where(Concept.course_id == course_id).order_by(Concept.order_index)
    ).scalars().all()

    due = db.execute(
        select(Mastery).join(Concept, Concept.id == Mastery.concept_id).where(
            Mastery.student_id == student_id,
            Concept.course_id == course_id,
            Mastery.next_review.isnot(None),
            Mastery.next_review <= now,
        ).order_by(Mastery.next_review)
    ).scalars().all()

    prereqs: dict[uuid.UUID, list[uuid.UUID]] = {}
    for src, dst in db.execute(
        select(ConceptEdge.src_id, ConceptEdge.dst_id).where(
            ConceptEdge.course_id == course_id,
            ConceptEdge.removed_by_cycle_break.is_(False),
        )
    ).all():
        prereqs.setdefault(dst, []).append(src)

    up_next, blocked = [], []
    for c in concepts:
        if known.get(c.id, 0.0) >= MASTERY_THRESHOLD:
            continue
        missing = [p for p in prereqs.get(c.id, []) if known.get(p, 0.0) < PREREQ_THRESHOLD]
        (blocked if missing else up_next).append(
            {"concept_id": str(c.id), "slug": c.slug, "name": c.name,
             "order_index": c.order_index, "p_known": round(known.get(c.id, 0.0), 3),
             "missing_prerequisites": [str(p) for p in missing]}
        )
        if len(up_next) >= limit and len(blocked) >= limit:
            break

    return {
        "review": [
            {"concept_id": str(m.concept_id), "p_known": round(m.p_known, 3),
             "next_review": m.next_review.isoformat() if m.next_review else None}
            for m in due[:limit]
        ],
        "up_next": up_next[:limit],
        "blocked": blocked[:limit],
        "progress": {
            "concepts_total": len(concepts),
            "concepts_mastered": sum(1 for p in known.values() if p >= MASTERY_THRESHOLD),
            "concepts_started": len(known),
            "average_mastery": round(sum(known.values()) / len(concepts), 3) if concepts else 0.0,
        },
    }
