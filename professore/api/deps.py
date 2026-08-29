"""Dipendenze condivise fra le route."""
from __future__ import annotations

from professore.config import get_settings
from professore.llm.client import LLMClient


def get_llm() -> LLMClient:
    s = get_settings()
    return LLMClient(budget_usd=s.max_job_cost_usd)
