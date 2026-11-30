"""Chat personale per materia (non legata a una singola lezione)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from professore.api.deps import get_llm
from professore.db import get_db
from professore.llm.client import CostLimitExceeded, LLMClient
from professore.llm.recorder import flush_calls
from professore.models import ChatMessage, Course
from professore.schemas import ChatAsk, ChatMessageOut
from professore.teaching.chat import get_or_create_conversation, list_messages, send_message

router = APIRouter(prefix="/courses/{course_id}/chat", tags=["chat"])


@router.get("", response_model=list[ChatMessageOut])
def get_chat(
    course_id: uuid.UUID, student_id: uuid.UUID = Query(...), db: Session = Depends(get_db)
) -> list[ChatMessage]:
    if db.get(Course, course_id) is None:
        raise HTTPException(404, "Corso inesistente")
    conv = get_or_create_conversation(db, course_id, student_id)
    return list_messages(db, conv.id)


@router.post("", response_model=ChatMessageOut)
def post_chat(
    course_id: uuid.UUID,
    payload: ChatAsk,
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
) -> ChatMessage:
    course = db.get(Course, course_id)
    if course is None:
        raise HTTPException(404, "Corso inesistente")
    try:
        reply = send_message(db, llm, course_id, course.name, payload.student_id, payload.message)
    except CostLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    finally:
        flush_calls(db, llm)
        db.commit()
    return reply
