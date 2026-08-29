"""Persistenza della contabilità LLM."""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from professore.llm.client import LLMClient
from professore.models import Job, LLMCall


def flush_calls(db: Session, client: LLMClient, job_id: uuid.UUID | None = None) -> float:
    """Scarica su DB le chiamate accumulate e restituisce il costo totale."""
    total = 0.0
    for purpose, usage in client.calls:
        db.add(LLMCall(
            job_id=job_id, purpose=purpose, model=usage.model,
            input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            cost_usd=usage.cost_usd, latency_ms=usage.latency_ms,
        ))
        total += usage.cost_usd
    client.calls.clear()

    if job_id:
        job = db.get(Job, job_id)
        if job:
            job.cost_usd = (job.cost_usd or 0.0) + total
    db.flush()
    return total
