"""Expense claim workflow orchestration."""

import json
import math

from src.models import (
    AgentUnavailableError, BatchResult, ClaimDecision, DuplicateFinding,
    ParsedClaim, PolicyFinding, PolicyResult, Reason, RejectedResponse,
    REQUIRED_FIELDS, RiskFinding, Status, TraceEvent, ValidationCode,
)
from src.routing import evaluate as evaluate_routing

INVALID = ValidationCode.INVALID_RESPONSE.value


class Workflow:
    def __init__(self, agents, config):
        self._agents = agents
        self._config = config

    @staticmethod
    def _validate(name, finding, claim_id):
        expected = {"intake": ParsedClaim, "policy": PolicyFinding,
                    "risk": RiskFinding, "duplicate": DuplicateFinding}[name]
        if not isinstance(finding, expected):
            return INVALID
        if finding.claim_id != claim_id:
            return ValidationCode.WRONG_CLAIM_ID.value
        if name == "intake":
            amount = finding.amount
            if (amount is not None and
                    (isinstance(amount, bool) or not isinstance(amount, (int, float))
                     or not math.isfinite(amount) or amount < 0)):
                return INVALID
            if (any(x is not None and not isinstance(x, str) for x in
                    (finding.employee_id, finding.vendor, finding.category, finding.date))
                    or type(finding.receipt_present) is not bool
                    or not isinstance(finding.missing_fields, list)):
                return INVALID
        elif name == "policy":
            if (finding.result not in {x.value for x in PolicyResult}
                    or not isinstance(finding.rule_ids, list)
                    or not all(isinstance(x, str) for x in finding.rule_ids)):
                return INVALID
        elif name == "risk":
            score = finding.risk_score
            if isinstance(score, float) and math.isnan(score):
                return ValidationCode.NAN_RISK_SCORE.value
            if (isinstance(score, bool) or not isinstance(score, (int, float))
                    or not math.isfinite(score) or not 0 <= score <= 1):
                return ValidationCode.RISK_SCORE_OUT_OF_RANGE.value
            if (not isinstance(finding.flags, list)
                    or not all(isinstance(x, str) for x in finding.flags)):
                return INVALID
        elif (type(finding.is_duplicate) is not bool
              or (finding.matched_claim_id is not None
                  and not isinstance(finding.matched_claim_id, str))):
            return INVALID
        return None

    def _run(self, name, claim_id, args, trace, rejected):
        agent = self._agents.get(name)
        if agent is None:
            trace.append(TraceEvent(name, "unavailable", "agent not configured"))
            return None
        for attempt in range(max(0, int(self._config.max_retries)) + 1):
            try:
                finding = agent.evaluate(*args, session=attempt)
                code = self._validate(name, finding, claim_id)
                if code is None:
                    trace.append(TraceEvent(name, "success"))
                    return finding
                rejected.append(RejectedResponse(name, code))
                trace.append(TraceEvent(name, "rejected", code))
            except AgentUnavailableError as exc:
                trace.append(TraceEvent(name, "unavailable", str(exc)))
            except (TypeError, ValueError, KeyError, AttributeError) as exc:
                rejected.append(RejectedResponse(name, INVALID))
                trace.append(TraceEvent(name, "rejected", type(exc).__name__))
        return None

    def _process(self, claim, batch_context):
        decision = ClaimDecision(claim_id=claim.claim_id, status=Status.ERROR.value)
        trace, rejected = decision.trace, decision.rejected_responses
        parsed = self._run("intake", claim.claim_id, (claim,), trace, rejected)
        evidence = parsed or ParsedClaim(claim_id=claim.claim_id,
                                         employee_id=claim.employee_id)
        evidence.batch_context_present = bool(batch_context)
        if parsed is not None:
            decision.amount = parsed.amount
            decision.missing_fields = [
                name for name in REQUIRED_FIELDS
                if (not parsed.receipt_present if name == "receipt"
                    else getattr(parsed, name) is None)
            ]

        policy = self._run("policy", claim.claim_id, (evidence,), trace, rejected)
        if policy is not None:
            decision.policy_result = policy.result
        plan = evaluate_routing(evidence, self._config)
        decision.routing = [{"agent": name, "action": "run"}
                            for name in ("intake", "policy")]
        findings = {}
        for name in ("risk", "duplicate"):
            route = plan.decisions[name]
            entry = {"agent": name, "action": route.action}
            if route.rule is not None:
                entry["rule"] = route.rule
            decision.routing.append(entry)
            if route.unknown_operator is not None:
                trace.append(TraceEvent(name, "unknown_operator",
                                        str(route.unknown_operator)))
            if route.action == "skip":
                trace.append(TraceEvent(name, "skipped",
                                        json.dumps(route.rule, sort_keys=True)))
                continue
            args = (evidence, batch_context) if name == "duplicate" else (evidence,)
            findings[name] = self._run(name, claim.claim_id, args, trace, rejected)

        risk, duplicate = findings.get("risk"), findings.get("duplicate")
        if risk is not None:
            decision.risk_score = risk.risk_score
        if decision.missing_fields:
            decision.status = Status.NEEDS_MORE_INFO.value
            decision.reasons = [Reason.MISSING_REQUIRED_FIELDS.value]
        elif duplicate is not None and duplicate.is_duplicate:
            decision.status = Status.REJECTED.value
            decision.reasons = [Reason.DUPLICATE_CLAIM.value]
        elif policy is not None and policy.result == PolicyResult.VIOLATION.value:
            decision.status = Status.REJECTED.value
            decision.reasons = [Reason.POLICY_VIOLATION.value]
        else:
            reasons = []
            if policy is not None and policy.result == PolicyResult.AMBIGUOUS.value:
                reasons.append(Reason.POLICY_AMBIGUOUS.value)
            if (parsed is None or policy is None or
                    any(findings.get(name) is None
                        for name in ("risk", "duplicate")
                        if plan.decisions[name].action == "run")):
                reasons.append(Reason.PARTIAL_EVIDENCE.value)
            if risk is not None and risk.risk_score >= self._config.risk_threshold:
                reasons.append(Reason.RISK_ABOVE_THRESHOLD.value)
            if decision.amount is not None and decision.amount > self._config.auto_approve_limit:
                reasons.append(Reason.AMOUNT_ABOVE_AUTO_LIMIT.value)
            decision.reasons = reasons
            decision.status = (Status.ESCALATED_HUMAN_REVIEW.value if reasons
                               else Status.AUTO_APPROVED.value)
        return decision, parsed

    def process(self, claim, batch_context=None):
        """Process a claim, optionally comparing it with earlier batch claims."""
        return self._process(claim, batch_context or [])[0]

    def process_batch(self, claims):
        """Continue on individual errors and retain prior structured claims."""
        results, context = [], []
        for claim in claims:
            try:
                decision, parsed = self._process(claim, context)
                results.append(decision)
                if parsed is not None:
                    context.append({
                        "claim_id": parsed.claim_id, "employee_id": parsed.employee_id,
                        "amount": parsed.amount, "vendor": parsed.vendor,
                        "category": parsed.category, "date": parsed.date,
                        "receipt_present": parsed.receipt_present,
                    })
            except Exception as exc:
                results.append(ClaimDecision(
                    claim_id=getattr(claim, "claim_id", ""),
                    status=Status.ERROR.value,
                    trace=[TraceEvent("workflow", "error", str(exc))],
                ))
        return BatchResult(results=results)
