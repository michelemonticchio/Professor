"""Filtri anti-rumore.

Una cartella di materiale reale non contiene solo materiale. Un export di un
sito di corso porta con sé navigazione, loghi, font, librerie JavaScript
vendorizzate; una cartella di appunti porta copie, file temporanei, immagini
di icone. Ingerire tutto significa pagare l'LLM per estrarre concetti da
"Browse Course Material" e ritrovarseli nel grafo.

Tutto qui dentro è indipendente dalla sorgente: nessuna regola sa cosa sia
OCW o Moodle. Le regole specifiche di una piattaforma stanno negli adapter.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# Cartelle di asset: contengono codice, font e immagini di interfaccia, mai
# contenuto didattico. Il confronto è su un componente di percorso esatto,
# non su sottostringa, per non escludere una cartella "Assets di scena".
ASSET_DIRS = {
    "static_shared", "static_resources_shared", "_static", "_assets", "assets",
    "vendor", "vendors", "dist", "build", "_next", "node_modules",
    "mathjax", "katex", "fonts", "webfonts", "icons", "css", "js", "javascript",
    "wp-includes", "wp-content", "site-packages",
}

# Nomi di file che non sono mai materiale di studio.
JUNK_FILENAMES = {
    "robots.txt", "sitemap.xml", "license", "license.txt", "license.md",
    "contributing.md", "changelog.md", "code_of_conduct.md", "authors.md",
    "readme.md", "notice.txt", "copying", "manifest.json", ".ds_store",
}

# Prefisso hash che molti CMS antepongono ai file esportati:
# "00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf" -> "lec_7_2004.pdf"
_HASH_PREFIX = re.compile(r"^[0-9a-f]{8,64}[_-]")
# Suffisso di content-hash tipico dei bundler: "logo.dc6662ab918cec1c2f31.png"
_HASH_INFIX = re.compile(r"\.[0-9a-f]{16,32}(?=\.[a-z0-9]+$)")

# Un'immagine più piccola di così è un'icona, un pulsante o un logo.
MIN_IMAGE_WIDTH = 300
MIN_IMAGE_HEIGHT = 200
MIN_IMAGE_PIXELS = 120_000

# Sotto questa soglia di caratteri unici, una pagina non porta contenuto.
MIN_UNIQUE_CHARS = 400


def is_asset_path(rel_path: str) -> bool:
    parts = {p.lower() for p in re.split(r"[\\/]", rel_path)[:-1]}
    return bool(parts & ASSET_DIRS)


def is_junk_filename(filename: str) -> bool:
    return filename.lower() in JUNK_FILENAMES


def clean_filename(filename: str) -> str:
    """Nome leggibile per le citazioni.

    Una lezione che cita «static_resources/00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf»
    è inutilizzabile: lo studente non sa quale file aprire.
    """
    name = _HASH_PREFIX.sub("", filename)
    name = _HASH_INFIX.sub("", name)
    return name or filename


def image_is_too_small(width: int, height: int) -> bool:
    return (
        width < MIN_IMAGE_WIDTH
        or height < MIN_IMAGE_HEIGHT
        or width * height < MIN_IMAGE_PIXELS
    )


# --------------------------------------------------------------------------
@dataclass
class BoilerplateFilter:
    """Rimuove il template ricorrente da un insieme di pagine.

    Idea: in un sito esportato, ogni pagina ripete intestazione, menu e piè di
    pagina. Le righe di testo che compaiono in quasi tutte le pagine sono
    template per definizione, qualunque sia il sito. Il template si deduce dai
    dati invece di codificarlo, quindi funziona su OCW come su un export
    Moodle o su pagine salvate con wget.

    Serve un minimo di pagine perché la statistica abbia senso: sotto
    `min_pages` il filtro si disattiva da solo e non rimuove niente.
    """

    lines: set[str] = field(default_factory=set)
    n_pages: int = 0
    threshold: float = 0.8
    min_pages: int = 4

    @classmethod
    def from_corpus(
        cls, texts: list[str], threshold: float = 0.8, min_pages: int = 4
    ) -> BoilerplateFilter:
        if len(texts) < min_pages:
            return cls(n_pages=len(texts), threshold=threshold, min_pages=min_pages)

        freq: Counter[str] = Counter()
        for text in texts:
            # set(): una riga ripetuta N volte nella stessa pagina conta una volta,
            # altrimenti un menu lungo falserebbe il conteggio.
            freq.update({ln.strip() for ln in text.split("\n") if ln.strip()})

        cutoff = threshold * len(texts)
        # Le righe molto lunghe si tengono comunque: un paragrafo identico in
        # tutte le pagine è raro, mentre una voce di menu è corta.
        boiler = {ln for ln, c in freq.items() if c >= cutoff and len(ln) < 200}
        return cls(lines=boiler, n_pages=len(texts), threshold=threshold, min_pages=min_pages)

    @property
    def active(self) -> bool:
        return bool(self.lines)

    def remove(self, text: str) -> str:
        if not self.lines:
            return text
        kept = [ln for ln in text.split("\n") if ln.strip() not in self.lines]
        return "\n".join(kept).strip()

    def unique_chars(self, text: str) -> int:
        return len(self.remove(text))

    def is_empty_after_strip(self, text: str) -> bool:
        return self.unique_chars(text) < MIN_UNIQUE_CHARS
