"""Test sui filtri anti-rumore.

I casi riproducono ciò che si trova davvero in un export di sito di corso:
cartelle di asset, file di servizio, nomi con prefisso hash, pagine di sola
navigazione.
"""
from professore.ingestion.noise import (
    BoilerplateFilter,
    clean_filename,
    image_is_too_small,
    is_asset_path,
    is_junk_filename,
)


def test_riconosce_le_cartelle_di_asset():
    assert is_asset_path("static_shared/mathjax/CONTRIBUTING.md")
    assert is_asset_path("site/assets/js/app.js")
    assert is_asset_path("node_modules/foo/readme.txt")


def test_non_scarta_contenuto_vero():
    assert not is_asset_path("resources/lec_7_2004/index.html")
    assert not is_asset_path("Capitolo 3/appunti.md")
    # Il confronto è su componenti esatti: una cartella che *contiene* la
    # parola non deve bastare a scartarla.
    assert not is_asset_path("Assets di scena/teatro.pdf")


def test_la_cartella_finale_non_conta():
    # L'ultimo componente è il nome del file, non una cartella.
    assert not is_asset_path("css")


def test_file_di_servizio():
    assert is_junk_filename("robots.txt")
    assert is_junk_filename("CONTRIBUTING.md")
    assert is_junk_filename("LICENSE")
    assert not is_junk_filename("lezione1.md")


def test_pulizia_prefisso_hash():
    assert clean_filename("00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf") == "lec_7_2004.pdf"
    assert clean_filename("ocw_logo_white.dc6662ab918cec1c2f31.png") == "ocw_logo_white.png"
    assert clean_filename("Analisi 1 - cap 3.pdf") == "Analisi 1 - cap 3.pdf"


def test_pulizia_non_svuota_mai_il_nome():
    assert clean_filename("abcdef1234567890_") != ""


def test_soglia_immagini():
    assert image_is_too_small(24, 24)           # icona
    assert image_is_too_small(800, 40)          # banner sottile
    assert not image_is_too_small(1024, 768)    # figura


# ---------------------------------------------------------------- boilerplate
NAV = "Home\nCorsi\nCerca\nAccedi"


def pagina(corpo: str) -> str:
    return f"{NAV}\n{corpo}"


def test_deduce_il_template_ricorrente():
    pagine = [pagina(f"Contenuto unico della pagina {i}") for i in range(10)]
    bf = BoilerplateFilter.from_corpus(pagine)
    assert bf.active
    assert "Home" in bf.lines and "Accedi" in bf.lines
    assert bf.remove(pagine[0]) == "Contenuto unico della pagina 0"


def test_si_disattiva_con_poche_pagine():
    """Sotto la soglia minima la statistica non è affidabile: meglio non
    rimuovere niente che rimuovere contenuto vero."""
    bf = BoilerplateFilter.from_corpus([pagina("a"), pagina("b")])
    assert not bf.active
    assert bf.remove(pagine := pagina("a")) == pagine


def test_le_righe_lunghe_non_sono_boilerplate():
    """Un paragrafo identico in tutte le pagine è raro; una voce di menu è
    corta. La lunghezza protegge il contenuto da falsi positivi."""
    paragrafo = "Questo è un paragrafo di contenuto lungo che per qualche motivo compare su tutte le pagine del sito e non deve essere rimosso perché porta informazione. " * 2
    pagine = [f"{NAV}\n{paragrafo}\nunico {i}" for i in range(10)]
    bf = BoilerplateFilter.from_corpus(pagine)
    assert paragrafo.strip() not in bf.lines
    assert paragrafo.strip() in bf.remove(pagine[0])


def test_riga_ripetuta_nella_stessa_pagina_non_falsa_il_conteggio():
    pagine = ["menu\nmenu\nmenu\ntesto unico " + str(i) for i in range(10)]
    pagine.append("testo diverso senza quella riga")
    bf = BoilerplateFilter.from_corpus(pagine, threshold=0.95)
    assert "menu" not in bf.lines      # 10 pagine su 11 = 0.91 < 0.95


def test_pagina_di_sola_navigazione_viene_riconosciuta():
    pagine = [pagina(f"corpo lungo e diverso numero {i} " * 30) for i in range(8)]
    bf = BoilerplateFilter.from_corpus(pagine)
    assert bf.is_empty_after_strip(NAV)
    assert not bf.is_empty_after_strip(pagine[0])


def test_corpus_vuoto():
    bf = BoilerplateFilter.from_corpus([])
    assert not bf.active and bf.remove("qualcosa") == "qualcosa"
