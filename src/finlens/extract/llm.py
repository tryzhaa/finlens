"""A small LLM interface: a local Ollama model, and a disk cache in front of any model."""
import hashlib
import json
import time
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int
    output_tokens: int
    seconds: float


class CacheMiss(Exception):
    pass


class OllamaLLM:
    def __init__(self, model: str = "qwen2:7b", url: str = "http://localhost:11434"):
        self.model, self.url = model, url
        self.options = {"temperature": 0, "seed": 7, "num_ctx": 8192}

    def complete(self, system: str, user: str, schema: dict) -> Reply:
        body = {"model": self.model, "stream": False, "format": schema,
                "options": self.options,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        request = urllib.request.Request(f"{self.url}/api/chat", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        start = time.perf_counter()
        with urllib.request.urlopen(request, timeout=300) as response:
            data = json.load(response)
        return Reply(data["message"]["content"], data.get("prompt_eval_count", 0),
                     data.get("eval_count", 0), round(time.perf_counter() - start, 3))


class CachedLLM:
    """Same model and same prompt give the saved reply. CI uses replay_only, with no model running."""

    def __init__(self, inner, folder: Path, replay_only: bool = False):
        self.inner, self.folder, self.replay_only = inner, Path(folder), replay_only
        self.model = inner.model

    def complete(self, system: str, user: str, schema: dict) -> Reply:
        options = getattr(self.inner, "options", {})
        key = hashlib.sha256(json.dumps([self.model, options, system, user, schema]).encode()).hexdigest()
        path = self.folder / f"{key}.json"
        if path.exists():
            return Reply(**json.loads(path.read_text()))
        if self.replay_only:
            raise CacheMiss("no saved reply for this prompt; run the live eval and commit evals/cache")
        reply = self.inner.complete(system, user, schema)
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(reply)) + "\n")
        return reply
