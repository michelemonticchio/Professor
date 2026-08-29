"""Test sulla selezione delle pagine da mandare al riconoscitore di formule.

Le soglie sono calibrate sui 30 PDF del corso MIT 6.551J (334 pagine):
densità mediana per documento 0.018, lezioni più matematiche fino a 0.18.
"""
from professore.ingestion.formulas import (
    DEFAULT_THRESHOLD,
    math_density,
    merge_recognized,
    page_needs_recognition,
    select_pages,
)

PROSA = (
    "Il suono si propaga nello spazio come un'onda di pressione. La velocità "
    "di propagazione dipende dal mezzo attraversato e dalla sua temperatura, "
    "e non dalla intensità della sorgente che lo ha generato."
)
FORMULE = (
    "L'impedenza caratteristica vale Z_0 = sqrt(L/C), mentre H(s) = 1/(1+sRC). "
    "Con ω = 2πf e θ = ωt + φ si ottiene x(t) = A·cos(θ), dove ∂p/∂t ≈ 0."
)


def test_prosa_ha_densita_bassa():
    assert math_density(PROSA) < 0.02


def test_formule_hanno_densita_alta():
    assert math_density(FORMULE) > DEFAULT_THRESHOLD


def test_testo_corto_non_viene_valutato():
    assert math_density("x = 1") == 0.0


def test_stringa_vuota():
    assert math_density("") == 0.0


def test_latex_gia_presente_pesa_molto():
    assert math_density(r"Si dimostra che \frac{a}{b} = \sum_{i=1}^{n} \alpha_i \partial x " * 3) > 0.05


def test_pagina_grafica_senza_testo_viene_selezionata():
    """Poca testo più immagini: o è una scansione o è una figura con formule.
    In entrambi i casi il testo estratto non serve."""
    assert page_needs_recognition("Figura 5.", n_images=3)
    assert not page_needs_recognition("Figura 5.", n_images=0)


def test_pagina_di_sola_prosa_non_viene_selezionata():
    assert not page_needs_recognition(PROSA, n_images=1)


def test_selezione_ordinata_e_limitata():
    pagine = [PROSA, FORMULE, PROSA, FORMULE + " ∫∑√≈≤≥ " * 5]
    scelte = select_pages(pagine, [0] * 4, max_pages=1)
    assert scelte == [3]          # la più densa


def test_selezione_restituisce_indici_ordinati():
    pagine = [FORMULE, PROSA, FORMULE, FORMULE]
    assert select_pages(pagine, [0] * 4) == [0, 2, 3]


def test_nessuna_pagina_da_riconoscere():
    assert select_pages([PROSA, PROSA], [0, 0]) == []


# ---------------------------------------------------------------- merge
def test_merge_accetta_latex_valido():
    plain = "Si ottiene x uguale a 1 diviso 2 " * 10
    latex = r"Si ottiene $x = \frac{1}{2}$ " * 10
    assert merge_recognized(plain, latex) == latex.strip()


def test_merge_rifiuta_output_senza_matematica():
    plain = "testo originale"
    assert merge_recognized(plain, "testo riscritto senza formule") == plain


def test_merge_conserva_il_testo_se_il_modello_ha_troncato():
    plain = "contenuto lungo della pagina " * 30
    latex = r"$\alpha$"
    out = merge_recognized(plain, latex)
    assert plain in out and latex in out


def test_merge_su_output_vuoto():
    assert merge_recognized("originale", "") == "originale"
