import pytest

from src.factory import DEFAULT_ROUTING_RULES
from src.models import ParsedClaim, WorkflowConfig
from src.routing import evaluate


def plan(rules=DEFAULT_ROUTING_RULES, **claim):
    parsed = ParsedClaim(claim_id="C-1", **claim)
    return evaluate(parsed, WorkflowConfig(routing_rules=rules, risk_exempt_limit=100.0)).decisions


@pytest.mark.parametrize("vendor, amount, action", [
    ("Uber", 100.0, "skip"),       # trusted and at the exempt limit
    ("Uber", 100.01, "run"),       # trusted but above the limit
    ("Corner Cafe", 20.0, "run"),  # untrusted vendor
    (None, 20.0, "run"),           # unknown vendor
    ("Uber", None, "run"),         # unknown amount
])
def test_risk_skip_rule(vendor, amount, action):
    assert plan(vendor=vendor, amount=amount)["risk"].action == action


def test_duplicate_runs_only_with_batch_context():
    assert plan(batch_context_present=False)["duplicate"].action == "skip"
    assert plan(batch_context_present=True)["duplicate"].action == "run"


def test_agents_without_rules_run():
    decisions = plan(rules={})
    assert decisions["risk"].action == decisions["duplicate"].action == "run"


def test_any_and_category_and_amount_gt():
    rules = {"risk": {"skip_when": {"any": [
        {"op": "category_in", "values": ["training"]},
        {"op": "amount_gt", "value": 10_000},
    ]}}}
    assert plan(rules, category="training", amount=5.0)["risk"].action == "skip"
    assert plan(rules, category="meals", amount=20_000.0)["risk"].action == "skip"
    assert plan(rules, category="meals", amount=5.0)["risk"].action == "run"


def test_unknown_operator_falls_back_to_run():
    rules = {"risk": {"skip_when": {"all": [{"op": "vendor_trusted"}, {"op": "moon_phase"}]}}}
    decision = plan(rules, vendor="Uber", amount=1.0)["risk"]
    assert decision.action == "run"
    assert decision.unknown_operator == "moon_phase"


def test_missing_config_value_does_not_match():
    rules = {"risk": {"skip_when": {"op": "amount_lte", "value": {"config": "no_such_setting"}}}}
    assert plan(rules, amount=1.0)["risk"].action == "run"
