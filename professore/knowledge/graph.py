"""Algoritmi sul grafo dei prerequisiti.

Modulo volutamente puro: nessuna dipendenza da DB o da LLM, così la parte
algoritmica è testabile in isolamento ed è quella che vale la pena discutere
a colloquio.

Il problema: dato un insieme di concetti con archi «A è prerequisito di B»,
produrre una sequenza didattica che non presenti mai un concetto prima dei
suoi prerequisiti. È un ordinamento topologico su DAG — ma il grafo estratto
da un LLM *non* è garantito aciclico, quindi prima va reso tale.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx


@dataclass
class ConceptNode:
    key: str
    name: str
    difficulty: int = 3


@dataclass
class PrereqEdge:
    src: str          # prerequisito
    dst: str          # concetto che lo richiede
    confidence: float = 1.0


@dataclass
class Curriculum:
    order: list[str]
    depth: dict[str, int]
    removed_edges: list[PrereqEdge] = field(default_factory=list)
    components: int = 1


def build_graph(nodes: list[ConceptNode], edges: list[PrereqEdge]) -> nx.DiGraph:
    g = nx.DiGraph()
    for n in nodes:
        g.add_node(n.key, name=n.name, difficulty=n.difficulty)
    for e in edges:
        if e.src == e.dst or e.src not in g or e.dst not in g:
            continue
        # Se lo stesso arco viene proposto più volte, si tiene la confidenza massima.
        if g.has_edge(e.src, e.dst):
            g[e.src][e.dst]["confidence"] = max(g[e.src][e.dst]["confidence"], e.confidence)
        else:
            g.add_edge(e.src, e.dst, confidence=e.confidence)
    return g


def break_cycles(g: nx.DiGraph) -> list[PrereqEdge]:
    """Rende il grafo aciclico rimuovendo il minor numero di archi «deboli».

    Feedback Arc Set minimo è NP-hard: si usa l'euristica greedy standard —
    finché esiste un ciclo, si rimuove l'arco a confidenza più bassa di quel
    ciclo. Gli archi rimossi non vengono buttati: tornano al chiamante e
    finiscono in DB marcati, perché un ciclo è tipicamente il sintomo di una
    definizione circolare nel materiale, ed è un'informazione utile.
    """
    removed: list[PrereqEdge] = []
    while True:
        try:
            cycle = nx.find_cycle(g, orientation="original")
        except nx.NetworkXNoCycle:
            return removed
        u, v, _ = min(cycle, key=lambda e: g[e[0]][e[1]]["confidence"])
        removed.append(PrereqEdge(src=u, dst=v, confidence=g[u][v]["confidence"]))
        g.remove_edge(u, v)


def compute_depth(g: nx.DiGraph) -> dict[str, int]:
    """Profondità = lunghezza del cammino più lungo dalle radici.

    Misura quanta teoria va attraversata prima di arrivare al concetto.
    Richiede un DAG (chiamare prima break_cycles).
    """
    depth = {n: 0 for n in g.nodes}
    for node in nx.topological_sort(g):
        for succ in g.successors(node):
            depth[succ] = max(depth[succ], depth[node] + 1)
    return depth


def sequence(g: nx.DiGraph) -> list[str]:
    """Ordinamento topologico con tie-break didattico.

    Kahn classico lascia libera la scelta fra i nodi «pronti». Qui la scelta
    non è arbitraria: a parità di vincoli si preferisce
      1. il concetto più facile (non si apre con la parte difficile),
      2. quello che sblocca più concetti a valle (massimizza il progresso),
      3. il nome, solo per rendere l'output deterministico e quindi testabile.
    """
    unlocks = {n: len(nx.descendants(g, n)) for n in g.nodes}
    indeg = dict(g.in_degree())
    ready = [n for n, d in indeg.items() if d == 0]
    order: list[str] = []

    def sort_key(n: str) -> tuple:
        return (g.nodes[n].get("difficulty", 3), -unlocks[n], g.nodes[n].get("name", n))

    while ready:
        ready.sort(key=sort_key)
        node = ready.pop(0)
        order.append(node)
        for succ in g.successors(node):
            indeg[succ] -= 1
            if indeg[succ] == 0:
                ready.append(succ)

    if len(order) != g.number_of_nodes():   # difensivo: non deve accadere post break_cycles
        raise RuntimeError("Ordinamento topologico incompleto: il grafo contiene ancora cicli")
    return order


def build_curriculum(nodes: list[ConceptNode], edges: list[PrereqEdge]) -> Curriculum:
    g = build_graph(nodes, edges)
    removed = break_cycles(g)
    return Curriculum(
        order=sequence(g),
        depth=compute_depth(g),
        removed_edges=removed,
        components=nx.number_weakly_connected_components(g) if g.number_of_nodes() else 0,
    )


def prerequisites_of(g: nx.DiGraph, key: str, transitive: bool = False) -> list[str]:
    if key not in g:
        return []
    return sorted(nx.ancestors(g, key)) if transitive else sorted(g.predecessors(key))
