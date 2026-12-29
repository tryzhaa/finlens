"""Every model call: how long, how many tokens, what it cost. A daily cap on the cost.

Only counts are recorded, never the prompt or the reply."""
import json
import logging
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

# US dollars per million input and output tokens, for prompts up to 100K tokens.
PRICES = {"claude-haiku-5-5": (0.10, 0.50)}
LONG_PRICES = {"claude-haiku-5-5": (0.50, 2.50)}  # for prompts over 100K tokens
MAX_CHARACTERS = 300_000  # a longer prompt is not an invoice
MAX_OUTPUT = 4000


class CapReached(Exception):
    pass


def price(model: str, input_tokens: int, output_tokens: int) -> float:
    table = LONG_PRICES if input_tokens > 100_000 else PRICES
    per_input, per_output = table.get(model, (0.0, 0.0))  # a local model costs nothing per token
    return (input_tokens * per_input + output_tokens * per_output) / 1_000_000


class TracedLLM:
    """Wraps a model. The trace file is also the record of today's spending, so a restart keeps it."""

    _lock = threading.Lock()
    _held: ClassVar[dict] = {}  # trace file -> cost set aside for calls now running

    def __init__(self, inner, trace: Path, daily_cap_usd: float | None = None, sink=None):
        if daily_cap_usd is not None and inner.model.startswith("claude") and inner.model not in PRICES:
            raise ValueError(f"no price for {inner.model}, so the cap could not be kept")
        self.inner, self.trace, self.cap, self.sink = inner, Path(trace), daily_cap_usd, sink
        self.model = inner.model

    def spent_today(self) -> float:
        if not self.trace.exists():
            return 0.0
        today = datetime.now(UTC).date().isoformat()
        entries = (json.loads(line) for line in self.trace.read_text().splitlines())
        return sum(e["cost_usd"] for e in entries if e["at"].startswith(today))

    def complete(self, system: str, user: str, schema: dict):
        """A call's worst likely cost is set aside before it starts, so calls made together cannot all pass
        the cap. This holds within one process; run one API worker."""
        if len(system) + len(user) > MAX_CHARACTERS:
            raise CapReached("the text is too long to send to a model")
        # A token is at least a byte, so this cannot be too low. 500 covers the message framing.
        size = sum(len(part.encode()) for part in (system, user, json.dumps(schema))) + 500
        estimate = price(self.model, size, MAX_OUTPUT)
        with self._lock:
            held = self._held.get(self.trace, 0.0)
            if self.cap is not None and self.spent_today() + held + estimate > self.cap:
                raise CapReached(f"today's model budget of ${self.cap} is used up")
            self._held[self.trace] = held + estimate
        entry = {"model": self.model, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0,
                 "cost_usd": estimate}  # what a failed call is counted as, since it may still be billed
        try:
            reply = self.inner.complete(system, user, schema)
            entry |= {"input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
                      "seconds": reply.seconds,
                      "cost_usd": price(self.model, reply.input_tokens, reply.output_tokens)}
            return reply
        finally:
            entry = {"at": datetime.now(UTC).isoformat()} | entry
            with self._lock:
                self._held[self.trace] -= estimate
                self.trace.parent.mkdir(parents=True, exist_ok=True)
                with self.trace.open("a") as out:
                    out.write(json.dumps(entry) + "\n")
            if self.sink:
                try:
                    self.sink(entry)
                except Exception:  # tracing must not lose a reply that was paid for
                    logging.getLogger(__name__).warning("could not send a trace", exc_info=True)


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
