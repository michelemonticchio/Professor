"""Scansione ricorsiva della cartella di studio."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from professore.config import get_settings
from professore.ingestion.noise import clean_filename, is_asset_path, is_junk_filename
from professore.ingestion.parsers import SUPPORTED

settings = get_settings()

IGNORED_DIRS = {".git", "__MACOSX", "node_modules", ".venv", "venv", "__pycache__", ".obsidian"}
IGNORED_PREFIXES = (".", "~$")   # file nascosti e lock file di Office


@dataclass
class FoundFile:
    path: Path
    rel_path: str
    ext: str
    size_bytes: int
    sha256: str
    clean_name: str = ""


def sha256_of(path: Path, buf_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(buf_size):
            h.update(chunk)
    return h.hexdigest()


def walk(root: Path) -> list[FoundFile]:
    """Restituisce i file supportati, deduplicati per contenuto.

    La dedup per hash conta più di quanto sembri: le cartelle di appunti reali
    sono piene di copie ('Dispensa (1).pdf'), e ogni duplicato è costo LLM
    sprecato e rumore nel grafo dei concetti.
    """
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)

    max_bytes = settings.max_file_mb * 1024 * 1024
    seen: set[str] = set()
    out: list[FoundFile] = []

    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.name.startswith(IGNORED_PREFIXES):
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        # Cartelle di asset e file di servizio: mai materiale di studio.
        if is_asset_path(rel) or is_junk_filename(path.name):
            continue
        ext = path.suffix.lower()
        if ext not in SUPPORTED:
            continue
        size = path.stat().st_size
        if size == 0 or size > max_bytes:
            continue
        digest = sha256_of(path)
        if digest in seen:
            continue
        seen.add(digest)
        out.append(FoundFile(
            path=path,
            rel_path=rel,
            ext=ext,
            size_bytes=size,
            sha256=digest,
            clean_name=clean_filename(path.name),
        ))
    return out
