"""PDF to text, one string per page, with table cells kept on their row."""
from dataclasses import dataclass
from pathlib import Path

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


def _hidden(page) -> list:
    """Boxes of text a person would not see: invisible, transparent, tiny, or white on the white page."""
    return [pymupdf.Rect(span["bbox"]) for span in page.get_texttrace()
            if span["type"] == 3 or span["opacity"] < 0.1 or span["size"] < 4
            or all(part > 0.95 for part in span["color"])]


def _words(page, keep_hidden: bool) -> list:
    boxes = [] if keep_hidden else _hidden(page)
    return [w for w in page.get_text("words")
            if not any(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) in box for box in boxes)]


def has_hidden_text(path: Path) -> bool:
    with pymupdf.open(path) as pdf:
        return any(_hidden(page) for page in pdf)


def read_pages(path: Path, keep_hidden: bool = False) -> list[Page]:
    with pymupdf.open(path) as pdf:
        pages = [Page(n, rows(_words(page, keep_hidden))) for n, page in enumerate(pdf, 1)]
    if not any(p.text.strip() for p in pages):
        raise NoTextError(f"{path.name} has no text layer")
    return pages


def read_document(path: Path, ocr=None, keep_hidden: bool = False) -> list[Page]:
    """The text layer, or what `ocr` reads from a scan. Without `ocr`, a scan raises NoTextError."""
    try:
        return read_pages(path, keep_hidden)
    except NoTextError:
        texts = ocr.read(path) if ocr else []
        if not any(t.strip() for t in texts):
            raise
        return [Page(n, text) for n, text in enumerate(texts, 1)]
