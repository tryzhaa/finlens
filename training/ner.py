"""Two field taggers trained on the same examples. Each returns a function: text -> spans."""
import random

import spacy
import torch
from spacy.training import Example
from spacy.util import minibatch
from transformers import AutoModelForTokenClassification, AutoTokenizer

from training.data import ROOT, SEED

BASE_MODEL = "distilbert-base-cased"
DEVICE = "mps" if torch.backends.mps.is_available() else "cpu"


def train_spacy(examples: list[tuple[str, list]], epochs: int = 30):
    spacy.util.fix_random_seed(SEED)
    rng = random.Random(SEED)
    nlp = spacy.blank("en")
    ner = nlp.add_pipe("ner")
    for _, spans in examples:
        for _, _, label in spans:
            ner.add_label(label)

    def example(text, spans):
        doc = nlp.make_doc(text)
        entities = [doc.char_span(s, e, label, alignment_mode="expand") for s, e, label in spans]
        doc.ents = entities
        return Example(nlp.make_doc(text), doc)

    train = [example(*pair) for pair in examples]
    optimizer = nlp.initialize(lambda: train)
    for _ in range(epochs):
        rng.shuffle(train)
        for batch in minibatch(train, size=8):
            nlp.update(batch, sgd=optimizer, drop=0.2)
    (ROOT / "models").mkdir(exist_ok=True)
    nlp.to_disk(ROOT / "models" / "spacy_ner")
    return lambda text: [(e.start_char, e.end_char, e.label_) for e in nlp(text).ents]


def _windows(tokenizer, text):
    """Long invoices exceed the model's 512 tokens, so they are read in overlapping windows."""
    return tokenizer(text, truncation=True, max_length=512, stride=128, return_overflowing_tokens=True,
                     return_offsets_mapping=True, padding="max_length", return_tensors="pt")


def train_distilbert(examples: list[tuple[str, list]], epochs: int = 8):
    torch.manual_seed(SEED)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    names = sorted({label for _, spans in examples for _, _, label in spans})
    tags = ["O", *[f"{prefix}-{name}" for name in names for prefix in "BI"]]
    index = {tag: i for i, tag in enumerate(tags)}

    rows = []
    for text, spans in examples:
        batch = _windows(tokenizer, text)
        for ids, mask, offsets in zip(batch["input_ids"], batch["attention_mask"], batch["offset_mapping"]):
            target = []
            for start, end in offsets.tolist():
                if start == end:  # special and padding tokens
                    target.append(-100)
                    continue
                hit = next((s for s in spans if s[0] < end and start < s[1]), None)
                target.append(index[f"{'B' if start <= hit[0] else 'I'}-{hit[2]}"] if hit else 0)
            rows.append((ids, mask, torch.tensor(target)))

    model = AutoModelForTokenClassification.from_pretrained(BASE_MODEL, id2label=dict(enumerate(tags)),
                                                            label2id=index).to(DEVICE)
    optimizer = torch.optim.AdamW(model.parameters(), lr=5e-5)
    loader = torch.utils.data.DataLoader(rows, batch_size=8, shuffle=True,
                                         generator=torch.Generator().manual_seed(SEED))
    model.train()
    for _ in range(epochs):
        for ids, mask, target in loader:
            loss = model(ids.to(DEVICE), attention_mask=mask.to(DEVICE), labels=target.to(DEVICE)).loss
            loss.backward()
            optimizer.step()
            optimizer.zero_grad()
    model.eval()
    model.save_pretrained(ROOT / "models" / "distilbert_ner")
    tokenizer.save_pretrained(ROOT / "models" / "distilbert_ner")

    def predict(text):
        batch = _windows(tokenizer, text)
        with torch.no_grad():
            best = model(batch["input_ids"].to(DEVICE),
                         attention_mask=batch["attention_mask"].to(DEVICE)).logits.argmax(-1).cpu()
        # A token seen in two windows takes its tag from the one where it is furthest from an edge.
        chosen: dict[tuple[int, int], tuple[int, str]] = {}
        for row, offsets, mask in zip(best, batch["offset_mapping"], batch["attention_mask"]):
            length = int(mask.sum())
            for i, (start, end) in enumerate(offsets.tolist()[:length]):
                depth = min(i, length - i)
                if start != end and depth > chosen.get((start, end), (-1, ""))[0]:
                    chosen[(start, end)] = (depth, tags[row[i]])
        spans: list[list] = []
        for (start, end), (_, tag) in sorted(chosen.items()):
            if tag == "O":
                continue
            label = tag[2:]
            last = spans[-1] if spans else None
            gap = text[last[1]:start] if last else ""
            if last and last[2] == label and "\n" not in gap and not gap.strip() and (tag[0] == "I" or not gap):
                last[1] = end
            else:
                spans.append([start, end, label])
        return [tuple(s) for s in spans]

    return predict
