"""Riconoscimento delle formule matematiche nei PDF.

Il problema. L'estrazione testuale di un PDF appiattisce la matematica: una
frazione diventa due righe separate, gli apici spariscono, gli indici si
attaccano al simbolo. Su un corso di acustica una lezione costruita su quel
testo spiega bene la parte discorsiva e sbaglia i passaggi algebrici — cioè
proprio quello che lo studente non riesce a fare da solo.

La soluzione. Un modello vision che legge la pagina renderizzata e restituisce
Markdown con LaTeX. È accurato ma lento: Nougat è un encoder-decoder da ~350M
parametri e su CPU costa minuti per pagina. Passarci l'intero corso è
insostenibile.

Quindi si sceglie. `math_density` assegna a ogni pagina un punteggio di
"matematicità" con una euristica sui caratteri, e solo le pagine sopra soglia
vanno al modello. Sui 30 PDF del corso di riferimento (334 pagine) la densità
mediana per documento è 0.018 e le lezioni più matematiche arrivano a 0.18:
con soglia 0.06 si seleziona circa un quinto delle pagine, cioè si paga un
quinto del tempo per recuperare quasi tutta la matematica.

L'euristica non deve essere precisa, deve essere prudente: un falso positivo
costa tempo, un falso negativo costa una formula persa.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Protocol, runtime_checkable

log = logging.getLogger(__name__)

# Simboli che compaiono quasi solo in contesto matematico.
_MATH_CHARS = set("=+−×·÷≈≠≤≥∫∑∏√∂∇∞°⟨⟩∈∀∃→←↔≡∝±∓⊥∥")
_GREEK = set("πωθφλμΩαβγδεζηξρστυχψΓΔΘΛΞΠΣΦΨ")
_SCRIPTS = set("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉")

# "f(t)", "x =", "H(s)" — una lettera isolata seguita da parentesi o uguale.
_VAR_CALL = re.compile(r"\b[a-zA-Z]\s*[=(]")
# "x_1", "V_max" — pedici in notazione testuale.
_SUBSCRIPT = re.compile(r"\b[a-zA-Z]_\w")
# Marcatori LaTeX già presenti nel testo.
_LATEX = re.compile(r"\\(?:frac|sum|int|sqrt|alpha|beta|omega|partial|begin\{)")

MIN_CHARS_FOR_DENSITY = 40
DEFAULT_THRESHOLD = 0.06
# Sotto questa lunghezza con immagini presenti, la pagina è grafica: figure,
# schemi, o una scansione. Vale la pena guardarla con un modello vision.
GRAPHIC_PAGE_MAX_CHARS = 200


def math_density(text: str) -> float:
    """Frazione di "peso matematico" del testo, in [0, ~0.3].

    Non è una probabilità e non va interpretata come tale: è un punteggio
    ordinale, calibrato empiricamente, che serve solo a ordinare le pagine.
    """
    if not text or len(text) < MIN_CHARS_FOR_DENSITY:
        return 0.0
    score = sum(1 for c in text if c in _MATH_CHARS or c in _GREEK or c in _SCRIPTS)
    score += 2 * len(_VAR_CALL.findall(text))
    score += 2 * len(_SUBSCRIPT.findall(text))
    score += 5 * len(_LATEX.findall(text))
    return score / len(text)


def page_needs_recognition(
    text: str, n_images: int = 0, threshold: float = DEFAULT_THRESHOLD
) -> bool:
    if math_density(text) >= threshold:
        return True
    # Pagina quasi senza testo ma con grafica: o è una scansione o è una
    # figura con formule dentro. In entrambi i casi il testo estratto è inutile.
    return len(text.strip()) < GRAPHIC_PAGE_MAX_CHARS and n_images > 0


def select_pages(
    page_texts: list[str],
    page_images: list[int] | None = None,
    threshold: float = DEFAULT_THRESHOLD,
    max_pages: int | None = None,
) -> list[int]:
    """Indici delle pagine da mandare al riconoscitore, le più dense prima.

    Il tetto `max_pages` è una valvola di sicurezza sul tempo: su un documento
    interamente matematico senza limite si finirebbe per rifare tutto.
    """
    imgs = page_images or [0] * len(page_texts)
    candidates = [
        (i, math_density(t))
        for i, t in enumerate(page_texts)
        if page_needs_recognition(t, imgs[i] if i < len(imgs) else 0, threshold)
    ]
    candidates.sort(key=lambda kv: -kv[1])
    if max_pages is not None:
        candidates = candidates[:max_pages]
    return sorted(i for i, _ in candidates)


# --------------------------------------------------------------------------
@runtime_checkable
class FormulaRecognizer(Protocol):
    name: str

    def available(self) -> bool: ...
    def recognize(self, png_bytes: bytes) -> str: ...


class NougatRecognizer:
    """Nougat (Meta): pagina intera -> Markdown con LaTeX.

    Adatto a pagine di dispensa, perché legge il layout completo invece della
    sola formula. Pesante: caricare il modello costa ~1.4 GB.
    """

    name = "nougat"

    def __init__(self, model_id: str = "facebook/nougat-small", device: str = "cpu"):
        self.model_id = model_id
        self.device = device
        self._proc = None
        self._model = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        try:
            import transformers  # noqa: F401
            return True
        except ImportError:
            return False

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from transformers import NougatProcessor, VisionEncoderDecoderModel

                    log.info("Carico Nougat (%s) su %s", self.model_id, self.device)
                    self._proc = NougatProcessor.from_pretrained(self.model_id)
                    self._model = VisionEncoderDecoderModel.from_pretrained(self.model_id).to(self.device)
        return self._proc, self._model

    def recognize(self, png_bytes: bytes) -> str:
        import io

        from PIL import Image

        proc, model = self._load()
        image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
        pixel_values = proc(image, return_tensors="pt").pixel_values.to(self.device)
        outputs = model.generate(
            pixel_values,
            min_length=1,
            max_new_tokens=1500,
            bad_words_ids=[[proc.tokenizer.unk_token_id]],
        )
        text = proc.batch_decode(outputs, skip_special_tokens=True)[0]
        return proc.post_process_generation(text, fix_markdown=False)


class Pix2TexRecognizer:
    """pix2tex: immagine di UNA formula -> LaTeX.

    Più leggero di Nougat ma si aspetta la formula già ritagliata: qui la si
    usa sull'intera pagina, quindi rende bene solo su pagine che sono in
    pratica una formula sola. Utile come ripiego a basso costo.
    """

    name = "pix2tex"

    def __init__(self):
        self._model = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        try:
            import pix2tex  # noqa: F401
            return True
        except ImportError:
            return False

    def recognize(self, png_bytes: bytes) -> str:
        import io

        from PIL import Image

        if self._model is None:
            with self._lock:
                if self._model is None:
                    from pix2tex.cli import LatexOCR

                    self._model = LatexOCR()
        latex = self._model(Image.open(io.BytesIO(png_bytes)))
        return f"$${latex}$$" if latex else ""


def get_recognizer(name: str, device: str = "cpu") -> FormulaRecognizer | None:
    """`name` viene da FORMULA_RECOGNITION: off | nougat | pix2tex.

    Se la dipendenza non è installata si registra un avviso e si prosegue
    senza: il riconoscimento è un miglioramento, non un requisito.
    """
    name = (name or "off").strip().lower()
    if name in {"off", "none", "", "false"}:
        return None
    recognizer = {"nougat": lambda: NougatRecognizer(device=device),
                  "pix2tex": Pix2TexRecognizer}.get(name)
    if recognizer is None:
        log.warning("Riconoscitore di formule sconosciuto: %s", name)
        return None
    instance = recognizer()
    if not instance.available():
        log.warning(
            "Riconoscitore «%s» richiesto ma dipendenze assenti: si procede senza.", name
        )
        return None
    return instance


# --------------------------------------------------------------------------
def merge_recognized(plain: str, recognized: str) -> str:
    """Decide se sostituire il testo estratto con quello riconosciuto.

    Il modello vision a volte tronca o allucina su pagine che non sono
    dispense (copertine, tabelle). Si accetta il risultato solo se contiene
    davvero notazione matematica e non ha perso metà del contenuto.
    """
    recognized = (recognized or "").strip()
    if not recognized:
        return plain
    has_math = bool(re.search(r"\\\w+|\$|\\\[|\\\(", recognized))
    if not has_math:
        return plain
    if plain and len(recognized) < 0.5 * len(plain):
        # Sospetto troncamento: si tengono entrambi, il testo piatto come rete.
        return f"{plain}\n\n<!-- formule riconosciute -->\n{recognized}"
    return recognized
