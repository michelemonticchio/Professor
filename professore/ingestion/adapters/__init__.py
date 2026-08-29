"""Registrazione degli adapter disponibili.

L'import ha l'effetto collaterale di registrare: importare questo package
è sufficiente perché `detect_source` li veda tutti.
"""
from professore.ingestion.adapters import ocw  # noqa: F401  (registra OCWAdapter)
from professore.ingestion.adapters.base import (
    DocMeta,
    SourceAdapter,
    SourceMetadata,
    detect_source,
    register,
)

__all__ = ["DocMeta", "SourceAdapter", "SourceMetadata", "detect_source", "register"]
