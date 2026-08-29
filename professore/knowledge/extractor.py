"""Estrazione del grafo dei concetti dal materiale.

Strategia map-reduce, perché il materiale non entra mai in un solo contesto:

  MAP    per gruppo di chunk -> lista di concetti locali
  REDUCE dedup semantica (embedding + conferma LLM economica) -> concetti unici
  LINK   sull'elenco unificato -> archi di prerequisito
  ANCHOR ogni concetto -> chunk che lo trattano (serve per citare le fonti)
  ORDER  break_cycles + topological sort -> sequenza delle lezioni

La dedup è il passaggio critico: senza, lo stesso concetto compare 5 volte con
nomi diversi e il grafo diventa inutile.
"""
from __future__ import annotations

import logging
import re
import unicodedata
import uuid

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.config import get_settings
from professore.knowledge.embeddings import embed_passages
from professore.knowledge.graph import ConceptNode, PrereqEdge, build_curriculum
from professore.llm.client import LLMClient
from professore.models import Chunk, Concept, ConceptChunk, ConceptEdge, Course, Document, Job

log = logging.getLogger(__name__)
settings = get_settings()

# Quanti chunk mandare in una singola chiamata di estrazione.
MAP_BATCH_CHUNKS = 12
# Soglia di similarità coseno oltre la quale due concetti sono candidati duplicati.
DEDUP_THRESHOLD = 0.90
# Sopra questa, si fondono senza nemmeno chiedere all'LLM.
DEDUP_AUTO = 0.965
LINK_BATCH = 60


EXTRACT_SYSTEM = """Sei un analista didattico. Ricevi estratti dal materiale di un corso universitario e devi individuare i CONCETTI insegnabili che vi compaiono.

Un concetto è un'unità che meriterebbe una spiegazione a sé: una definizione, un teorema, un algoritmo, un metodo, un modello, una struttura dati, un principio.

Regole:
- Estrai SOLO ciò che è effettivamente presente nel testo. Non aggiungere concetti che "di solito" fanno parte della materia.
- Nomi specifici e autosufficienti: "Complessità ammortizzata degli array dinamici", non "Complessità".
- Niente concetti-contenitore ("Introduzione", "Capitolo 3", "Esercizi").
- Se un estratto è indice, bibliografia o frontespizio, non estrarre nulla da esso.
- Se un estratto riporta <argomenti_dichiarati>, quelli sono scritti dal docente: usali come guida per i nomi dei concetti, ma estrai solo quelli di cui il testo parla davvero.
- `difficulty` da 1 (nozione elementare) a 5 (richiede molta teoria a monte).
- `summary`: una frase che dice cosa afferma o cosa serve a fare il concetto.

Rispondi SOLO con un array JSON:
[{"name": "...", "kind": "definizione|teorema|metodo|algoritmo|modello|principio|esempio", "difficulty": 1-5, "summary": "..."}]"""

LINK_SYSTEM = """Sei un progettista di percorsi didattici. Ricevi l'elenco numerato dei concetti di un corso e devi individuare le relazioni di PREREQUISITO.

Scrivi [a, b] quando capire il concetto `a` è NECESSARIO per capire `b`. Non quando sono semplicemente affini o dello stesso capitolo.

Regole:
- Solo dipendenze reali e dirette. Se a->b e b->c, NON aggiungere a->c: la transitività è implicita.
- Nessun ciclo: se ti sembra che due concetti si richiedano a vicenda, tieni solo la direzione più forte.
- Meglio pochi archi corretti che molti dubbi.
- `confidence` da 0 a 1.

Rispondi SOLO con un array JSON:
[{"src": <indice prerequisito>, "dst": <indice concetto dipendente>, "confidence": 0.0-1.0}]"""

MERGE_SYSTEM = """Ricevi coppie di nomi di concetti didattici. Per ciascuna, decidi se si riferiscono esattamente allo STESSO concetto insegnabile (quindi da fondere) oppure a concetti distinti benché affini.

Distinti, per esempio: "Ordinamento per fusione" e "Ordinamento rapido"; "Derivata" e "Derivata parziale".
Da fondere: "Merge sort" e "Ordinamento per fusione"; "Teorema di Bayes" e "Regola di Bayes".

Rispondi SOLO con un array JSON: [{"i": <indice coppia>, "merge": true|false}]"""


def slugify(text: str, maxlen: int = 150) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:maxlen] or "concetto"


