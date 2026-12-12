from pathlib import Path
from src.agents.base import BaseAgent
from src.models import REQUIRED_FIELDS, ParsedClaim

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "intake_prompt.txt"


class IntakeAgent(BaseAgent):
    name = "intake"

    def _prompt(self, claim):
        template = PROMPT_PATH.read_text(encoding="utf-8")
        return template.format(
            claim_id=claim.claim_id,
            submitted_text=claim.submitted_text,
            receipt_text=claim.receipt_text or "",
        )

    def evaluate(self, claim, session=0):
        payload = self._call(claim.claim_id, session, self._prompt(claim))
        parsed = ParsedClaim(
            claim_id=payload.get("claim_id", claim.claim_id),
            employee_id=claim.employee_id,
            amount=payload.get("amount"),
            vendor=payload.get("vendor"),
            category=payload.get("category"),
            date=payload.get("date"),
            receipt_present=bool(payload.get("receipt_present", False)),
        )
        parsed.missing_fields = self._missing_fields(parsed)
        return parsed

    @staticmethod
    def _missing_fields(parsed):
        missing = []
        for name in REQUIRED_FIELDS:
            if name == "receipt":
                if not parsed.receipt_present:
                    missing.append(name)
            elif getattr(parsed, name) is None:
                missing.append(name)
        return missing
