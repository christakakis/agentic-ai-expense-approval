import json
from pathlib import Path
from src.agents.base import BaseAgent
from src.models import DuplicateFinding


PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "duplicate_prompt.txt"


class DuplicateAgent(BaseAgent):
    name = "duplicate"

    def _prompt(self, parsed_claim, batch_context):
        template = PROMPT_PATH.read_text(encoding="utf-8")
        return template.format(
            claim_id=parsed_claim.claim_id,
            vendor=parsed_claim.vendor,
            amount=parsed_claim.amount,
            date=parsed_claim.date,
            batch_context=json.dumps(batch_context or []),
        )

    def evaluate(self, parsed_claim, batch_context=None, session=0):
        payload = self._call(parsed_claim.claim_id, session, self._prompt(parsed_claim, batch_context),)
        return DuplicateFinding(
            claim_id=payload.get("claim_id"),
            is_duplicate=payload.get("is_duplicate"),
            matched_claim_id=payload.get("matched_claim_id"),
        )