# --------------------------------------------------------------------------
# MAP
# --------------------------------------------------------------------------
def _extract_from_batch(
    client: LLMClient, chunks: list[Chunk], doc_meta: dict[uuid.UUID, tuple[str, str, str]]
) -> list[dict]:
    """`doc_meta`: document_id -> (nome leggibile, descrizione, tipo).

    La descrizione, quando la sorgente la fornisce, è scritta dal docente ed
    è spesso già un elenco di argomenti: darla in pasto all'estrattore alza
    la qualità dei nomi dei concetti molto più di qualunque ritocco al prompt.
    """
    parts = []
    for i, c in enumerate(chunks):
        name, desc, kind = doc_meta.get(c.document_id, ("", "", ""))
        attrs = f'id="{i}"'
        if name:
            attrs += f' documento="{name}"'
        if kind:
            attrs += f' tipo="{kind}"'
        if c.section:
            attrs += f' sezione="{c.section}"'
        head = f"<estratto {attrs}>"
        if desc:
            head += f"\n<argomenti_dichiarati>{desc}</argomenti_dichiarati>"
        parts.append(f"{head}\n{c.text}\n</estratto>")
    body = "\n\n".join(parts)
    try:
        data, _ = client.complete_json(
            purpose="extract_concepts",
            model=settings.model_extractor,
            system=EXTRACT_SYSTEM,
            messages=[{"role": "user", "content": body}],
            schema_hint="[",
            max_tokens=3000,
            temperature=0.0,
        )
    except Exception as exc:
        log.warning("Estrazione fallita su un batch: %s", exc)
        return []

    out = []
    for item in data if isinstance(data, list) else []:
        name = (item.get("name") or "").strip()
        if not name or len(name) > 200:
            continue
        out.append({
            "name": name,
            "kind": item.get("kind", "concetto"),
            "difficulty": int(item.get("difficulty", 3) or 3),
            "summary": (item.get("summary") or "").strip(),
            "chunk_ids": [c.id for c in chunks],
        })
    return out


