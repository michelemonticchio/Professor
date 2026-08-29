"""Wrapper su Claude con prompt caching, retry e contabilità dei token.

Il punto non è nascondere l'SDK, è che ogni chiamata sia (1) misurata,
(2) ripetibile e (3) capace di riusare la cache. Su un corso da 1.000 pagine
il materiale di contesto è la voce di costo dominante: senza caching il
sistema è inutilizzabile in pratica.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import anthropic

from professore.config import get_settings
from professore.llm.pricing import estimate_cost

log = logging.getLogger(__name__)
settings = get_settings()

# Sotto ~1024 token un blocco non è cacheabile: marcarlo è solo overhead.
MIN_CACHEABLE_TOKENS = 1024
MIN_CACHEABLE_CHARS = MIN_CACHEABLE_TOKENS * 4


@dataclass
class Usage:
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


@dataclass
class LLMResponse:
    text: str
    usage: Usage
    model: str
    raw: Any = field(default=None, repr=False)


class CostLimitExceeded(RuntimeError):
    pass


class LLMClient:
    def __init__(self, api_key: str | None = None, budget_usd: float | None = None):
        self._client = anthropic.Anthropic(api_key=api_key or settings.anthropic_api_key)
        self.budget_usd = budget_usd
        self.spent_usd = 0.0
        self.calls: list[tuple[str, Usage]] = []   # (purpose, usage) per persistenza

    # ------------------------------------------------------------------
    def complete(
        self,
        *,
        purpose: str,
        model: str,
        system: str | list[dict],
        messages: list[dict],
        max_tokens: int = 4096,
        temperature: float = 0.2,
        cache_system: bool = True,
        max_retries: int = 4,
    ) -> LLMResponse:
        """Una chiamata al modello, misurata e con backoff esponenziale."""
        if self.budget_usd is not None and self.spent_usd >= self.budget_usd:
            raise CostLimitExceeded(f"Budget di {self.budget_usd}$ esaurito (spesi {self.spent_usd:.2f}$)")

        system_blocks = self._build_system(system, cache_system)
        t0 = time.perf_counter()
        last_exc: Exception | None = None

        for attempt in range(max_retries):
            try:
                resp = self._client.messages.create(
                    model=model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    system=system_blocks,
                    messages=messages,
                )
                break
            except (anthropic.RateLimitError, anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
                last_exc = exc
                status = getattr(exc, "status_code", None)
                if status is not None and status < 500 and status != 429:
                    raise
                wait = 2 ** attempt
                log.warning("Chiamata %s fallita (%s), retry fra %ss", purpose, exc, wait)
                time.sleep(wait)
        else:
            raise RuntimeError(f"Chiamata {purpose} fallita dopo {max_retries} tentativi") from last_exc

        latency_ms = int((time.perf_counter() - t0) * 1000)
        u = resp.usage
        usage = Usage(
            model=model,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
            latency_ms=latency_ms,
        )
        usage.cost_usd = estimate_cost(
            model, usage.input_tokens, usage.output_tokens,
            usage.cache_read_tokens, usage.cache_write_tokens,
        )
        self.spent_usd += usage.cost_usd
        self.calls.append((purpose, usage))

        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        return LLMResponse(text=text, usage=usage, model=model, raw=resp)

    # ------------------------------------------------------------------
    @staticmethod
    def _build_system(system: str | list[dict], cache: bool) -> list[dict]:
        if isinstance(system, str):
            block: dict = {"type": "text", "text": system}
            if cache and len(system) >= MIN_CACHEABLE_CHARS:
                block["cache_control"] = {"type": "ephemeral"}
            return [block]
        return system

    # ------------------------------------------------------------------
    def complete_json(self, *, schema_hint: str, **kwargs) -> Any:
        """Output strutturato.

        Si usa il prefill dell'assistant con '{' o '[': costringe il modello
        a partire dal JSON e taglia via i preamboli discorsivi, che sono la
        causa più frequente di parse error.
        """
        opening = "[" if schema_hint.strip().startswith("[") else "{"
        messages = list(kwargs.pop("messages"))
        messages.append({"role": "assistant", "content": opening})
        resp = self.complete(messages=messages, **kwargs)
        return _parse_json(opening + resp.text), resp


def _parse_json(text: str) -> Any:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Il modello può troncare a metà per limite di token: si recupera il
    # prefisso valido più lungo invece di buttare via tutta la risposta.
    for end in range(len(text), 0, -1):
        candidate = text[:end]
        for suffix in ("", "]", "}", "}]", "\"}]", "\"}"):
            try:
                return json.loads(candidate + suffix)
            except json.JSONDecodeError:
                continue
    raise ValueError(f"JSON non parsabile: {text[:300]}...")
