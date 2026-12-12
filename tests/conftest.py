import pytest

from src.factory import build_workflow
from src.llm import MockLLMClient
from src.models import RawClaim

CLAIM_ID = "C-1"


def intake(claim_id=CLAIM_ID, **overrides):
    payload = {"claim_id": claim_id, "amount": 120.0, "vendor": "Acme Supplies",
               "category": "office", "date": "2026-11-01", "receipt_present": True}
    return {**payload, **overrides}


def policy(claim_id=CLAIM_ID, result="compliant"):
    return {"claim_id": claim_id, "result": result, "rule_ids": []}


def risk(claim_id=CLAIM_ID, score=0.1):
    return {"claim_id": claim_id, "risk_score": score, "flags": []}


def duplicate(claim_id=CLAIM_ID, is_duplicate=False, matched=None):
    return {"claim_id": claim_id, "is_duplicate": is_duplicate, "matched_claim_id": matched}


def raw(claim_id=CLAIM_ID):
    return RawClaim(claim_id=claim_id, employee_id="E-1", submitted_text="note", receipt_text="receipt")


@pytest.fixture
def run():
    """Process one claim against scripted responses: run({"risk": ...}, max_retries=0)."""

    def _run(overrides=None, claim_id=CLAIM_ID, batch_context=None, **config):
        responses = {
            "intake": {claim_id: intake(claim_id)},
            "policy": {claim_id: policy(claim_id)},
            "risk": {claim_id: risk(claim_id)},
            "duplicate": {claim_id: duplicate(claim_id)},
        }
        for agent, response in (overrides or {}).items():
            responses[agent][claim_id] = response
        llm = MockLLMClient(responses)
        workflow = build_workflow(llm, policy_rules=[], **config)
        decision = workflow.process(raw(claim_id), batch_context=batch_context)
        return decision, llm

    return _run
