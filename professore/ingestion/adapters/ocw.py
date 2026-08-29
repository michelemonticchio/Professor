"""Adapter per gli export di MIT OpenCourseWare.

Un corso OCW scaricato è un sito statico. Il contenuto vero sta in una manciata
di PDF con nomi illeggibili in `static_resources/`, mentre titoli e descrizioni
— scritti dal docente — stanno in file `data.json` sparsi sotto `resources/`.

Esempio concreto (6.551J Acoustics of Speech and Hearing):

    static_resources/00610bbb35656bb99990aa06a6b78205_lec_7_2004.pdf
    resources/lec_7_2004/data.json
        title:       "lec_7_2004.pdf"
        description: "This resource includes: Circuit Descriptions of a Real
                      Acoustic System, Acoustic Element Values and Physics
                      Two Terminal Elements."

Quella descrizione è di fatto un elenco di concetti già compilato: vale più
di quanto si riesca a inferire dal PDF, e costa zero.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from professore.ingestion.adapters.base import DocMeta, SourceMetadata, register

# I nomi delle risorse dicono il tipo, e il tipo serve alla didattica:
# un problem set non va insegnato come una lezione.
_KIND_PATTERNS = [
    (re.compile(r"lec|lecture|notes", re.I), "lezione"),
    (re.compile(r"prob[_-]?set|assignment|homework|hw\d", re.I), "esercizi"),
    (re.compile(r"lab", re.I), "laboratorio"),
    (re.compile(r"quiz|exam|midterm|final", re.I), "esame"),
    (re.compile(r"syllabus|calendar", re.I), "programma"),
]

# "lec_7_2004" -> 7 ; "prob_set_3" -> 3
_NUM = re.compile(r"(?:lec|lecture|prob[_-]?set|lab|quiz)[_-]?(\d+)", re.I)


def _kind_of(name: str) -> str:
    for pattern, kind in _KIND_PATTERNS:
        if pattern.search(name):
            return kind
    return "altro"


def _pretty_title(stem: str) -> str:
    """"lec_7_2004" -> "Lecture 7 (2004)" ; "prob_set_3" -> "Problem set 3"."""
    s = stem.replace(".pdf", "")
    year = ""
    m = re.search(r"[_-](19|20)\d{2}$", s)
    if m:
        year = f" ({m.group(0)[1:]})"
        s = s[: m.start()]
    s = s.replace("_", " ").replace("-", " ").strip()
    s = re.sub(r"^lec\b", "Lecture", s, flags=re.I)
    s = re.sub(r"^prob set\b", "Problem set", s, flags=re.I)
    return s[:1].upper() + s[1:] + year


class OCWAdapter:
    name = "mit-ocw"

    def detect(self, root: Path) -> bool:
        # Tre segnali insieme: un data.json di corso con i campi giusti,
        # la cartella dei file statici e quella delle risorse. Uno solo
        # non basterebbe, "data.json" è un nome troppo comune.
        data = root / "data.json"
        if not (data.is_file() and (root / "static_resources").is_dir()):
            return False
        try:
            payload = json.loads(data.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, OSError):
            return False
        return "course_title" in payload and "site_uid" in payload

    def extract(self, root: Path) -> SourceMetadata:
        course = json.loads((root / "data.json").read_text(encoding="utf-8", errors="replace"))
        meta = SourceMetadata(
            adapter=self.name,
            course_title=course.get("course_title", ""),
            course_description=(course.get("course_description") or "").strip(),
        )

        # Indice dei file reali per nome «pulito»: static_resources contiene
        # <hash>_<nome>.pdf, e il sidecar cita solo <nome>.pdf.
        by_name: dict[str, str] = {}
        static_dir = root / "static_resources"
        if static_dir.is_dir():
            for path in static_dir.iterdir():
                if not path.is_file():
                    continue
                stem = re.sub(r"^[0-9a-f]{8,64}[_-]", "", path.name)
                by_name.setdefault(stem.lower(), str(path.relative_to(root)).replace("\\", "/"))

        for sidecar in sorted(root.glob("resources/*/data.json")):
            try:
                payload = json.loads(sidecar.read_text(encoding="utf-8", errors="replace"))
            except (json.JSONDecodeError, OSError):
                continue

            filename = Path(payload.get("file", "") or payload.get("title", "")).name
            if not filename:
                continue
            # Il campo `file` porta il percorso pubblico, che include il prefisso
            # hash; il campo `title` di solito no. Si normalizzano entrambi.
            filename = re.sub(r"^[0-9a-f]{8,64}[_-]", "", filename)
            rel = by_name.get(filename.lower())
            if rel is None:
                continue

            slug = sidecar.parent.name
            num = _NUM.search(slug)
            meta.documents[rel] = DocMeta(
                title=_pretty_title(payload.get("title") or slug),
                description=_clean_description(payload.get("description", "")),
                kind=_kind_of(slug),
                order_hint=int(num.group(1)) if num else None,
            )
        return meta


def _clean_description(text: str) -> str:
    text = (text or "").strip()
    # Formula ricorrente di OCW, senza informazione.
    text = re.sub(r"^this resource (?:includes|contains)\s*:?\s*", "", text, flags=re.I)
    return text.strip()


register(OCWAdapter())
