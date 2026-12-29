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


def _rows(words: list) -> str:
    """Join words whose baselines are within 3 points, left to right."""
    rows: list[list] = []
    for word in sorted(words, key=lambda w: (w[3], w[0])):
        if rows and word[3] - rows[-1][0][3] <= 3:
            rows[-1].append(word)
        else:
            rows.append([word])
    return "\n".join(" ".join(w[4] for w in sorted(row, key=lambda w: w[0])) for row in rows)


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
        pages = [Page(n, _rows(_words(page, keep_hidden))) for n, page in enumerate(pdf, 1)]
    if not any(p.text.strip() for p in pages):
        raise NoTextError(f"{path.name} has no text layer")
    return pages
