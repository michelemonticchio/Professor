"""Test sulla verifica delle citazioni: è il controllo anti-allucinazione,
quindi deve essere il pezzo più testato del motore didattico."""
import uuid

from professore.retrieval.hybrid import Hit
from professore.teaching.lesson import check_grounding


def hits(n):
    return [
        Hit(chunk_id=uuid.uuid4(), text="fonte", source=f"doc{i}.pdf",
            page_start=i, page_end=i, section=None, score=1.0)
        for i in range(1, n + 1)
    ]


LUNGO = "Questo è un paragrafo di contenuto sufficientemente lungo da essere valutato. " * 4


def test_lezione_ben_citata():
    body = f"{LUNGO} [S1]\n\n{LUNGO} [S2]"
    r = check_grounding(body, hits(2))
    assert r.marker_validity == 1.0
    assert r.citation_density == 1.0
    assert r.coverage == 1.0


def test_rileva_una_fonte_inventata():
    body = f"{LUNGO} [S1]\n\n{LUNGO} [S9]"
    r = check_grounding(body, hits(2))
    assert r.invalid_markers == [9]
    assert r.marker_validity == 0.5


def test_paragrafi_senza_citazione_abbassano_la_densita():
    body = f"{LUNGO} [S1]\n\n{LUNGO}"
    r = check_grounding(body, hits(1))
    assert r.citation_density == 0.5


def test_titoli_e_codice_non_contano_come_paragrafi():
    body = "## Titolo\n\n```python\nprint('ciao mondo, questo blocco è lungo abbastanza da contare')\n```\n\n" + LUNGO + " [S1]"
    r = check_grounding(body, hits(1))
    assert r.total_paragraphs == 1
    assert r.citation_density == 1.0


def test_lezione_senza_citazioni():
    r = check_grounding(LUNGO, hits(3))
    assert r.total_markers == 0
    assert r.coverage == 0.0
    assert r.citation_density == 0.0
    # Nessun marcatore inventato: la validità resta 1, ma lo score crolla
    # grazie agli altri due termini.
    assert r.score < 0.6


def test_score_penalizza_le_invenzioni_piu_della_scarsa_densita():
    inventa = check_grounding(f"{LUNGO} [S1]\n\n{LUNGO} [S99]", hits(2))
    poco_denso = check_grounding(f"{LUNGO} [S1]\n\n{LUNGO}", hits(2))
    assert inventa.score < poco_denso.score


def test_copertura_parziale_delle_fonti():
    r = check_grounding(f"{LUNGO} [S1] [S1]", hits(4))
    assert r.cited_sources == 1
    assert r.coverage == 0.25
