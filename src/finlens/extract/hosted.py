"""A hosted model behind the same small interface, for deployment where a local 7B does not fit.

Needs a key: `ant auth login` or ANTHROPIC_API_KEY. Scores in evals/ are for the local model, not this one."""
import time

from finlens.extract.llm import Reply

DEFAULT = "claude-haiku-5-5"


class HostedLLM:
    def __init__(self, model: str = DEFAULT, client=None):
        import anthropic

        self.model, self.client = model, client or anthropic.Anthropic()
        self.options = {"max_tokens": 4000, "effort": "low"}
        self._strict = anthropic.transform_schema

    def complete(self, system: str, user: str, schema: dict) -> Reply:
        start = time.perf_counter()
        response = self.client.messages.create(
            model=self.model, max_tokens=self.options["max_tokens"], system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.options["effort"],
                           "format": {"type": "json_schema", "schema": self._strict(schema)}})
        # Anything but a finished answer is left empty, which every caller treats as invalid.
        text = "".join(b.text for b in response.content if b.type == "text")
        return Reply(text if response.stop_reason == "end_turn" else "", response.usage.input_tokens,
                     response.usage.output_tokens, round(time.perf_counter() - start, 3))
