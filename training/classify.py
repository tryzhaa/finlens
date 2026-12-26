"""Which kind of document is this? A title rule, a small PyTorch model and a fine-tuned encoder."""
import re
import zlib

import torch
from torch import nn
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from training.data import ROOT, SEED
from training.ner import BASE_MODEL, DEVICE

CLASSES = ("invoice", "purchase_order", "credit_note", "receipt")
_BUCKETS = 2**14


def title_rule(text: str) -> str:
    title = text.split("\n", 1)[0].lower()
    for word, kind in (("purchase order", "purchase_order"), ("credit", "credit_note"), ("receipt", "receipt")):
        if word in title:
            return kind
    return "invoice"


def _bag(text: str) -> torch.Tensor:
    """Hashed word counts. Digits become 0 so the model cannot memorise numbers."""
    bag = torch.zeros(_BUCKETS)
    for word in re.findall(r"[a-z0]+", re.sub(r"[0-9]", "0", text.lower())):
        bag[zlib.crc32(word.encode()) % _BUCKETS] += 1
    return bag / max(bag.norm().item(), 1e-9)


def train_bag(texts: list[str], labels: list[str], epochs: int = 600):
    torch.manual_seed(SEED)
    inputs = torch.stack([_bag(t) for t in texts])
    target = torch.tensor([CLASSES.index(x) for x in labels])
    model = nn.Sequential(nn.Linear(_BUCKETS, 64), nn.ReLU(), nn.Dropout(0.2), nn.Linear(64, len(CLASSES)))
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    for _ in range(epochs):
        nn.functional.cross_entropy(model(inputs), target).backward()
        optimizer.step()
        optimizer.zero_grad()
    model.eval()
    (ROOT / "models").mkdir(exist_ok=True)
    torch.save(model.state_dict(), ROOT / "models" / "classifier.pt")

    def predict(text):
        with torch.no_grad():
            return CLASSES[int(model(_bag(text)).argmax())]

    return predict


def train_distilbert(texts: list[str], labels: list[str], epochs: int = 3):
    torch.manual_seed(SEED)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(BASE_MODEL, num_labels=len(CLASSES)).to(DEVICE)
    optimizer = torch.optim.AdamW(model.parameters(), lr=3e-5)

    def encode(batch):
        # The header, which says what a document is, fits well inside the first 512 tokens.
        return tokenizer(batch, truncation=True, max_length=512, padding=True, return_tensors="pt").to(DEVICE)

    order = torch.Generator().manual_seed(SEED)
    model.train()
    for _ in range(epochs):
        for picks in torch.randperm(len(texts), generator=order).split(8):
            target = torch.tensor([CLASSES.index(labels[i]) for i in picks]).to(DEVICE)
            model(**encode([texts[i] for i in picks]), labels=target).loss.backward()
            optimizer.step()
            optimizer.zero_grad()
    model.eval()

    def predict(text):
        with torch.no_grad():
            return CLASSES[int(model(**encode([text])).logits.argmax())]

    return predict
