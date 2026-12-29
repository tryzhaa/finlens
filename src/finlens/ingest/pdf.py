"""PDF to text, one string per page, with table cells kept on their row."""
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pymupdf


class NoTextError(Exception):
    """The PDF has no text layer (a scan) and needs OCR."""


@dataclass(frozen=True)
class Page:
    number: int
    text: str


def rows(words: list, within: float = 3) -> str:
    """Join words whose baselines are within `within` points, left to right."""
    lines: list[list] = []
    for word in sorted(words, key=lambda w: (w[3], w[0])):
        if lines and word[3] - lines[-1][0][3] <= within:
            lines[-1].append(word)
        else:
            lines.append([word])
    return "\n".join(" ".join(w[4] for w in sorted(line, key=lambda w: w[0])) for line in lines)


_MIN_SIZE = 6  # points; nothing meant to be read on an invoice is smaller
_MIN_CONTRAST = 90  # of 255, between a word's pixels with and without the text
_MIN_IMAGE = 0.02  # share of the page; a picture this large may carry text nobody has read


def _render(page) -> np.ndarray:
    pixels = page.get_pixmap(dpi=144, colorspace=pymupdf.csGRAY, annots=False)
    return np.frombuffer(pixels.samples, np.uint8).reshape(pixels.height, pixels.width).astype(np.int16)


def _unseen(page, words: list) -> set[int]:
    """Which words a person would not see: tiny or invisible type, or removing the text changes no pixel
    where the word is (covered, faint, or the colour of what is behind it)."""
    odd = [pymupdf.Rect(span["bbox"]) for span in page.get_texttrace()
           if span["type"] == 3 or span["size"] < _MIN_SIZE]
    with pymupdf.open() as bare:
        bare.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
        copy = bare[0]
        copy.set_rotation(0)
        copy.add_redact_annot(copy.rect, fill=False)
        copy.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        rotation = page.rotation
        page.set_rotation(0)
        difference = np.abs(_render(page) - _render(copy))
        page.set_rotation(rotation)
    unseen = set()
    for n, word in enumerate(words):
        middle = pymupdf.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2)
        x0, y0, x1, y1 = (max(0, int(v * 2)) for v in word[:4])
        box = difference[y0:y1 + 1, x0:x1 + 1]
        if any(middle in rect for rect in odd) or not box.size or box.max() < _MIN_CONTRAST:
            unseen.add(n)
    return unseen


def _words(page, keep_hidden: bool) -> list:
    if not keep_hidden:  # an annotation is not part of the invoice
        for annot in list(page.annots()):
            page.delete_annot(annot)
    words = page.get_text("words")
    if keep_hidden or not words:
        return words
    unseen = _unseen(page, words)
    return [w for n, w in enumerate(words) if n not in unseen]


def warnings(path: Path) -> list[str]:
    """What the file carries besides the text a person reads. A scan, with no text at all, has none."""
    found = set()
    with pymupdf.open(path) as pdf:
        if not any(page.get_text("words") for page in pdf):
            return []
        for page in pdf:
            if list(page.annots()):
                found.add("annotations")
            covered = sum(abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info())
            if covered > _MIN_IMAGE * abs(page.rect):
                found.add("contains_image")
            words = page.get_text("words")
            if words and _unseen(page, words):
                found.add("hidden_text")
    return sorted(found)


def read_pages(path: Path, keep_hidden: bool = False) -> list[Page]:
    with pymupdf.open(path) as pdf:
        if pdf.needs_pass:
            raise NoTextError(f"{path.name} is password protected")
        pages = [Page(n, rows(_words(page, keep_hidden))) for n, page in enumerate(pdf, 1)]
    if not any(p.text.strip() for p in pages):
        raise NoTextError(f"{path.name} has no text layer")
    return pages


def read_document(path: Path, ocr=None, keep_hidden: bool = False) -> list[Page]:
    """The text layer, with `ocr` reading any page that has none. Without `ocr`, a scan raises NoTextError."""
    try:
        pages = read_pages(path, keep_hidden)
    except NoTextError:
        texts = ocr.read(path) if ocr else []
        if not any(t.strip() for t in texts):
            raise
        return [Page(n, text) for n, text in enumerate(texts, 1)]
    if ocr and any(not p.text.strip() for p in pages):
        read = ocr.read(path)
        pages = [p if p.text.strip() else Page(p.number, read[p.number - 1]) for p in pages]
    return pages
