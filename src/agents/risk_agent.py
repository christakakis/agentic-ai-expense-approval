from pathlib import Path
from src.agents.base import BaseAgent
from src.models import RiskFinding

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "risk_prompt.txt"


class RiskAgent(BaseAgent):
    name = "risk"

    def __init__(self, llm, vendor_history=None):
        super().__init__(llm)
        self._vendor_history = vendor_history or {}

    def _prompt(self, parsed_claim):
        template = PROMPT_PATH.read_text(encoding="utf-8")
        history = self._vendor_history.get(parsed_claim.vendor, "no prior history on file")
        return template.format(
            claim_id=parsed_claim.claim_id,
            amount=parsed_claim.amount,
            vendor=parsed_claim.vendor,
            vendor_history=history,
        )

    def evaluate(self, parsed_claim, session=0):
        payload = self._call(parsed_claim.claim_id, session, self._prompt(parsed_claim))
        return RiskFinding(
            claim_id=payload.get("claim_id"),
            risk_score=payload.get("risk_score"),
            flags=payload.get("flags", []),
        )
