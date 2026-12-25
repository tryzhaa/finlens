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


def read_pages(path: Path) -> list[Page]:
    with pymupdf.open(path) as pdf:
        pages = [Page(n, _rows(page.get_text("words"))) for n, page in enumerate(pdf, 1)]
    if not any(p.text.strip() for p in pages):
        raise NoTextError(f"{path.name} has no text layer")
    return pages