# --------------------------------------------------------------------------
# REDUCE
# --------------------------------------------------------------------------
def _dedup(client: LLMClient, raw: list[dict]) -> tuple[list[dict], np.ndarray]:
    """Fonde i duplicati. Ritorna i concetti unici e i loro embedding.

    Union-find su un grafo di similarità: si confrontano solo le coppie sopra
    soglia coseno (poche), e all'LLM si chiede solo la fascia ambigua.
    """
    if not raw:
        return [], np.zeros((0, settings.embedding_dim), dtype=np.float32)

    texts = [f"{c['name']}. {c['summary']}" for c in raw]
    vecs = embed_passages(texts)
    sim = vecs @ vecs.T
    n = len(raw)

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    ambiguous: list[tuple[int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            s = float(sim[i, j])
            if s >= DEDUP_AUTO:
                union(i, j)
            elif s >= DEDUP_THRESHOLD:
                ambiguous.append((i, j))

    # Fascia ambigua: batch su modello economico.
    for start in range(0, len(ambiguous), 40):
        batch = ambiguous[start:start + 40]
        listing = "\n".join(
            f"{k}. \"{raw[i]['name']}\"  <->  \"{raw[j]['name']}\""
            for k, (i, j) in enumerate(batch)
        )
        try:
            data, _ = client.complete_json(
                purpose="dedup_concepts",
                model=settings.model_cheap,
                system=MERGE_SYSTEM,
                messages=[{"role": "user", "content": listing}],
                schema_hint="[",
                max_tokens=1500,
                temperature=0.0,
            )
            for item in data if isinstance(data, list) else []:
                if item.get("merge") and 0 <= int(item.get("i", -1)) < len(batch):
                    union(*batch[int(item["i"])])
        except Exception as exc:
            log.warning("Dedup LLM fallita su un batch: %s", exc)

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    merged: list[dict] = []
    for members in groups.values():
        # Rappresentante: il nome più frequente, a parità il più lungo
        # (di solito il più specifico).
        best = max(members, key=lambda i: (len(raw[i]["summary"]), len(raw[i]["name"])))
        chunk_ids: list[uuid.UUID] = []
        for i in members:
            chunk_ids.extend(raw[i]["chunk_ids"])
        merged.append({
            "name": raw[best]["name"],
            "kind": raw[best]["kind"],
            "summary": raw[best]["summary"],
            "difficulty": round(sum(raw[i]["difficulty"] for i in members) / len(members)),
            "chunk_ids": list(dict.fromkeys(chunk_ids)),
            "n_mentions": len(members),
        })

    merged_vecs = embed_passages([f"{c['name']}. {c['summary']}" for c in merged])
    log.info("Dedup: %d concetti grezzi -> %d unici", n, len(merged))
    return merged, merged_vecs


# --------------------------------------------------------------------------
# LINK
# --------------------------------------------------------------------------
def _link(client: LLMClient, concepts: list[dict]) -> list[tuple[int, int, float]]:
    """Archi di prerequisito. Si lavora a finestre sovrapposte sull'elenco
    globale: le dipendenze vere sono spesso fra capitoli diversi, quindi
    l'LLM deve vedere l'elenco intero, non un documento alla volta."""
    edges: list[tuple[int, int, float]] = []
    step = LINK_BATCH // 2 or 1

    for start in range(0, max(1, len(concepts) - step), step):
        window = list(range(start, min(start + LINK_BATCH, len(concepts))))
        if len(window) < 2:
            break
        listing = "\n".join(f"{i}. {concepts[i]['name']} — {concepts[i]['summary']}" for i in window)
        try:
            data, _ = client.complete_json(
                purpose="link_concepts",
                model=settings.model_extractor,
                system=LINK_SYSTEM,
                messages=[{"role": "user", "content": listing}],
                schema_hint="[",
                max_tokens=3000,
                temperature=0.0,
            )
        except Exception as exc:
            log.warning("Linking fallito su una finestra: %s", exc)
            continue

        valid = set(window)
        for item in data if isinstance(data, list) else []:
            try:
                s, d = int(item["src"]), int(item["dst"])
            except (KeyError, TypeError, ValueError):
                continue
            if s in valid and d in valid and s != d:
                edges.append((s, d, float(item.get("confidence", 0.8))))
    return edges


# --------------------------------------------------------------------------
# Orchestrazione
# --------------------------------------------------------------------------
def build_knowledge_graph(
    db: Session, course_id: uuid.UUID, client: LLMClient, job_id: uuid.UUID | None = None
) -> dict:
    course = db.get(Course, course_id)
    if course is None:
        raise ValueError(f"Corso {course_id} inesistente")
    job = db.get(Job, job_id) if job_id else None

    chunks = db.execute(
        select(Chunk).where(Chunk.course_id == course_id).order_by(Chunk.document_id, Chunk.ord)
    ).scalars().all()
    if not chunks:
        raise ValueError("Nessun chunk: eseguire prima l'ingestione")

    doc_meta = {
        d_id: (name or filename, desc or "", kind or "")
        for d_id, name, filename, desc, kind in db.execute(
            select(Document.id, Document.display_name, Document.filename,
                   Document.description, Document.kind)
            .where(Document.course_id == course_id)
        )
    }

    course.status = "extracting"
    db.commit()

    batches = [chunks[i:i + MAP_BATCH_CHUNKS] for i in range(0, len(chunks), MAP_BATCH_CHUNKS)]
    if job:
        job.total, job.progress, job.status = len(batches), 0, "running"
        db.commit()

    raw: list[dict] = []
    for i, batch in enumerate(batches, start=1):
        raw.extend(_extract_from_batch(client, batch, doc_meta))
        if job:
            job.progress, job.message = i, f"estrazione {i}/{len(batches)} — {len(raw)} concetti grezzi"
            db.commit()

    merged, vecs = _dedup(client, raw)
    if not merged:
        raise ValueError("Nessun concetto estratto dal materiale")

    if job:
        job.message = f"{len(merged)} concetti unici, calcolo prerequisiti"
        db.commit()

    edges_idx = _link(client, merged)

    # --- persistenza ---
    db.query(ConceptEdge).filter(ConceptEdge.course_id == course_id).delete()
    db.query(Concept).filter(Concept.course_id == course_id).delete()
    db.flush()

    objs: list[Concept] = []
    used_slugs: set[str] = set()
    for c, vec in zip(merged, vecs, strict=True):
        slug = slugify(c["name"])
        base, k = slug, 2
        while slug in used_slugs:
            slug, k = f"{base}-{k}", k + 1
        used_slugs.add(slug)
        obj = Concept(
            course_id=course_id, slug=slug, name=c["name"], summary=c["summary"],
            kind=c["kind"], difficulty=max(1, min(5, c["difficulty"])), embedding=vec.tolist(),
        )
        db.add(obj)
        objs.append(obj)
    db.flush()

    for idx, c in enumerate(merged):
        for chunk_id in c["chunk_ids"][:40]:
            db.add(ConceptChunk(concept_id=objs[idx].id, chunk_id=chunk_id))

    # --- curriculum ---
    nodes = [ConceptNode(key=o.slug, name=o.name, difficulty=o.difficulty) for o in objs]
    prereqs = [
        PrereqEdge(src=objs[s].slug, dst=objs[d].slug, confidence=conf)
        for s, d, conf in edges_idx
    ]
    curriculum = build_curriculum(nodes, prereqs)

    by_slug = {o.slug: o for o in objs}
    removed = {(e.src, e.dst) for e in curriculum.removed_edges}
    for e in prereqs:
        db.add(ConceptEdge(
            course_id=course_id, src_id=by_slug[e.src].id, dst_id=by_slug[e.dst].id,
            confidence=e.confidence, removed_by_cycle_break=(e.src, e.dst) in removed,
        ))
    for position, slug in enumerate(curriculum.order):
        by_slug[slug].order_index = position
        by_slug[slug].depth = curriculum.depth.get(slug, 0)

    stats = {
        "raw_concepts": len(raw),
        "concepts": len(merged),
        "edges": len(prereqs),
        "cycles_broken": len(curriculum.removed_edges),
        "components": curriculum.components,
        "max_depth": max(curriculum.depth.values()) if curriculum.depth else 0,
    }
    course.stats = {**(course.stats or {}), "graph": stats}
    course.status = "ready"
    db.commit()
    log.info("Grafo pronto: %s", stats)
    return stats
