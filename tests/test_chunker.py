"""Test sul chunking. Il numero di pagina deve sopravvivere fino al chunk:
è ciò che rende verificabile una citazione."""
from professore.ingestion.chunker import chunk_pages
from professore.ingestion.parsers import Page


def page(n, text, section=None):
    return Page(number=n, text=text, section=section)


def test_chunk_vuoto_su_pagine_vuote():
    assert chunk_pages([page(1, "   \n\n  ")]) == []


def test_traccia_le_pagine():
    pages = [page(i, f"Paragrafo della pagina {i}. " * 40) for i in range(1, 6)]
    chunks = chunk_pages(pages)
    assert chunks
    assert chunks[0].page_start == 1
    assert max(c.page_end for c in chunks) == 5


def test_non_unisce_sezioni_diverse():
    pages = [
        page(1, "Testo del primo capitolo. " * 10, section="Capitolo 1"),
        page(2, "Testo del secondo capitolo. " * 10, section="Capitolo 2"),
    ]
    for c in chunk_pages(pages):
        assert c.section in {"Capitolo 1", "Capitolo 2"}
    sezioni = {c.section for c in chunk_pages(pages)}
    assert sezioni == {"Capitolo 1", "Capitolo 2"}


def test_blocco_enorme_viene_spezzato():
    chunks = chunk_pages([page(1, "x" * 40000)])
    assert len(chunks) > 1
    assert all(c.n_tokens < 2000 for c in chunks)


def test_ricompone_le_parole_sillabate():
    testo = "La distribu-\nzione normale è simmetrica.\n\n" + "Altro testo. " * 30
    chunks = chunk_pages([page(1, testo)])
    assert "distribuzione" in chunks[0].text
    assert "distribu-" not in chunks[0].text


def test_ordinali_progressivi():
    chunks = chunk_pages([page(i, "Contenuto vario. " * 60) for i in range(1, 8)])
    assert [c.ord for c in chunks] == list(range(len(chunks)))


def test_overlap_fra_chunk_consecutivi():
    pages = [page(1, "\n\n".join(f"Paragrafo numero {i} con contenuto sufficiente. " * 8 for i in range(40)))]
    chunks = chunk_pages(pages)
    assert len(chunks) > 1
    # L'ultimo pezzo del primo chunk deve ricomparire nel secondo.
    coda = chunks[0].text.split("\n\n")[-1]
    assert coda in chunks[1].text
