"""La lingua del corso deve arrivare a Postgres e a Tesseract."""
from professore.lang import normalize, ocr_lang, pg_text_config


def test_normalizza_le_varianti():
    assert normalize("IT") == "it"
    assert normalize("en-US") == "en"
    assert normalize("italiano") == "it"
    assert normalize(None) == "it"


def test_configurazione_postgres():
    assert pg_text_config("it") == "italian"
    assert pg_text_config("en-GB") == "english"


def test_lingua_non_supportata_usa_simple():
    """'simple' non fa stemming: è il ripiego corretto, non un errore."""
    assert pg_text_config("zh") == "simple"


def test_ocr_aggiunge_sempre_inglese():
    assert ocr_lang("it") == "ita+eng"
    assert ocr_lang("de") == "deu+eng"


def test_ocr_inglese_non_si_duplica():
    assert ocr_lang("en") == "eng"
