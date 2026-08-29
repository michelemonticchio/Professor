"""Eval harness.

Domanda a cui questo modulo risponde: «questo sistema funziona, e come faccio
a saperlo dopo aver cambiato un prompt?». Senza numeri, ogni modifica è una
sensazione.

Metriche
--------
1. citation_validity   frazione di marcatori [S..] che puntano a un estratto
                       realmente fornito. Deve essere 1.0: sotto, il modello
                       si sta inventando le fonti.
2. citation_density    frazione di paragrafi di contenuto con almeno una fonte.
3. source_coverage     frazione di chunk del corso citata da almeno una lezione.
                       Bassa = il corso ignora parte del materiale.
4. syllabus_validity   nessun concetto insegnato prima dei suoi prerequisiti.
                       Test di regressione sul topological sort: deve dare 1.0.
5. lesson_depth        rapporto lunghezza lezione / lunghezza fonti. Sotto 1
                       il sistema sta riassumendo invece di insegnare — che è
                       esattamente ciò che non deve fare.
6. question_quality    giudizio LLM su un campione di domande: verificano
                       comprensione o memoria?
7. cost                spesa media per lezione generata.

    python -m evals.harness --course <uuid> [--sample 10] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
import uuid
from dataclasses import asdict, dataclass, field

from sqlalchemy import func, select

from professore.config import get_settings
from professore.db import session_scope
from professore.llm.client import LLMClient
from professore.models import Chunk, Concept, ConceptEdge, Lesson, LLMCall, Question
from professore.retrieval.hybrid import Hit
from professore.teaching.lesson import CITATION_RE, check_grounding

settings = get_settings()

JUDGE_SYSTEM = """Valuti la qualità di domande d'esame. Per ciascuna assegna:
- `understanding`: 1 se richiede di aver capito il concetto, 0 se basta ricordare o ricopiare una frase.
- `answerable`: 1 se è risolvibile con il solo materiale del corso, 0 altrimenti.
- `well_formed`: 1 se è chiara e non ambigua, 0 altrimenti.
Rispondi SOLO con JSON: [{"i": <indice>, "understanding": 0|1, "answerable": 0|1, "well_formed": 0|1, "note": "..."}]"""


@dataclass
class Report:
    course: str = ""
    lessons: int = 0
    citation_validity: float = 0.0
    citation_density: float = 0.0
    source_coverage: float = 0.0
    syllabus_validity: float = 1.0
    syllabus_violations: list[str] = field(default_factory=list)
    lesson_depth: float = 0.0
    invented_citations: int = 0
    question_quality: dict = field(default_factory=dict)
    cost_total_usd: float = 0.0
    cost_per_lesson_usd: float = 0.0


def _fake_hits(lesson: Lesson) -> list[Hit]:
    """Ricostruisce l'elenco delle fonti dai metadati salvati con la lezione,
    per rivalutare l'ancoraggio senza rifare il retrieval."""
    return [
        Hit(chunk_id=uuid.UUID(c["chunk_id"]), text="", source=c.get("source", ""),
            page_start=c.get("page_start"), page_end=c.get("page_end"), section=None, score=0.0)
        for c in (lesson.citations or [])
    ]


