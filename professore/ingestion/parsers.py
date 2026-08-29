"""Parser multi-formato.

Ogni parser restituisce una lista di `Page`. Il numero di pagina non è un
dettaglio estetico: è ciò che rende una citazione verificabile dallo studente,
quindi viene propagato fino alla lezione finale.
"""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from pathlib import Path

from professore.config import get_settings
from professore.ingestion import formulas
from professore.ingestion.noise import image_is_too_small

log = logging.getLogger(__name__)
settings = get_settings()

SUPPORTED = {".pdf", ".docx", ".pptx", ".md", ".markdown", ".txt", ".html", ".htm",
             ".png", ".jpg", ".jpeg", ".tiff", ".bmp"}

# Sotto questa soglia di caratteri estratti, una pagina PDF è quasi certamente
# una scansione: si tenta l'OCR.
OCR_TRIGGER_CHARS = 80


@dataclass
class ParseOptions:
    """Parametri che dipendono dal corso, non dall'installazione.

    Passarli esplicitamente invece di leggerli da un global rende i parser
    testabili e permette a corsi in lingue diverse di convivere nello stesso
    database."""

    ocr_lang: str = "eng"
    recognizer: object | None = None          # FormulaRecognizer | None
    formula_threshold: float = formulas.DEFAULT_THRESHOLD
    formula_max_pages: int = 40
    render_dpi: int = 200


DEFAULT_OPTIONS = ParseOptions()


@dataclass
class Page:
    number: int
    text: str
    section: str | None = None


@dataclass
class ParsedDoc:
    pages: list[Page] = field(default_factory=list)
    used_ocr: bool = False
    used_formula_ocr: bool = False

    @property
    def n_pages(self) -> int:
        return len(self.pages)

    @property
    def total_chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


class UnsupportedFormat(Exception):
    pass


# --------------------------------------------------------------------------
def _ocr_image(img_bytes: bytes, lang: str = "eng") -> str:
    if not settings.ocr_enabled:
        return ""
    try:
        import pytesseract
        from PIL import Image

        return pytesseract.image_to_string(Image.open(io.BytesIO(img_bytes)), lang=lang)
    except Exception as exc:  # tesseract mancante o immagine illeggibile
        log.warning("OCR fallito: %s", exc)
        return ""


def parse_pdf(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    import pymupdf

    doc = ParsedDoc()
    with pymupdf.open(path) as pdf:
        # I bookmark, se presenti, danno la struttura dei capitoli gratis.
        toc = {lvl_page: title for _lvl, title, lvl_page in pdf.get_toc() or []}
        current_section: str | None = None
        n_images: list[int] = []

        for i, page in enumerate(pdf, start=1):
            text = page.get_text("text").strip()
            if len(text) < OCR_TRIGGER_CHARS:
                pix = page.get_pixmap(dpi=opts.render_dpi)
                ocr_text = _ocr_image(pix.tobytes("png"), opts.ocr_lang).strip()
                if len(ocr_text) > len(text):
                    text, doc.used_ocr = ocr_text, True
            if i in toc:
                current_section = toc[i]
            n_images.append(len(page.get_images()))
            doc.pages.append(Page(number=i, text=text, section=current_section))

        # Seconda passata, solo sulle pagine che valgono il costo del modello
        # vision: renderizzare e riconoscere tutto sarebbe insostenibile.
        if opts.recognizer is not None:
            targets = formulas.select_pages(
                [p.text for p in doc.pages], n_images,
                threshold=opts.formula_threshold, max_pages=opts.formula_max_pages,
            )
            if targets:
                log.info(
                    "%s: riconoscimento formule su %d/%d pagine",
                    path.name, len(targets), len(doc.pages),
                )
            for idx in targets:
                try:
                    pix = pdf[idx].get_pixmap(dpi=opts.render_dpi)
                    recognized = opts.recognizer.recognize(pix.tobytes("png"))
                    doc.pages[idx].text = formulas.merge_recognized(
                        doc.pages[idx].text, recognized
                    )
                    doc.used_formula_ocr = True
                except Exception as exc:
                    log.warning("Riconoscimento formule fallito a p.%d di %s: %s",
                                idx + 1, path.name, exc)
    return doc


def parse_docx(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    import docx

    d = docx.Document(str(path))
    doc = ParsedDoc()
    buf: list[str] = []
    section: str | None = None
    page_no = 1

    def flush() -> None:
        nonlocal buf, page_no
        if buf:
            doc.pages.append(Page(number=page_no, text="\n".join(buf), section=section))
            page_no += 1
            buf = []

    for para in d.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        # Word non espone i salti pagina reali: si segmenta sugli heading,
        # che per la citazione sono un riferimento più utile del numero di pagina.
        if para.style.name.startswith("Heading"):
            flush()
            section = txt
        buf.append(txt)
    flush()

    for table in d.tables:
        rows = [" | ".join(c.text.strip() for c in r.cells) for r in table.rows]
        if any(rows):
            doc.pages.append(Page(number=page_no, text="\n".join(rows), section=section))
            page_no += 1
    return doc


def parse_pptx(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    from pptx import Presentation

    prs = Presentation(str(path))
    doc = ParsedDoc()
    for i, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        title = None
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                t = shape.text_frame.text.strip()
                if title is None and shape == slide.shapes.title:
                    title = t
                parts.append(t)
        # Le note del relatore spesso contengono la spiegazione vera.
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            parts.append("[Note] " + slide.notes_slide.notes_text_frame.text.strip())
        if parts:
            doc.pages.append(Page(number=i, text="\n".join(parts), section=title))
    return doc


def parse_text(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    text = path.read_text(encoding="utf-8", errors="replace")
    return ParsedDoc(pages=[Page(number=1, text=text)])


def parse_html(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    for tag in soup(["script", "style", "nav", "footer"]):
        tag.decompose()
    return ParsedDoc(pages=[Page(number=1, text=soup.get_text("\n", strip=True))])


def parse_image(path: Path, opts: ParseOptions = DEFAULT_OPTIONS) -> ParsedDoc:
    # Loghi, pulsanti e thumbnail di interfaccia sono piccoli: mandarli in OCR
    # produce solo chunk di spazzatura, e l'OCR e' la parte piu' lenta della
    # pipeline. Si controlla la dimensione prima di decodificare.
    try:
        from PIL import Image

        with Image.open(path) as img:
            width, height = img.size
        if image_is_too_small(width, height):
            log.debug("Immagine ignorata perche' troppo piccola: %s (%dx%d)", path.name, width, height)
            return ParsedDoc()
    except Exception as exc:
        log.warning("Immagine illeggibile %s: %s", path.name, exc)
        return ParsedDoc()

    text = _ocr_image(path.read_bytes(), opts.ocr_lang)
    return ParsedDoc(pages=[Page(number=1, text=text)], used_ocr=bool(text))


PARSERS = {
    ".pdf": parse_pdf,
    ".docx": parse_docx,
    ".pptx": parse_pptx,
    ".md": parse_text, ".markdown": parse_text, ".txt": parse_text,
    ".html": parse_html, ".htm": parse_html,
    ".png": parse_image, ".jpg": parse_image, ".jpeg": parse_image,
    ".tiff": parse_image, ".bmp": parse_image,
}


def parse(path: Path, opts: ParseOptions | None = None) -> ParsedDoc:
    ext = path.suffix.lower()
    if ext not in PARSERS:
        raise UnsupportedFormat(ext)
    return PARSERS[ext](path, opts or DEFAULT_OPTIONS)
