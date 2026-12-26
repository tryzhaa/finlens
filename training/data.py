"""The documents each model trains and is scored on. Test is never loaded."""
import json
from pathlib import Path

from finlens.ingest.pdf import NoTextError, read_pages

ROOT = Path(__file__).parent.parent
SEED = 13


def load(split: str) -> list[tuple[dict, str]]:
    """(answer key entry, page text) for every document of the split that has a text layer."""
    assert split in ("train", "dev")
    out = []
    for doc in json.loads((ROOT / "data" / "ground_truth.json").read_text()):
        if doc["split"] != split:
            continue
        try:
            pages = read_pages(ROOT / "data" / "out" / "docs" / doc["file"])
        except NoTextError:
            continue
        out.append((doc, "\n".join(p.text for p in pages)))
    return out
