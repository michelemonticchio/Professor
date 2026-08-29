"""Listino prezzi per il calcolo del costo.

Valori in USD per milione di token. Da riverificare sulla pagina prezzi di
Anthropic: sono parametri di configurazione, non costanti fisiche.
"""
from __future__ import annotations

# (input, output)
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5":              (15.00, 75.00),
    "claude-sonnet-5":            (3.00, 15.00),
    "claude-haiku-4-5-20251001":  (1.00, 5.00),
}
DEFAULT = (3.00, 15.00)

# Moltiplicatori del prompt caching rispetto al prezzo di input.
CACHE_WRITE_MULT = 1.25   # scrivere in cache costa il 25% in più
CACHE_READ_MULT = 0.10    # rileggerla costa un decimo


def estimate_cost(model: str, inp: int, out: int, cache_read: int = 0, cache_write: int = 0) -> float:
    p_in, p_out = PRICES.get(model, DEFAULT)
    return (
        inp * p_in
        + out * p_out
        + cache_write * p_in * CACHE_WRITE_MULT
        + cache_read * p_in * CACHE_READ_MULT
    ) / 1_000_000
