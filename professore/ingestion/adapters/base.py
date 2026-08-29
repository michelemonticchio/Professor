"""Adapter per metadati specifici della sorgente.

Molte cartelle di materiale non sono mucchi di file: sono export di
piattaforme che portano con sé metadati già scritti da un docente — titoli
veri, descrizioni, tipo di risorsa. Buttarli via e cercare di reinferirli dal
PDF è lavoro sprecato e di qualità inferiore.

Il core dell'ingestione non conosce nessuna piattaforma. Chiede al registry
se qualcuno riconosce la cartella; se nessuno risponde, si procede senza
metadati e non cambia niente. Aggiungere il supporto a una piattaforma nuova
significa scrivere una classe e registrarla, senza toccare la pipeline.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

log = logging.getLogger(__name__)


@dataclass
class DocMeta:
    """Metadati per un singolo file, tutti opzionali."""

    title: str = ""
    description: str = ""
    kind: str = ""          # lezione | esercizi | esame | laboratorio | altro
    order_hint: int | None = None   # posizione nel corso, se la sorgente la dichiara

    def is_empty(self) -> bool:
        return not (self.title or self.description)


@dataclass
class SourceMetadata:
    """Ciò che un adapter sa dire su una cartella."""

    adapter: str = ""
    course_title: str = ""
    course_description: str = ""
    # chiave: percorso relativo alla radice, normalizzato con '/'
    documents: dict[str, DocMeta] = field(default_factory=dict)

    def for_path(self, rel_path: str) -> DocMeta:
        return self.documents.get(rel_path.replace("\\", "/"), DocMeta())


@runtime_checkable
class SourceAdapter(Protocol):
    name: str

    def detect(self, root: Path) -> bool:
        """True se questa cartella è del tipo gestito dall'adapter.

        Deve essere economico e prudente: meglio un falso negativo (si
        procede senza metadati) che un falso positivo (metadati sbagliati)."""
        ...

    def extract(self, root: Path) -> SourceMetadata:
        ...


_REGISTRY: list[SourceAdapter] = []


def register(adapter: SourceAdapter) -> None:
    _REGISTRY.append(adapter)


def detect_source(root: Path) -> SourceMetadata:
    """Primo adapter che riconosce la cartella. Nessuno? Metadati vuoti."""
    for adapter in _REGISTRY:
        try:
            if adapter.detect(root):
                meta = adapter.extract(root)
                log.info(
                    "Adapter «%s»: riconosciuto «%s», %d documenti con metadati",
                    adapter.name, meta.course_title or root.name, len(meta.documents),
                )
                return meta
        except Exception as exc:
            # Un adapter rotto non deve impedire l'ingestione.
            log.warning("Adapter «%s» fallito: %s", adapter.name, exc)
    return SourceMetadata()
