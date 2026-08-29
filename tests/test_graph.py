"""Test sugli algoritmi del curriculum. Nessun DB, nessuna rete."""
import networkx as nx
import pytest

from professore.knowledge.graph import (
    ConceptNode,
    PrereqEdge,
    break_cycles,
    build_curriculum,
    build_graph,
    compute_depth,
    prerequisites_of,
    sequence,
)


def nodes(*specs):
    return [ConceptNode(key=k, name=k, difficulty=d) for k, d in specs]


def test_ordine_rispetta_i_prerequisiti():
    c = build_curriculum(
        nodes(("limiti", 2), ("derivate", 3), ("integrali", 4)),
        [PrereqEdge("limiti", "derivate"), PrereqEdge("derivate", "integrali")],
    )
    assert c.order == ["limiti", "derivate", "integrali"]


def test_tie_break_preferisce_il_concetto_piu_facile():
    # Due radici indipendenti: prima la meno difficile.
    c = build_curriculum(nodes(("difficile", 5), ("facile", 1)), [])
    assert c.order == ["facile", "difficile"]


def test_tie_break_preferisce_chi_sblocca_di_piu():
    # Stessa difficoltà: vince il concetto con più discendenti.
    edges = [PrereqEdge("hub", "a"), PrereqEdge("hub", "b"), PrereqEdge("hub", "c")]
    c = build_curriculum(nodes(("hub", 3), ("solo", 3), ("a", 3), ("b", 3), ("c", 3)), edges)
    assert c.order[0] == "hub"


def test_ordine_deterministico():
    ns = nodes(("a", 3), ("b", 3), ("c", 3))
    e = [PrereqEdge("a", "c")]
    assert build_curriculum(ns, e).order == build_curriculum(ns, e).order


def test_rompe_i_cicli_sull_arco_meno_affidabile():
    g = build_graph(
        nodes(("a", 3), ("b", 3), ("c", 3)),
        [PrereqEdge("a", "b", 0.9), PrereqEdge("b", "c", 0.9), PrereqEdge("c", "a", 0.3)],
    )
    removed = break_cycles(g)
    assert len(removed) == 1
    assert (removed[0].src, removed[0].dst) == ("c", "a")
    assert nx.is_directed_acyclic_graph(g)


def test_curriculum_completo_anche_con_cicli():
    c = build_curriculum(
        nodes(("x", 2), ("y", 2), ("z", 2)),
        [PrereqEdge("x", "y", 0.9), PrereqEdge("y", "z", 0.8), PrereqEdge("z", "x", 0.4)],
    )
    assert sorted(c.order) == ["x", "y", "z"]
    assert len(c.removed_edges) == 1


def test_autoanello_e_archi_verso_nodi_inesistenti_ignorati():
    g = build_graph(nodes(("a", 3)), [PrereqEdge("a", "a"), PrereqEdge("a", "fantasma")])
    assert g.number_of_edges() == 0


def test_arco_duplicato_tiene_la_confidenza_massima():
    g = build_graph(nodes(("a", 1), ("b", 1)), [PrereqEdge("a", "b", 0.4), PrereqEdge("a", "b", 0.95)])
    assert g["a"]["b"]["confidence"] == 0.95


def test_profondita_e_cammino_piu_lungo():
    g = build_graph(
        nodes(("a", 1), ("b", 1), ("c", 1), ("d", 1)),
        [PrereqEdge("a", "b"), PrereqEdge("b", "d"), PrereqEdge("a", "c"), PrereqEdge("c", "d")],
    )
    depth = compute_depth(g)
    assert depth["a"] == 0 and depth["d"] == 2


def test_prerequisiti_transitivi():
    g = build_graph(
        nodes(("a", 1), ("b", 1), ("c", 1)),
        [PrereqEdge("a", "b"), PrereqEdge("b", "c")],
    )
    assert prerequisites_of(g, "c") == ["b"]
    assert prerequisites_of(g, "c", transitive=True) == ["a", "b"]


def test_sequence_esplode_se_restano_cicli():
    g = build_graph(nodes(("a", 1), ("b", 1)), [PrereqEdge("a", "b"), PrereqEdge("b", "a")])
    with pytest.raises(RuntimeError):
        sequence(g)


def test_grafo_vuoto():
    c = build_curriculum([], [])
    assert c.order == [] and c.components == 0


def test_scala_su_grafo_grande():
    ns = nodes(*[(f"c{i}", (i % 5) + 1) for i in range(300)])
    edges = [PrereqEdge(f"c{i}", f"c{i + 1}", 0.9) for i in range(299)]
    c = build_curriculum(ns, edges)
    assert c.order[0] == "c0" and len(c.order) == 300 and c.depth["c299"] == 299
