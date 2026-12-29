import json
from types import SimpleNamespace

import pytest

from finlens.extract.hosted import HostedLLM
from finlens.extract.llm import Reply
from finlens.observe import CapReached, TracedLLM, price

SCHEMA = {"type": "object", "properties": {"a": {"type": "string", "pattern": "^x$"}}, "required": ["a"]}


class Client:
    def __init__(self, stop="end_turn"):
        self.stop, self.sent = stop, None
        self.messages = self

    def create(self, **request):
        self.sent = request
        content = [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text='{"a": "x"}')]
        return SimpleNamespace(content=content, stop_reason=self.stop,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=200))


def test_hosted_reply_uses_structured_output():
    client = Client()
    llm = HostedLLM(client=client)
    reply = llm.complete("sys", "user", SCHEMA)
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"a": "x"}', 1000, 200)
    assert llm.model == "claude-haiku-5-5" == client.sent["model"]
    schema = client.sent["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False and "pattern" not in schema["properties"]["a"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_a_reply_that_did_not_finish_is_not_used(stop):
    assert HostedLLM(client=Client(stop)).complete("s", "u", SCHEMA).text == ""


class Local:
    model = "qwen2:7b"

    def complete(self, system, user, schema):
        return Reply("{}", 100, 10, 0.5)


def test_every_call_is_traced_without_the_text(tmp_path):
    seen = []
    TracedLLM(Local(), tmp_path / "trace.jsonl", sink=seen.append).complete("sys", "secret", SCHEMA)
    (line,) = (tmp_path / "trace.jsonl").read_text().splitlines()
    entry = json.loads(line)
    assert entry["model"] == "qwen2:7b" and entry["seconds"] == 0.5 and entry["cost_usd"] == 0
    assert "secret" not in line and seen == [entry]


def test_price_is_per_million_tokens():
    assert price("claude-haiku-5-5", 100_000, 1_000_000) == pytest.approx(0.51)
    assert price("claude-haiku-5-5", 200_000, 0) == pytest.approx(0.10)
    assert price("qwen2:7b", 10**6, 10**6) == 0


def test_the_daily_cap_stops_calls_and_survives_a_restart(tmp_path):
    class Paid(Local):
        model = "claude-haiku-5-5"

        def complete(self, system, user, schema):
            return Reply("{}", 100_000, 0, 0.1)

    path = tmp_path / "trace.jsonl"
    TracedLLM(Paid(), path, daily_cap_usd=0.015).complete("s", "u", SCHEMA)
    TracedLLM(Paid(), path, daily_cap_usd=0.015).complete("s", "u", SCHEMA)
    with pytest.raises(CapReached):
        TracedLLM(Paid(), path, daily_cap_usd=0.015).complete("s", "u", SCHEMA)


def test_an_unpriced_hosted_model_is_refused_under_a_cap(tmp_path):
    class Unknown(Local):
        model = "claude-something-new"

    with pytest.raises(ValueError):
        TracedLLM(Unknown(), tmp_path / "t.jsonl", daily_cap_usd=1)
