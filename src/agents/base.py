import json
from src.models import AgentUnavailableError


class BaseAgent:
    name = None

    def __init__(self, llm):
        self._llm = llm

    def _call(self, claim_id, session, prompt):
        raw = self._llm.complete(agent=self.name, claim_id=claim_id, session=session, prompt=prompt)
        if raw == "UNAVAILABLE":
            raise AgentUnavailableError(f"{self.name} agent unavailable")
        try:
            return json.loads(self._strip_fences(raw))
        except (TypeError, ValueError):
            raise AgentUnavailableError(f"{self.name} agent returned malformed output")

    @staticmethod
    def _strip_fences(raw):
        text = raw.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
        return text.strip()
