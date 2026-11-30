"""Chat persistente per materia.

A differenza di `ask_tutor` (lezione.py), qui non c'è un concetto fissato: il
retrieval gira sul messaggio corrente su tutto il corso, riusando `hybrid_search`
invece di una nuova pipeline di recupero.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.config import get_settings
from professore.llm.client import LLMClient
from professore.models import ChatMessage, Concept, Conversation
from professore.retrieval.hybrid import hybrid_search
from professore.teaching.lesson import format_context
from professore.teaching.prompts import course_chat_system

settings = get_settings()

MAX_HISTORY_MESSAGES = 20


def _trim_history(messages: list[ChatMessage], max_messages: int = MAX_HISTORY_MESSAGES) -> list[dict]:
    """Converte la cronologia salvata nel formato messages dell'API Claude,
    tenendo solo le ultime `max_messages` per limitare il costo del turno."""
    tail = messages[-max_messages:] if max_messages else messages
    return [{"role": m.role, "content": m.content} for m in tail]


def get_or_create_conversation(db: Session, course_id: uuid.UUID, student_id: uuid.UUID) -> Conversation:
    conv = db.execute(
        select(Conversation).where(
            Conversation.course_id == course_id, Conversation.student_id == student_id
        )
    ).scalars().first()
    if conv is not None:
        return conv
    conv = Conversation(course_id=course_id, student_id=student_id)
    db.add(conv)
    db.commit()
    return conv


def list_messages(db: Session, conversation_id: uuid.UUID) -> list[ChatMessage]:
    return db.execute(
        select(ChatMessage).where(ChatMessage.conversation_id == conversation_id)
        .order_by(ChatMessage.created_at)
    ).scalars().all()


def _syllabus_names(db: Session, course_id: uuid.UUID) -> list[str]:
    return list(db.execute(
        select(Concept.name).where(Concept.course_id == course_id, Concept.order_index.isnot(None))
        .order_by(Concept.order_index)
    ).scalars().all())


def send_message(
    db: Session, client: LLMClient, course_id: uuid.UUID, course_name: str,
    student_id: uuid.UUID, message: str,
) -> ChatMessage:
    conv = get_or_create_conversation(db, course_id, student_id)
    history = _trim_history(list_messages(db, conv.id))

    user_msg = ChatMessage(conversation_id=conv.id, role="user", content=message)
    db.add(user_msg)
    db.commit()

    hits = hybrid_search(db, course_id, message)
    system = course_chat_system(course_name, _syllabus_names(db, course_id))
    if hits:
        system += f"\n\n## Materiale del corso\n{format_context(hits)}"

    resp = client.complete(
        purpose="course_chat",
        model=settings.model_teacher,
        system=system,
        messages=[*history, {"role": "user", "content": message}],
        max_tokens=2500,
        temperature=0.3,
        cache_system=False,
    )

    assistant_msg = ChatMessage(
        conversation_id=conv.id,
        role="assistant",
        content=resp.text,
        citations=[
            {"marker": f"S{i}", "chunk_id": str(h.chunk_id), "source": h.citation,
             "page_start": h.page_start, "page_end": h.page_end}
            for i, h in enumerate(hits, start=1)
        ],
    )
    db.add(assistant_msg)
    db.commit()
    return assistant_msg
