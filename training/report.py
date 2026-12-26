"""Train the models on the train layouts, score them on dev and write evals/models.md.

uv run --group train python -m evals.run --replay     first, for the LLM's answers
uv run --group train python -m training.report
"""
import json
import math
import random
import time

from evals.metrics import field_correct, summarise

from training.data import ROOT, SEED, load
from training.fields import fields_from_spans
from training.labels import spans
from training.names import DEV, TRAIN, add_name


def wilson(hits: int, n: int) -> tuple[float, float]:
    """95% interval for a share. Unlike resampling, it does not claim certainty after a perfect score."""
    z, p = 1.96, hits / n
    middle = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, middle - half), min(1.0, middle + half)


def share(hits: int, n: int) -> str:
    low, high = wilson(hits, n)
    return f"{hits / n:.1%} ({low:.1%}-{high:.1%})"


def field_results(predict, invoices) -> list[dict]:
    """{field: correct} for each invoice."""
    out = []
    for doc, text in invoices:
        got = fields_from_spans(text, predict(text))
        out.append({name: field_correct(name, value, doc[name]) for name, value in got.items()})
    return out


def mean(correct: list[dict]) -> float:
    return sum(sum(c.values()) / len(c) for c in correct) / len(correct)


def training_examples(documents):
    """Gold spans, with a sentence naming a person added to every second document."""
    rng = random.Random(SEED)
    out = []
    for i, (doc, text) in enumerate(documents):
        pair = (text, spans(text, doc))
        if i % 2:
            pair = add_name(*pair, rng.choice(TRAIN[1]), rng.choice(TRAIN[0]))
        out.append(pair)
    return out


def names_found(predict, documents) -> tuple[int, int]:
    """Unseen names in unseen sentences: how many are covered whole by a PERSON span."""
    rng = random.Random(SEED)
    hits = 0
    for _, text in documents:
        changed, gold = add_name(text, [], rng.choice(DEV[1]), rng.choice(DEV[0]))
        start, end, _ = gold[0]
        hits += any(s <= start and e >= end and label == "PERSON" for s, e, label in predict(changed))
    return hits, len(documents)


def main() -> None:
    from training import classify, ner

    train, dev = load("train"), load("dev")
    invoices = [(d, t) for d, t in dev if d["doc_type"] == "invoice"]
    llm = {r["id"]: r["correct"] for r in json.loads((ROOT / "evals" / "last_run.json").read_text())}
    missing = [d["id"] for d, _ in invoices if d["id"] not in llm]
    if missing:
        raise SystemExit(f"evals/last_run.json lacks {len(missing)} dev invoices; run evals.run first")

    results = {"qwen2:7b (LLM, not trained here)": [llm[d["id"]] for d, _ in invoices]}
    names, seconds, fit = {}, {}, {}
    train_invoices = [(d, t) for d, t in train if d["doc_type"] == "invoice"]
    examples = training_examples(train)
    for title, trainer in (("spaCy NER (ours)", ner.train_spacy),
                           ("DistilBERT NER (fine-tuned)", ner.train_distilbert)):
        print(f"training {title}", flush=True)
        predict = trainer(examples)
        start = time.perf_counter()
        results[title] = field_results(predict, invoices)
        seconds[title] = (time.perf_counter() - start) / len(invoices)
        fit[title] = mean(field_results(predict, train_invoices))
        names[title] = names_found(predict, dev)

    texts, labels = [t for _, t in train], [d["doc_type"] for d, _ in train]
    print("training classifiers", flush=True)
    classifiers = {"Title rule": classify.title_rule,
                   "PyTorch bag of words (ours)": classify.train_bag(texts, labels),
                   "DistilBERT (fine-tuned)": classify.train_distilbert(texts, labels)}

    long = [len(d["items"]) >= 40 for d, _ in invoices]
    lines = ["# Own models (dev)", "",
             f"Trained on {len(train)} documents in layouts T1-T4, PO1, CN1 and RC1. Scored on layouts they",
             "never saw. Synthetic documents, scans excluded. Intervals are 95%.", "",
             "The LLM's prompt was tuned on dev and it reads masked text, so it is not a like-for-like",
             "comparison. The bag-of-words model was first scored under-trained; its step count was raised",
             "until it fitted the training data, after dev scores had been seen.", "",
             f"## Invoice fields ({len(invoices)} invoices)", "",
             (f"| Extractor | Field accuracy | All fields right | Short ({long.count(False)}) | "
             f"Multi-page ({long.count(True)}) | Training invoices | s/doc |"),
             "|---|---|---|---|---|---|---|"]
    for title, correct in results.items():
        summary = summarise(correct)
        low, high = summary["ci"]
        speed = f"{seconds[title]:.3f}" if title in seconds else "3.3"
        short_docs = [c for c, is_long in zip(correct, long) if not is_long]
        long_docs = [c for c, is_long in zip(correct, long) if is_long]
        trained = f"{fit[title]:.1%}" if title in fit else "-"
        lines.append(f"| {title} | {summary['field_accuracy']:.1%} ({low:.1%}-{high:.1%}) | "
                     f"{share(sum(all(c.values()) for c in correct), len(correct))} | {mean(short_docs):.1%} | "
                     f"{mean(long_docs):.1%} | {trained} | {speed} |")
    lines += ["", "| Field | " + " | ".join(results) + " |", "|---" * (len(results) + 1) + "|"]
    for name in next(iter(results.values()))[0]:
        cells = [f"{sum(c[name] for c in correct) / len(correct):.1%}" for correct in results.values()]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")

    lines += ["", f"## Document type ({len(dev)} documents)", "",
              "| Classifier | With title | Title line removed | Training documents |", "|---|---|---|---|"]
    for title, predict in classifiers.items():
        full = sum(predict(t) == d["doc_type"] for d, t in dev)
        cut = sum(predict(t.split("\n", 1)[1]) == d["doc_type"] for d, t in dev)
        fitted = sum(predict(t) == d["doc_type"] for d, t in train) / len(train)
        lines.append(f"| {title} | {share(full, len(dev))} | {share(cut, len(dev))} | {fitted:.1%} |")
    lines += ["", "## Names in ordinary sentences", "",
              "One sentence with an unseen name and unseen wording added to each dev document. The masking",
              "rules find none of these, because there is no label.", "",
              "| Model | Names found |", "|---|---|"]
    lines += [f"| {title} | {share(*found)} |" for title, found in names.items()]
    report = "\n".join(lines) + "\n"
    (ROOT / "evals" / "models.md").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
