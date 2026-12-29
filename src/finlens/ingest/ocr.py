"""Text from a scanned PDF. The recogniser drops spaces, which `tidy` puts back where later steps need them."""
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pymupdf

from finlens.extract.llm import CacheMiss
from finlens.ingest.pdf import NoTextError, rows

_DPI = 200
_MAX_PIXELS = 25_000_000  # A4 at this resolution is under 4 million
_SPACES = (
    (r"(?<=[A-Za-z.]):(?=\S)", ": "),
    (r",(?=(19|20)\d\d\b)", ", "),
    (r"\b(INR|USD|CGST|SGST|IGST)(?=\d)", r"\1 "),
    (r"\bBank(?=A/c)", "Bank "),
)


def tidy(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    for pattern, replacement in _SPACES:
        text = re.sub(pattern, replacement, text)
    return text


class RapidOCREngine:
    """Runs on this machine; the model files come with the package."""

    def __init__(self):
        self._engine = None

    def read(self, path: Path) -> list[str]:
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        self._engine = self._engine or RapidOCR()
        texts, scale = [], 72 / _DPI
        with pymupdf.open(path) as pdf:
            if pdf.needs_pass or any(abs(p.rect) * (_DPI / 72) ** 2 > _MAX_PIXELS for p in pdf):
                raise NoTextError(f"{path.name} is locked or has a page too large to read")
            for page in pdf:
                pixels = page.get_pixmap(dpi=_DPI)
                image = np.frombuffer(pixels.samples, np.uint8).reshape(pixels.height, pixels.width, pixels.n)
                found, _ = self._engine(image)
                words = [(min(p[0] for p in box) * scale, min(p[1] for p in box) * scale,
                          max(p[0] for p in box) * scale, max(p[1] for p in box) * scale, text)
                         for box, text, _ in found or []]
                texts.append(tidy(rows(words, within=6)))
        return texts


class CachedOCR:
    """One saved reading per file content, so CI replays instead of recognising."""

    def __init__(self, inner, folder: Path, replay_only: bool = False):
        self.inner, self.folder, self.replay_only = inner, Path(folder), replay_only

    def read(self, path: Path) -> list[str]:
        saved = self.folder / f"ocr-{hashlib.sha256(Path(path).read_bytes()).hexdigest()}.json"
        if not saved.exists():
            if self.replay_only:
                raise CacheMiss("no saved reading for this scan; run the live eval and commit evals/cache")
            texts = self.inner.read(path)
            self.folder.mkdir(parents=True, exist_ok=True)
            saved.write_text(json.dumps(texts) + "\n")
        return json.loads(saved.read_text())
