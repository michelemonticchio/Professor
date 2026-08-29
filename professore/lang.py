"""Mappa la lingua del corso alle impostazioni dipendenti dalla lingua.

Il campo `Course.language` esisteva ma non veniva usato da nessuna parte: la
ricerca full-text girava sempre con la configurazione italiana e l'OCR sempre
con `ita+eng`. Su un corso in inglese — il caso più comune per il materiale
universitario — significa stemming e stopword sbagliati, quindi retrieval
lessicale degradato in modo silenzioso.
"""
from __future__ import annotations

# Configurazioni di ricerca testuale disponibili in una installazione
# PostgreSQL standard. 'simple' non fa stemming né stopword: è il ripiego
# corretto per una lingua non supportata o per corpus multilingua.
_PG_CONFIG = {
    "it": "italian", "en": "english", "fr": "french", "de": "german",
    "es": "spanish", "pt": "portuguese", "nl": "dutch", "ru": "russian",
    "sv": "swedish", "no": "norwegian", "da": "danish", "fi": "finnish",
    "tr": "turkish", "hu": "hungarian", "ro": "romanian", "el": "greek",
}

# Codici a tre lettere di Tesseract.
_TESSERACT = {
    "it": "ita", "en": "eng", "fr": "fra", "de": "deu", "es": "spa",
    "pt": "por", "nl": "nld", "ru": "rus", "el": "ell", "tr": "tur",
}


def normalize(language: str | None) -> str:
    """"IT", "it-IT", "italiano" -> "it"."""
    if not language:
        return "it"
    code = language.strip().lower().replace("_", "-").split("-")[0]
    aliases = {"italiano": "it", "inglese": "en", "english": "en", "italian": "it"}
    return aliases.get(code, code)[:2]


def pg_text_config(language: str | None) -> str:
    return _PG_CONFIG.get(normalize(language), "simple")


def ocr_lang(language: str | None) -> str:
    """Lingua per Tesseract, sempre con l'inglese come seconda.

    Il materiale tecnico è pieno di termini, sigle e didascalie in inglese
    anche quando il corso è in un'altra lingua."""
    primary = _TESSERACT.get(normalize(language), "eng")
    return primary if primary == "eng" else f"{primary}+eng"
