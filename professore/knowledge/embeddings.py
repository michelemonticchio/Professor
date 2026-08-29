"""Embedding locali con sentence-transformers.

Modello: intfloat/multilingual-e5-base. Scelto perché (a) è multilingua e
regge bene l'italiano accademico, (b) gira in CPU a velocità accettabile,
(c) nessuna chiamata di rete, quindi nessun costo per pagina indicizzata e
nessun dato di studio che esce dalla macchina.

e5 richiede i prefissi "query:" e "passage:": senza, la qualità del retrieval
cala parecchio. È l'errore più comune con questa famiglia di modelli.
"""
from __future__ import annotations

import logging
import threading

import numpy as np

from professore.config import get_settings

log = logging.getLogger(__name__)
settings = get_settings()

_model = None
_lock = threading.Lock()


def get_model():
    """Caricamento lazy e thread-safe: il modello pesa ~1 GB in RAM e non
    deve essere caricato all'import (rallenterebbe ogni comando CLI)."""
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer

                log.info("Carico il modello di embedding %s", settings.embedding_model)
                _model = SentenceTransformer(
                    settings.embedding_model, device=settings.embedding_device
                )
    return _model


def embed_passages(texts: list[str], batch_size: int = 32) -> np.ndarray:
    if not texts:
        return np.zeros((0, settings.embedding_dim), dtype=np.float32)
    prefixed = [f"passage: {t}" for t in texts]
    return get_model().encode(
        prefixed, batch_size=batch_size, normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    ).astype(np.float32)


def embed_query(text: str) -> np.ndarray:
    return get_model().encode(
        f"query: {text}", normalize_embeddings=True, convert_to_numpy=True
    ).astype(np.float32)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Per vettori già normalizzati è il prodotto scalare."""
    return float(np.dot(a, b))
