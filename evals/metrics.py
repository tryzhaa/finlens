"""Field accuracy. A document that could not be read scores wrong on every field."""
from decimal import Decimal

import numpy as np

from finlens.extract.schema import AMOUNTS

TOLERANCE = 0.001  # runs are deterministic, so one more wrong document must fail


def field_correct(name: str, predicted, gold) -> bool:
    if predicted is None or gold is None:
        return predicted is None and gold is None
    if name in AMOUNTS:
        return Decimal(str(predicted)) == Decimal(str(gold))
    return " ".join(str(predicted).split()).casefold() == " ".join(str(gold).split()).casefold()


def summarise(results: list[dict]) -> dict:
    """`results` holds one {field: correct} dict per document. The interval resamples documents."""
    per_doc = np.array([np.mean(list(r.values())) for r in results])
    picks = np.random.default_rng(42).integers(0, len(per_doc), (1000, len(per_doc)))
    low, high = np.percentile(per_doc[picks].mean(axis=1), [2.5, 97.5])
    return {
        "documents": len(results),
        "field_accuracy": float(per_doc.mean()),
        "ci": (float(low), float(high)),
        "documents_all_correct": float(np.mean([all(r.values()) for r in results])),
        "per_field": {f: float(np.mean([r[f] for r in results])) for f in results[0]},
    }


def check_regression(summary: dict, baseline: dict) -> None:
    """Every field must hold up on its own, so a drop in one cannot hide in the average."""
    if summary["documents"] != baseline["documents"]:
        raise SystemExit(f"Regression check: {summary['documents']} documents, "
                         f"baseline has {baseline['documents']}")
    scores = {"all fields right": "documents_all_correct", "field accuracy": "field_accuracy"}
    pairs = [(name, summary[key], baseline[key]) for name, key in scores.items()]
    pairs += [(f, summary["per_field"].get(f, 0.0), before) for f, before in baseline["per_field"].items()]
    worse = [f"{name} {now:.3f} (was {before:.3f})" for name, now, before in pairs if now < before - TOLERANCE]
    if worse:
        raise SystemExit("Regression: " + ", ".join(worse))
