"""Retrieval ibrido: densa + lessicale, fuse con RRF, diversificate con MMR.

Perché ibrido. La ricerca densa capisce le parafrasi ma manca i termini rari:
un simbolo, un acronimo, il nome di un teorema che il modello di embedding non
ha mai visto. La full-text di Postgres li becca esattamente ma non generalizza.
Su materiale didattico — pieno di notazione e nomi propri — servono entrambe.

Perché RRF e non una somma pesata dei punteggi. Distanza coseno e ts_rank
vivono su scale incomparabili e instabili fra query diverse: normalizzarle
richiede tuning continuo. Reciprocal Rank Fusion usa solo la POSIZIONE in
classifica, quindi non ha bisogno di calibrazione ed è notoriamente robusta.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

import numpy as np
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from professore import lang as langmod
from professore.config import get_settings
from professore.knowledge.embeddings import embed_query
from professore.models import Chunk, Course

settings = get_settings()


@dataclass
class Hit:
    chunk_id: uuid.UUID
    text: str
    source: str          # nome leggibile del documento, non il percorso su disco
    page_start: int | None
    page_end: int | None
    section: str | None
    score: float
    dense_rank: int | None = None
    lexical_rank: int | None = None

    @property
    def citation(self) -> str:
        loc = ""
        if self.page_start:
            loc = f", p. {self.page_start}" if self.page_start == self.page_end else f", pp. {self.page_start}-{self.page_end}"
        return f"{self.source}{loc}"


_DENSE_SQL = """
SELECT c.id, c.text, c.page_start, c.page_end, c.section,
       COALESCE(NULLIF(d.display_name, ''), d.filename) AS source,
       1 - (c.embedding <=> CAST(:qvec AS vector)) AS score
FROM chunks c JOIN documents d ON d.id = c.document_id
WHERE c.course_id = :course_id AND c.embedding IS NOT NULL
ORDER BY c.embedding <=> CAST(:qvec AS vector)
LIMIT :k
"""

# websearch_to_tsquery tollera query in linguaggio naturale senza esplodere
# sulla punteggiatura, a differenza di to_tsquery.
_LEXICAL_SQL = """
SELECT c.id, c.text, c.page_start, c.page_end, c.section,
       COALESCE(NULLIF(d.display_name, ''), d.filename) AS source,
       ts_rank_cd(c.tsv, q) AS score
FROM chunks c
JOIN documents d ON d.id = c.document_id,
     websearch_to_tsquery(:cfg, :q) q