def evaluate(course_id: uuid.UUID, sample: int = 10, judge: bool = True) -> Report:
    rep = Report()
    with session_scope() as db:
        lessons = db.execute(select(Lesson).where(Lesson.course_id == course_id)).scalars().all()
        rep.lessons = len(lessons)
        if not lessons:
            raise SystemExit("Nessuna lezione generata per questo corso.")

        validities, densities, depths = [], [], []
        cited_chunks: set[str] = set()

        for lesson in lessons:
            hits = _fake_hits(lesson)
            g = check_grounding(lesson.body_md, hits)
            validities.append(g.marker_validity)
            densities.append(g.citation_density)
            rep.invented_citations += len(g.invalid_markers)

            markers = {int(m) for m in CITATION_RE.findall(lesson.body_md)}
            for m in markers:
                if 1 <= m <= len(hits):
                    cited_chunks.add(str(hits[m - 1].chunk_id))

            # Profondità: la lezione deve ESPANDERE le fonti, non comprimerle.
            src_len = sum(
                length or 0 for (length,) in db.execute(
                    select(func.length(Chunk.text)).where(
                        Chunk.id.in_([uuid.UUID(c["chunk_id"]) for c in (lesson.citations or [])] or [uuid.uuid4()])
                    )
                )
            )
            if src_len:
                depths.append(len(lesson.body_md) / src_len)

        rep.citation_validity = round(statistics.fmean(validities), 4)
        rep.citation_density = round(statistics.fmean(densities), 4)
        rep.lesson_depth = round(statistics.fmean(depths), 3) if depths else 0.0

        total_chunks = db.query(Chunk).filter(Chunk.course_id == course_id).count()
        rep.source_coverage = round(len(cited_chunks) / total_chunks, 4) if total_chunks else 0.0

        # --- ordine del programma ---
        concepts = {
            c.id: c for c in db.execute(
                select(Concept).where(Concept.course_id == course_id)
            ).scalars()
        }
        edges = db.execute(
            select(ConceptEdge).where(
                ConceptEdge.course_id == course_id,
                ConceptEdge.removed_by_cycle_break.is_(False),
            )
        ).scalars().all()
        violations = []
        for e in edges:
            src, dst = concepts.get(e.src_id), concepts.get(e.dst_id)
            if not src or not dst or src.order_index is None or dst.order_index is None:
                continue
            if src.order_index >= dst.order_index:
                violations.append(f"«{src.name}» (pos {src.order_index}) dopo «{dst.name}» (pos {dst.order_index})")
        rep.syllabus_violations = violations[:20]
        rep.syllabus_validity = round(1 - len(violations) / len(edges), 4) if edges else 1.0

        # --- costi ---
        rep.cost_total_usd = round(
            float(db.execute(select(func.coalesce(func.sum(LLMCall.cost_usd), 0.0))).scalar() or 0), 4
        )
        rep.cost_per_lesson_usd = round(rep.cost_total_usd / rep.lessons, 4)

        # --- qualità delle domande ---
        if judge:
            qs = db.execute(
                select(Question).where(Question.course_id == course_id).limit(sample)
            ).scalars().all()
            if qs:
                rep.question_quality = _judge_questions(qs)

        rep.course = str(course_id)
    return rep


def _judge_questions(questions: list[Question]) -> dict:
    client = LLMClient()
    listing = "\n\n".join(
        f"{i}. [{q.kind}] {q.prompt}\n   Attesa: {q.answer[:300]}"
        for i, q in enumerate(questions)
    )
    try:
        data, _ = client.complete_json(
            purpose="eval_judge_questions",
            model=settings.model_teacher,
            system=JUDGE_SYSTEM,
            messages=[{"role": "user", "content": listing}],
            schema_hint="[",
            max_tokens=2000,
            temperature=0.0,
        )
    except Exception as exc:
        return {"error": str(exc)}

    items = [d for d in (data if isinstance(data, list) else []) if isinstance(d, dict)]
    if not items:
        return {"error": "giudizio non parsabile"}
    return {
        "n": len(items),
        "understanding": round(statistics.fmean(d.get("understanding", 0) for d in items), 3),
        "answerable": round(statistics.fmean(d.get("answerable", 0) for d in items), 3),
        "well_formed": round(statistics.fmean(d.get("well_formed", 0) for d in items), 3),
        "cost_usd": round(client.spent_usd, 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Valuta la qualità di un corso generato")
    ap.add_argument("--course", required=True)
    ap.add_argument("--sample", type=int, default=10)
    ap.add_argument("--no-judge", action="store_true", help="Salta la valutazione LLM delle domande")
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args()

    rep = evaluate(uuid.UUID(args.course), sample=args.sample, judge=not args.no_judge)
    d = asdict(rep)

    print("\n=== Eval ===")
    for k, v in d.items():
        if isinstance(v, list):
            print(f"{k:>22}: {len(v)} elementi")
            for item in v[:5]:
                print(f"{'':>24}- {item}")
        elif isinstance(v, dict):
            print(f"{k:>22}: {json.dumps(v, ensure_ascii=False)}")
        else:
            print(f"{k:>22}: {v}")

    # Soglie minime: sotto queste il sistema è rotto, non "un po' peggiorato".
    failures = []
    if rep.citation_validity < 0.99:
        failures.append(f"citazioni inventate ({rep.invented_citations})")
    if rep.syllabus_validity < 1.0:
        failures.append("ordine del programma incoerente con i prerequisiti")
    if rep.lesson_depth < 1.0:
        failures.append("le lezioni riassumono invece di espandere")
    print("\n" + ("FAIL: " + "; ".join(failures) if failures else "PASS"))

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
