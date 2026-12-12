"""LLM backends: a live OpenAI client and a deterministic scripted mock."""

import json
import os
from pathlib import Path

MOCK_RESPONSES_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_responses.json"


class LLMClient:
    """Live backend. Needs OPENAI_API_KEY; the model comes from OPENAI_MODEL."""

    def __init__(self, model=None):
        from openai import OpenAI  # imported lazily so the mock works without the package

        self._client = OpenAI()
        self._model = model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

    def complete(self, agent, claim_id, session, prompt):
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        return response.choices[0].message.content


class MockLLMClient:
    """Replays scripted responses keyed by agent and claim ID.

    A response can be a dict (sent as JSON), a raw string (sent as is, e.g. a
    fenced or malformed reply) or a list indexed by retry session, where the last
    item repeats. A missing entry answers "UNAVAILABLE".
    """

    def __init__(self, responses=None):
        if responses is None:
            responses = json.loads(MOCK_RESPONSES_PATH.read_text(encoding="utf-8"))
        self._responses = responses
        self.calls = []

    def complete(self, agent, claim_id, session, prompt):
        self.calls.append((agent, claim_id, session))
        scripted = self._responses.get(agent, {}).get(claim_id, "UNAVAILABLE")
        if isinstance(scripted, list):
            scripted = scripted[min(session, len(scripted) - 1)]
        return scripted if isinstance(scripted, str) else json.dumps(scripted)


def make_llm(backend="auto"):
    """Return the requested backend; "auto" uses OpenAI only when a key is set."""
    if backend == "openai" or (backend == "auto" and os.environ.get("OPENAI_API_KEY")):
        return LLMClient()
    return MockLLMClient()
