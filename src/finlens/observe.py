"""Every model call: how long, how many tokens, what it cost. A daily cap on the cost.

Only counts are recorded, never the prompt or the reply."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

# US dollars per million input and output tokens, for prompts up to 100K tokens.
PRICES = {"claude-haiku-5-5": (0.10, 0.50)}


class CapReached(Exception):
    pass


def price(model: str, input_tokens: int, output_tokens: int) -> float:
    per_input, per_output = PRICES.get(model, (0.0, 0.0))  # a local model costs nothing per token
    return (input_tokens * per_input + output_tokens * per_output) / 1_000_000


class TracedLLM:
    """Wraps a model. The trace file is also the record of today's spending, so a restart keeps it."""

    def __init__(self, inner, trace: Path, daily_cap_usd: float | None = None, sink=None):
        if daily_cap_usd is not None and inner.model.startswith("claude") and inner.model not in PRICES:
            raise ValueError(f"no price for {inner.model}, so the cap could not be kept")
        self.inner, self.trace, self.cap, self.sink = inner, Path(trace), daily_cap_usd, sink
        self.model = inner.model

    def spent_today(self) -> float:
        if not self.trace.exists():
            return 0.0
        today = datetime.now(timezone.utc).date().isoformat()
        entries = (json.loads(line) for line in self.trace.read_text().splitlines())
        return sum(e["cost_usd"] for e in entries if e["at"].startswith(today))

    def complete(self, system: str, user: str, schema: dict):
        # Checked before the call, so spending can pass the cap by one call at most.
        if self.cap is not None and self.spent_today() >= self.cap:
            raise CapReached(f"today's model budget of ${self.cap} is used up")
        reply = self.inner.complete(system, user, schema)
        entry = {"at": datetime.now(timezone.utc).isoformat(), "model": self.model,
                 "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                 "seconds": reply.seconds,
                 "cost_usd": price(self.model, reply.input_tokens, reply.output_tokens)}
        self.trace.parent.mkdir(parents=True, exist_ok=True)
        with self.trace.open("a") as out:
            out.write(json.dumps(entry) + "\n")
        if self.sink:
            self.sink(entry)
        return reply


def langfuse_sink():
    """Send each call to Langfuse when its keys are set; otherwise None. Needs `uv sync --group tracing`."""
    if not os.environ.get("LANGFUSE_SECRET_KEY"):
        return None
    from langfuse import get_client

    client = get_client()

    def send(entry: dict) -> None:
        client.start_observation(
            name="model call", as_type="generation", model=entry["model"],
            usage_details={"input": entry["input_tokens"], "output": entry["output_tokens"]},
            cost_details={"total": entry["cost_usd"]}, metadata={"seconds": entry["seconds"]}).end()

    return send
