"""Test sul modello dello studente."""
import pytest

from professore.student.bkt import BKTParams, bkt_update, guess_rate, sm2_schedule


def test_risposta_corretta_aumenta_la_stima():
    assert bkt_update(0.3, True) > 0.3


def test_risposta_sbagliata_la_riduce():
    # Il termine di apprendimento attenua, ma il saldo resta negativo.
    assert bkt_update(0.8, False) < 0.8


def test_converge_verso_uno_con_risposte_corrette():
    p = 0.15
    for _ in range(12):
        p = bkt_update(p, True)
    assert p > 0.95


def test_resta_nell_intervallo_di_probabilita():
    p = 0.5
    for correct in [True, False] * 30:
        p = bkt_update(p, correct)
        assert 0.0 <= p <= 1.0


def test_indovinare_facile_fa_salire_meno():
    """Con guess alto (vero/falso) una risposta giusta è meno informativa."""
    facile = bkt_update(0.3, True, BKTParams(p_guess=0.5))
    difficile = bkt_update(0.3, True, BKTParams(p_guess=0.05))
    assert difficile > facile


def test_guess_rate_per_tipo_di_domanda():
    assert guess_rate("vero_falso", 3) > guess_rate("scelta_multipla", 3) > guess_rate("aperta", 3)


def test_guess_rate_scende_con_la_difficolta():
    assert guess_rate("scelta_multipla", 5) < guess_rate("scelta_multipla", 1)


def test_certezza_quasi_totale_e_stabile():
    assert bkt_update(0.999, True) >= 0.999


@pytest.mark.parametrize("p", [0.0, 1.0])
def test_estremi_non_esplodono(p):
    assert 0.0 <= bkt_update(p, True) <= 1.0
    assert 0.0 <= bkt_update(p, False) <= 1.0


def test_sm2_azzera_dopo_un_errore():
    interval, _ = sm2_schedule(30.0, 2.5, score=0.2)
    assert interval < 1


def test_sm2_allunga_dopo_successi():
    i1, e1 = sm2_schedule(0.0, 2.5, 1.0)
    i2, e2 = sm2_schedule(i1, e1, 1.0)
    i3, _ = sm2_schedule(i2, e2, 1.0)
    assert i1 < i2 < i3


def test_sm2_ease_non_scende_sotto_il_minimo():
    ease = 2.5
    for _ in range(20):
        _, ease = sm2_schedule(1.0, ease, 0.0)
    assert ease >= 1.3