WHERE c.course_id = :course_id AND c.tsv @@ q
ORDER BY score DESC
LIMIT :k
"""


def _rows(db: Session, sql: str, params: dict) -> list[dict]:
    return [dict(r._mapping) for r in db.execute(sql_text(sql), params)]


def _text_config(db: Session, course_id: uuid.UUID) -> str:
    course = db.get(Course, course_id)
    return langmod.pg_text_config(course.language if course else None)


def hybrid_search(
    db: Session,
    course_id: uuid.UUID,
    query: str,
    top_k: int | None = None,
    pool: int = 40,
    mmr_lambda: float = 0.7,
) -> list[Hit]:
    top_k = top_k or settings.retrieval_top_k
    qvec = embed_query(query)

    dense = _rows(db, _DENSE_SQL, {
        "qvec": qvec.tolist(), "course_id": str(course_id), "k": pool,
    })
    # La configurazione deve essere la stessa usata per costruire `tsv` in
    # ingestione, altrimenti stemming e stopword non combaciano e la ricerca
    # lessicale restituisce quasi nulla senza dare errore.
    lexical = _rows(db, _LEXICAL_SQL, {
        "q": query, "course_id": str(course_id), "k": pool,
        "cfg": _text_config(db, course_id),
    })

    fused = reciprocal_rank_fusion(dense, lexical, k=settings.rrf_k)
    if not fused:
        return []
    return _mmr(db, fused, qvec, top_k=top_k, lam=mmr_lambda)


def reciprocal_rank_fusion(*rankings: list[dict], k: int = 60) -> list[Hit]:
    """score(d) = somma su ogni ranking di 1 / (k + rank(d)).

    k=60 è il valore del paper originale (Cormack et al.): smorza il peso
    delle prime posizioni quel tanto che basta perché un documento buono in
    entrambe le liste batta uno primo in una sola.
    """
    acc: dict[uuid.UUID, Hit] = {}
    for source_idx, ranking in enumerate(rankings):
        for rank, row in enumerate(ranking, start=1):
            cid = row["id"]
            hit = acc.get(cid)
            if hit is None:
                hit = Hit(
                    chunk_id=cid, text=row["text"], source=row["source"],
                    page_start=row["page_start"], page_end=row["page_end"],
                    section=row["section"], score=0.0,
                )
                acc[cid] = hit
            hit.score += 1.0 / (k + rank)
            if source_idx == 0:
                hit.dense_rank = rank
            else:
                hit.lexical_rank = rank
    return sorted(acc.values(), key=lambda h: h.score, reverse=True)


def _mmr(db: Session, hits: list[Hit], qvec: np.ndarray, top_k: int, lam: float) -> list[Hit]:
    """Maximal Marginal Relevance.

    Senza, i primi k risultati sono spesso 5 riformulazioni dello stesso
    paragrafo (i libri ripetono). Per costruire una lezione servono fonti
    complementari, non ridondanti: MMR penalizza chi somiglia a ciò che è
    già stato selezionato.
    """
    ids = [h.chunk_id for h in hits]
    rows = db.query(Chunk.id, Chunk.embedding).filter(Chunk.id.in_(ids)).all()
    emb = {cid: np.asarray(vec, dtype=np.float32) for cid, vec in rows if vec is not None}
    if not emb:
        return hits[:top_k]

    candidates = [h for h in hits if h.chunk_id in emb]
    relevance = {h.chunk_id: float(np.dot(emb[h.chunk_id], qvec)) for h in candidates}

    selected: list[Hit] = []
    while candidates and len(selected) < top_k:
        best, best_val = None, -1e9
        for h in candidates:
            if selected:
                redundancy = max(float(np.dot(emb[h.chunk_id], emb[s.chunk_id])) for s in selected)
            else:
                redundancy = 0.0
            val = lam * relevance[h.chunk_id] - (1 - lam) * redundancy
            if val > best_val:
                best, best_val = h, val
        selected.append(best)
        candidates.remove(best)
    return selected


def chunks_for_concept(db: Session, course_id: uuid.UUID, concept, top_k: int | None = None) -> list[Hit]:
    """Contesto per una lezione: ancoraggi espliciti + retrieval sul nome.

    Gli ancoraggi (concept_chunks) vengono dall'estrazione e sono precisi ma
    parziali; il retrieval recupera i passaggi che parlano del concetto senza
    essere stati registrati in fase di estrazione.
    """
    query = f"{concept.name}. {concept.summary}"
    hits = hybrid_search(db, course_id, query, top_k=top_k)
    found = {h.chunk_id for h in hits}

    anchored = db.execute(sql_text("""
        SELECT c.id, c.text, c.page_start, c.page_end, c.section,
               COALESCE(NULLIF(d.display_name, ''), d.filename) AS source
        FROM concept_chunks cc
        JOIN chunks c ON c.id = cc.chunk_id
        JOIN documents d ON d.id = c.document_id
        WHERE cc.concept_id = :cid
        ORDER BY cc.relevance DESC LIMIT 8
    """), {"cid": str(concept.id)})

    for row in anchored:
        r = dict(row._mapping)
        if r["id"] in found:
            continue
        hits.append(Hit(
            chunk_id=r["id"], text=r["text"], source=r["source"],
            page_start=r["page_start"], page_end=r["page_end"],
            section=r["section"], score=0.0,
        ))
    return hits
