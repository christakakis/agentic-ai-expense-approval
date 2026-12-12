import json
from pathlib import Path
from src.agents.base import BaseAgent
from src.models import PolicyFinding

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "policy_prompt.txt"


class PolicyAgent(BaseAgent):
    name = "policy"

    def __init__(self, llm, policy_rules=None):
        super().__init__(llm)
        self._policy_rules = policy_rules or []

    def _prompt(self, parsed_claim):
        template = PROMPT_PATH.read_text(encoding="utf-8")
        return template.format(
            claim_id=parsed_claim.claim_id,
            amount=parsed_claim.amount,
            category=parsed_claim.category,
            vendor=parsed_claim.vendor,
            receipt_present=parsed_claim.receipt_present,
            policy_rules=json.dumps(self._policy_rules),
        )

    def evaluate(self, parsed_claim, session=0):
        payload = self._call(parsed_claim.claim_id, session, self._prompt(parsed_claim))
        return PolicyFinding(
            claim_id=payload.get("claim_id"),
            result=payload.get("result"),
            rule_ids=payload.get("rule_ids", []),
        )
