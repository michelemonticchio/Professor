"""Schema dati.

Nota di design: un solo Postgres fa da database relazionale, vector store
(pgvector) e motore full-text (tsvector). Evitare un vector DB dedicato
significa niente sincronizzazione fra due sorgenti di verità, transazioni
ACID sull'ingestione e un solo servizio da gestire in produzione.
"""
from __future__ import annotations

import datetime as dt
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from professore.config import get_settings

EMBED_DIM = get_settings().embedding_dim


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


# --------------------------------------------------------------------------
# Aree tematiche e corso
# --------------------------------------------------------------------------
class ThemeArea(Base, TimestampMixin):
    """Raggruppamento di materie nella sidebar. Puramente organizzativo: non
    influenza ingestione, grafo o retrieval."""
    __tablename__ = "theme_areas"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    order_index: Mapped[int] = mapped_column(Integer, default=0)

    courses: Mapped[list[Course]] = relationship(back_populates="area")


class Course(Base, TimestampMixin):
    __tablename__ = "courses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    area_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("theme_areas.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    source_path: Mapped[str] = mapped_column(Text)
    # pending -> ingesting -> extracting -> ready | failed
    status: Mapped[str] = mapped_column(String(32), default="pending")
    language: Mapped[str] = mapped_column(String(8), default="it")
    stats: Mapped[dict] = mapped_column(JSONB, default=dict)

    area: Mapped[ThemeArea | None] = relationship(back_populates="courses")
    documents: Mapped[list[Document]] = relationship(back_populates="course", cascade="all, delete-orphan")
    concepts: Mapped[list[Concept]] = relationship(back_populates="course", cascade="all, delete-orphan")


