import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


VENDORS_PATH = Path(__file__).resolve().parent.parent / "data" / "vendors.json"


def _load_trusted_vendors():
    try:
        with open(VENDORS_PATH, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
            return set(payload.get("trusted_vendors", []))
    except FileNotFoundError:
        return set()


TRUSTED_VENDORS = _load_trusted_vendors()

ROUTABLE_AGENTS = ("risk", "duplicate")


@dataclass
class RoutingDecision:
    agent: str
    action: str
    rule: Optional[dict] = None
    unknown_operator: Optional[str] = None


@dataclass
class RoutingPlan:
    decisions: dict = field(default_factory=dict)


def _resolve_value(value, config):
    if isinstance(value, dict) and "config" in value:
        return getattr(config, value["config"], None)
    return value

def _evaluate_condition(node, parsed_claim, config):
    if "all" in node:
        unknown_ops = set()
        result = True
        for child in node["all"]:
            child_result, child_unknown = _evaluate_condition(child, parsed_claim, config)
            unknown_ops |= child_unknown
            result = result and child_result
        return result, unknown_ops

    if "any" in node:
        unknown_ops = set()
        result = False
        for child in node["any"]:
            child_result, child_unknown = _evaluate_condition(child, parsed_claim, config)
            unknown_ops |= child_unknown
            result = result or child_result
        return result, unknown_ops

    op = node.get("op")

    if op == "amount_lte":
        if parsed_claim.amount is None:
            return False, set()
        value = _resolve_value(node.get("value"), config)
        if value is None:
            return False, set()
        return parsed_claim.amount <= value, set()

    if op == "amount_gt":
        if parsed_claim.amount is None:
            return False, set()
        value = _resolve_value(node.get("value"), config)
        if value is None:
            return False, set()
        return parsed_claim.amount > value, set()

    if op == "vendor_trusted":
        if not parsed_claim.vendor:
            return False, set()
        return parsed_claim.vendor in TRUSTED_VENDORS, set()

    if op == "batch_context_present":
        return bool(parsed_claim.batch_context_present), set()

    if op == "category_in":
        if not parsed_claim.category:
            return False, set()
        values = node.get("values", [])
        return parsed_claim.category in values, set()

    return False, {op}


def _evaluate_rule(rule, parsed_claim, config):
    if not rule:
        return "run", rule, set()

    skip_when = rule.get("skip_when")
    run_when = rule.get("run_when")

    if skip_when is not None:
        matched, unknown_ops = _evaluate_condition(skip_when, parsed_claim, config)
        if unknown_ops:
            return "run", rule, unknown_ops
        if matched:
            return "skip", rule, unknown_ops

    if run_when is not None:
        matched, unknown_ops = _evaluate_condition(run_when, parsed_claim, config)
        if unknown_ops:
            return "run", rule, unknown_ops
        return ("run" if matched else "skip"), rule, unknown_ops

    return "run", rule, set()


def evaluate(parsed_claim, config):
    decisions = {}
    routing_rules = config.routing_rules or {}
    for agent in ROUTABLE_AGENTS:
        rule = routing_rules.get(agent)
        action, matched_rule, unknown_ops = _evaluate_rule(rule, parsed_claim, config)
        decisions[agent] = RoutingDecision(
            agent=agent,
            action=action,
            rule=matched_rule,
            unknown_operator=next(iter(unknown_ops)) if unknown_ops else None,
        )
    return RoutingPlan(decisions=decisions)
