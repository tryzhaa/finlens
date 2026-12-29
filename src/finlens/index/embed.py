"""Text embeddings from a local Ollama model, with a disk cache in front so CI needs no model."""
import base64
import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np

from finlens.extract.llm import CacheMiss


class OllamaEmbedder:
    def __init__(self, model: str = "nomic-embed-text", url: str = "http://localhost:11434"):
        self.model, self.url = model, url

    def embed(self, texts: list[str]) -> list[list[float]]:
        request = urllib.request.Request(f"{self.url}/api/embed",
                                         json.dumps({"model": self.model, "input": texts}).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.load(response)["embeddings"]


class CachedEmbedder:
    """One file per text, holding the vector as base64 float32."""

    def __init__(self, inner, folder: Path, replay_only: bool = False):
        self.inner, self.folder, self.replay_only = inner, Path(folder), replay_only
        self.model = inner.model

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            path = self.folder / hashlib.sha256(json.dumps([self.model, text]).encode()).hexdigest()
            if not path.exists():
                if self.replay_only:
                    raise CacheMiss("no saved embedding for this text; run the live eval and commit it")
                [vector] = self.inner.embed([text])
                self.folder.mkdir(parents=True, exist_ok=True)
                path.write_text(base64.b64encode(np.asarray(vector, "<f4").tobytes()).decode() + "\n")
            # Always read the saved value, so a live run and a replay rank from the same numbers.
            out.append(np.frombuffer(base64.b64decode(path.read_text()), "<f4").tolist())
        return out
