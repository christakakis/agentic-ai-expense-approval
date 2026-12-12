"""Shared wiring for the Streamlit app and the CLI: data loading and workflow setup."""

import json
from pathlib import Path

from src.agents.duplicate_agent import DuplicateAgent
from src.agents.intake_agent import IntakeAgent
from src.agents.policy_agent import PolicyAgent
from src.agents.risk_agent import RiskAgent
from src.models import AgentRegistry, RawClaim, WorkflowConfig
from src.workflow import Workflow

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

DEFAULT_ROUTING_RULES = {
    # Small purchases from trusted vendors do not need a risk assessment.
    "risk": {"skip_when": {"all": [
        {"op": "vendor_trusted"},
        {"op": "amount_lte", "value": {"config": "risk_exempt_limit"}},
    ]}},
    # Duplicate checks only make sense when earlier claims are available.
    "duplicate": {"run_when": {"op": "batch_context_present"}},
}


def load_claims(path=DATA_DIR / "claims.jsonl"):
    """Read claim records from a JSON Lines file; a missing file gives no claims."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
    except FileNotFoundError:
        return []


def load_policy_rules(path=DATA_DIR / "policy_rules.json"):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle).get("rules", [])
    except FileNotFoundError:
        return []


def to_raw_claim(record):
    return RawClaim(
        claim_id=record["claim_id"],
        employee_id=record["employee_id"],
        submitted_text=record["submitted_text"],
        receipt_text=record.get("receipt_text"),
        submitted_at=record.get("submitted_at"),
    )


def build_workflow(llm, policy_rules=None, routing_rules=None, **config):
    """Wire the four agents to one LLM backend; config holds WorkflowConfig fields."""
    agents = AgentRegistry(
        intake=IntakeAgent(llm),
        policy=PolicyAgent(llm, policy_rules=load_policy_rules() if policy_rules is None else policy_rules),
        risk=RiskAgent(llm),
        duplicate=DuplicateAgent(llm),
    )
    rules = DEFAULT_ROUTING_RULES if routing_rules is None else routing_rules
    return Workflow(agents, WorkflowConfig(routing_rules=rules, **config))