class Document(Base, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = (
        # Stesso file ingerito due volte nello stesso corso => no-op.
        UniqueConstraint("course_id", "sha256", name="uq_doc_course_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    rel_path: Mapped[str] = mapped_column(Text)          # percorso relativo alla radice del corso
    filename: Mapped[str] = mapped_column(Text)
    # Nome leggibile per le citazioni: dai metadati della sorgente se ci sono,
    # altrimenti dal nome file ripulito dai prefissi hash dei CMS.
    display_name: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(32), default="")   # lezione|esercizi|esame|...
    ext: Mapped[str] = mapped_column(String(16))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    n_pages: Mapped[int] = mapped_column(Integer, default=0)
    used_ocr: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    course: Mapped[Course] = relationship(back_populates="documents")
    chunks: Mapped[list[Chunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Chunk(Base):
    """Unità atomica di retrieval e di citazione.

    `page_start`/`page_end` e `rel_path` del documento sono ciò che permette
    a una lezione di dire «fonte: Dispensa3.pdf, p. 47» in modo verificabile.
    """
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_course_ord", "course_id", "document_id", "ord"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    ord: Mapped[int] = mapped_column(Integer)            # posizione nel documento
    text: Mapped[str] = mapped_column(Text)
    section: Mapped[str | None] = mapped_column(Text, nullable=True)   # titolo/heading di provenienza
    page_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    n_tokens: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM), nullable=True)
    # Popolata in fase di ingestione con la configurazione linguistica del
    # corso. Non è una colonna GENERATED perché la lingua è per-corso, e una
    # colonna generata non può dipendere da un'altra tabella.
    tsv: Mapped[str | None] = mapped_column(TSVECTOR, nullable=True)

    document: Mapped[Document] = relationship(back_populates="chunks")


# --------------------------------------------------------------------------
# Grafo della conoscenza
# --------------------------------------------------------------------------
class Concept(Base, TimestampMixin):
    """Nodo del grafo. Una lezione ≈ un concetto."""
    __tablename__ = "concepts"
    __table_args__ = (UniqueConstraint("course_id", "slug", name="uq_concept_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(32), default="concetto")  # definizione|teorema|metodo|esempio|...
    difficulty: Mapped[int] = mapped_column(Integer, default=3)        # 1-5, stimata dall'estrattore
    # Posizione nella sequenza didattica, prodotta dal topological sort.
    order_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    depth: Mapped[int] = mapped_column(Integer, default=0)             # livello nel DAG
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBED_DIM), nullable=True)

    course: Mapped[Course] = relationship(back_populates="concepts")


class ConceptChunk(Base):
    """Ancoraggio concetto -> porzioni di materiale che lo trattano."""
    __tablename__ = "concept_chunks"
    __table_args__ = (UniqueConstraint("concept_id", "chunk_id", name="uq_concept_chunk"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    concept_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chunks.id", ondelete="CASCADE"), index=True)
    relevance: Mapped[float] = mapped_column(Float, default=1.0)


class ConceptEdge(Base):
    """Arco orientato src -> dst: «src è prerequisito di dst»."""
    __tablename__ = "concept_edges"
    __table_args__ = (
        UniqueConstraint("src_id", "dst_id", name="uq_edge"),
        CheckConstraint("src_id <> dst_id", name="ck_no_self_loop"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    src_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    dst_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    # True se l'arco è stato rimosso per rompere un ciclo: lo teniamo per
    # diagnostica invece di cancellarlo silenziosamente.
    removed_by_cycle_break: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------
# Didattica
# --------------------------------------------------------------------------
class Lesson(Base, TimestampMixin):
    __tablename__ = "lessons"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    concept_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(Text)
    body_md: Mapped[str] = mapped_column(Text)
    # [{marker, chunk_id, rel_path, page_start, page_end}]
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    # Frazione di citazioni valide (marker -> chunk realmente recuperato).
    groundedness: Mapped[float | None] = mapped_column(Float, nullable=True)
    model: Mapped[str] = mapped_column(String(64), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)


class Question(Base, TimestampMixin):
    __tablename__ = "questions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    concept_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    lesson_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("lessons.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), default="aperta")   # aperta|scelta_multipla|vero_falso|esercizio
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    answer: Mapped[str] = mapped_column(Text, default="")
    rubric: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[int] = mapped_column(Integer, default=3)
    source_chunk_ids: Mapped[list] = mapped_column(JSONB, default=list)


class Student(Base, TimestampMixin):
    __tablename__ = "students"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(128), default="studente")


class Attempt(Base, TimestampMixin):
    __tablename__ = "attempts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    concept_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    response: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)   # 0..1
    correct: Mapped[bool] = mapped_column(Boolean, default=False)
    feedback: Mapped[str] = mapped_column(Text, default="")
    misconceptions: Mapped[list] = mapped_column(JSONB, default=list)


class Mastery(Base):
    """Stato del modello dello studente per (studente, concetto)."""
    __tablename__ = "mastery"
    __table_args__ = (UniqueConstraint("student_id", "concept_id", name="uq_mastery"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)
    concept_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("concepts.id", ondelete="CASCADE"), index=True)
    p_known: Mapped[float] = mapped_column(Float, default=0.15)   # P(L) del BKT
    n_attempts: Mapped[int] = mapped_column(Integer, default=0)
    n_correct: Mapped[int] = mapped_column(Integer, default=0)
    # Scheduling di ripasso in stile SM-2 semplificato
    interval_days: Mapped[float] = mapped_column(Float, default=0.0)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    last_seen: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_review: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --------------------------------------------------------------------------
# Chat per materia
# --------------------------------------------------------------------------
class Conversation(Base, TimestampMixin):
    """La chat personale di uno studente su una materia. Una sola per coppia
    (corso, studente): non è legata a una lezione specifica."""
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("course_id", "student_id", name="uq_conversation_course_student"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), index=True)


class ChatMessage(Base, TimestampMixin):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_messages_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))   # user | assistant
    content: Mapped[str] = mapped_column(Text)
    # Stessa forma di Lesson.citations: [{marker, chunk_id, source, page_start, page_end}]
    citations: Mapped[list] = mapped_column(JSONB, default=list)


# --------------------------------------------------------------------------
# Osservabilità
# --------------------------------------------------------------------------
class Job(Base, TimestampMixin):
    """Traccia le operazioni lunghe (ingestione, estrazione grafo).

    Lo stato vive nel DB e non in memoria: quando l'esecuzione passerà da
    BackgroundTasks a un worker esterno, il modello non cambia.
    """
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    course_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LLMCall(Base, TimestampMixin):
    """Una riga per chiamata al modello: senza questa tabella il costo di un
    sistema del genere è invisibile finché non arriva la fattura."""
    __tablename__ = "llm_calls"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True)
    purpose: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
