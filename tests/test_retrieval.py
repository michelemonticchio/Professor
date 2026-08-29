"""Test sulla fusione RRF. Non richiede né DB né modello di embedding."""

from professore.retrieval.hybrid import reciprocal_rank_fusion


def row(name, **kw):
    base = {"id": name, "text": f"testo {name}", "source": f"{name}.pdf",
            "page_start": 1, "page_end": 1, "section": None}
    base.update(kw)
    return base


def test_documento_presente_in_entrambe_le_liste_vince():
    dense = [row("a"), row("b"), row("c")]
    lexical = [row("c"), row("d"), row("a")]
    fused = reciprocal_rank_fusion(dense, lexical)
    # 'a' è 1° e 3°, 'c' è 3° e 1°: entrambi battono chi compare in una sola lista.
    assert {fused[0].chunk_id, fused[1].chunk_id} == {"a", "c"}
    assert fused[-1].chunk_id in {"b", "d"}


def test_unione_dei_risultati():
    fused = reciprocal_rank_fusion([row("a")], [row("b")])
    assert {h.chunk_id for h in fused} == {"a", "b"}


def test_punteggi_ordinati_decrescenti():
    fused = reciprocal_rank_fusion([row(x) for x in "abcde"], [row(x) for x in "edcba"])
    scores = [h.score for h in fused]
    assert scores == sorted(scores, reverse=True)


def test_traccia_la_provenienza_dei_rank():
    fused = reciprocal_rank_fusion([row("a")], [row("a")])
    assert fused[0].dense_rank == 1 and fused[0].lexical_rank == 1


def test_lista_vuota():
    assert reciprocal_rank_fusion([], []) == []


def test_k_alto_appiattisce_le_differenze():
    dense = [row(x) for x in "abc"]
    stretto = reciprocal_rank_fusion(dense, [], k=1)
    largo = reciprocal_rank_fusion(dense, [], k=1000)
    delta_stretto = stretto[0].score - stretto[-1].score
    delta_largo = largo[0].score - largo[-1].score
    assert delta_stretto > delta_largo


def test_citazione_formattata():
    fused = reciprocal_rank_fusion([row("a", page_start=12, page_end=12)], [])
    assert fused[0].citation == "a.pdf, p. 12"
    fused = reciprocal_rank_fusion([row("b", page_start=3, page_end=5)], [])
    assert fused[0].citation == "b.pdf, pp. 3-5"
