"""Chunking consapevole della struttura.

Non si spezza a finestra fissa di caratteri: si aggregano paragrafi interi
fino a una dimensione target, senza mai attraversare un cambio di sezione.
Un chunk che taglia a metà una definizione produce una citazione inutile e
manda in confusione il retrieval.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from professore.config import get_settings
from professore.ingestion.parsers import Page

settings = get_settings()

# ~4 caratteri per token: stima grossolana ma sufficiente per dimensionare i
# chunk. Il conteggio esatto serve solo per il costo, e lì lo dà l'API.
CHARS_PER_TOKEN = 4

_PARA_SPLIT = re.compile(r"\n\s*\n+")
_WS = re.compile(r"[ \t]+")


@dataclass
class TextChunk:
    ord: int
    text: str
    section: str | None
    page_start: int
    page_end: int
    n_tokens: int


def _est_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def _clean(text: str) -> str:
    text = _WS.sub(" ", text)
    # Sillabazione a fine riga tipica dei PDF: "distribu-\nzione" -> "distribuzione"
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    return text.strip()


@dataclass
class _Block:
    text: str
    page: int
    section: str | None


def _blocks(pages: list[Page]) -> list[_Block]:
    out: list[_Block] = []
    for page in pages:
        for para in _PARA_SPLIT.split(page.text):
            cleaned = _clean(para)
            if len(cleaned) < 3:
                continue
            out.append(_Block(text=cleaned, page=page.number, section=page.section))
    return out


def chunk_pages(pages: list[Page]) -> list[TextChunk]:
    target = settings.chunk_target_tokens
    overlap = settings.chunk_overlap_tokens
    max_tokens = int(target * 1.6)

    chunks: list[TextChunk] = []
    buf: list[_Block] = []
    buf_tokens = 0
    idx = 0

    def flush() -> None:
        nonlocal buf, buf_tokens, idx
        if not buf:
            return
        text = "\n\n".join(b.text for b in buf)
        chunks.append(TextChunk(
            ord=idx,
            text=text,
            section=buf[0].section,
            page_start=buf[0].page,
            page_end=buf[-1].page,
            n_tokens=_est_tokens(text),
        ))
        idx += 1
        # Overlap: si riportano gli ultimi blocchi nel chunk successivo, così
        # un concetto a cavallo del confine resta recuperabile da entrambi.
        carry: list[_Block] = []
        carried = 0
        for blk in reversed(buf):
            t = _est_tokens(blk.text)
            if carried + t > overlap:
                break
            carry.insert(0, blk)
            carried += t
        # Se i paragrafi sono piu' grandi del budget di overlap, il ciclo sopra
        # non ne prende nessuno e l'overlap sparisce silenziosamente. Si tiene
        # comunque l'ultimo, purche' non sia cosi' grande da mangiarsi il chunk.
        if not carry and buf and _est_tokens(buf[-1].text) <= target // 2:
            carry = [buf[-1]]
            carried = _est_tokens(buf[-1].text)
        buf = carry
        buf_tokens = carried

    for blk in _blocks(pages):
        blk_tokens = _est_tokens(blk.text)

        # Un blocco enorme (tabella, listato di codice) viene spezzato duro:
        # meglio un taglio brutto che un chunk che sfonda il contesto.
        if blk_tokens > max_tokens:
            flush()
            step = target * CHARS_PER_TOKEN
            for start in range(0, len(blk.text), step):
                piece = blk.text[start:start + step]
                chunks.append(TextChunk(
                    ord=idx, text=piece, section=blk.section,
                    page_start=blk.page, page_end=blk.page, n_tokens=_est_tokens(piece),
                ))
                idx += 1
            continue

        section_changed = buf and blk.section != buf[-1].section
        if buf and (buf_tokens + blk_tokens > target or section_changed):
            flush()
            if section_changed:
                buf, buf_tokens = [], 0   # niente overlap fra sezioni diverse

        buf.append(blk)
        buf_tokens += blk_tokens

    # flush finale senza generare il chunk di solo overlap
    if buf:
        text = "\n\n".join(b.text for b in buf)
        chunks.append(TextChunk(
            ord=idx, text=text, section=buf[0].section,
            page_start=buf[0].page, page_end=buf[-1].page, n_tokens=_est_tokens(text),
        ))
    return chunks
