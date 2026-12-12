import math

import pytest

from src.factory import build_workflow
from src.llm import MockLLMClient
from src.models import AgentRegistry, WorkflowConfig
from src.workflow import Workflow
from tests.conftest import CLAIM_ID, duplicate, intake, policy, raw, risk

PRIOR = [{"claim_id": "C-0", "vendor": "Acme Supplies", "amount": 120.0, "date": "2026-11-01"}]


# --- Decisions ------------------------------------------------------------

def test_clean_claim_is_auto_approved(run):
    decision, _ = run()
    assert decision.status == "auto_approved"
    assert decision.reasons == []
    assert decision.amount == 120.0
    assert decision.policy_result == "compliant"
    assert decision.risk_score == 0.1


def test_missing_fields_need_more_info(run):
    decision, _ = run({"intake": intake(vendor=None, receipt_present=False)})
    assert decision.status == "needs_more_info"
    assert decision.reasons == ["MISSING_REQUIRED_FIELDS"]
    assert decision.missing_fields == ["vendor", "receipt"]


def test_missing_fields_outrank_duplicate_and_violation(run):
    decision, _ = run({"intake": intake(date=None), "policy": policy(result="violation"),
                       "duplicate": duplicate(is_duplicate=True, matched="C-0")},
                      batch_context=PRIOR)
    assert decision.status == "needs_more_info"


def test_duplicate_outranks_policy_violation(run):
    decision, _ = run({"policy": policy(result="violation"),
                       "duplicate": duplicate(is_duplicate=True, matched="C-0")},
                      batch_context=PRIOR)
    assert decision.status == "rejected"
    assert decision.reasons == ["DUPLICATE_CLAIM"]


def test_policy_violation_is_rejected(run):
    decision, _ = run({"policy": policy(result="violation")})
    assert decision.status == "rejected"
    assert decision.reasons == ["POLICY_VIOLATION"]


def test_escalation_reasons_accumulate(run):
    decision, _ = run({"policy": policy(result="ambiguous"), "risk": risk(score=0.9),
                       "intake": intake(amount=900.0)})
    assert decision.status == "escalated_human_review"
    assert decision.reasons == ["POLICY_AMBIGUOUS", "RISK_ABOVE_THRESHOLD", "AMOUNT_ABOVE_AUTO_LIMIT"]


@pytest.mark.parametrize("score, escalated", [(0.69, False), (0.7, True)])
def test_risk_threshold_is_inclusive(run, score, escalated):
    decision, _ = run({"risk": risk(score=score)}, risk_threshold=0.7)
    assert ("RISK_ABOVE_THRESHOLD" in decision.reasons) is escalated


@pytest.mark.parametrize("amount, escalated", [(500.0, False), (500.01, True)])
def test_auto_approve_limit_is_exclusive(run, amount, escalated):
    decision, _ = run({"intake": intake(amount=amount)}, auto_approve_limit=500.0)
    assert ("AMOUNT_ABOVE_AUTO_LIMIT" in decision.reasons) is escalated


def test_unavailable_agent_gives_partial_evidence(run):
    decision, _ = run({"risk": "UNAVAILABLE"})
    assert decision.status == "escalated_human_review"
    assert decision.reasons == ["PARTIAL_EVIDENCE"]
    assert decision.risk_score is None


def test_failed_intake_escalates_and_still_runs_policy(run):
    decision, llm = run({"intake": "UNAVAILABLE"})
    assert decision.status == "escalated_human_review"
    assert "PARTIAL_EVIDENCE" in decision.reasons
    assert decision.amount is None
    assert ("policy", CLAIM_ID, 0) in llm.calls


def test_failed_intake_does_not_hide_policy_violation(run):
    decision, _ = run({"intake": "UNAVAILABLE", "policy": policy(result="violation")})
    assert decision.status == "rejected"


# --- Retries and validation -------------------------------------------------

def test_retry_recovers_and_passes_session_index(run):
    decision, llm = run({"policy": ["not json at all", policy()]}, max_retries=1)
    assert decision.status == "auto_approved"
    assert [c for c in llm.calls if c[0] == "policy"] == [("policy", CLAIM_ID, 0), ("policy", CLAIM_ID, 1)]
    assert [(t.step, t.status) for t in decision.trace if t.step == "policy"] == [
        ("policy", "unavailable"), ("policy", "success")]


def test_max_retries_zero_means_one_attempt(run):
    decision, llm = run({"policy": ["not json", policy()]}, max_retries=0)
    assert sum(c[0] == "policy" for c in llm.calls) == 1
    assert "PARTIAL_EVIDENCE" in decision.reasons


def test_retries_stop_after_max(run):
    _, llm = run({"risk": "UNAVAILABLE"}, max_retries=2)
    assert sum(c[0] == "risk" for c in llm.calls) == 3


@pytest.mark.parametrize("agent, bad, code", [
    ("risk", risk(claim_id="C-other"), "WRONG_CLAIM_ID"),
    ("risk", risk(score=1.5), "RISK_SCORE_OUT_OF_RANGE"),
    ("risk", risk(score=-0.1), "RISK_SCORE_OUT_OF_RANGE"),
    ("risk", risk(score="0.4"), "RISK_SCORE_OUT_OF_RANGE"),
    ("risk", risk(score=True), "RISK_SCORE_OUT_OF_RANGE"),
    ("policy", policy(result="maybe"), "INVALID_RESPONSE"),
    ("intake", intake(amount=-5), "INVALID_RESPONSE"),
    ("intake", intake(amount="12"), "INVALID_RESPONSE"),
    ("intake", intake(vendor=42), "INVALID_RESPONSE"),
])
def test_invalid_responses_are_rejected_then_retried(run, agent, bad, code):
    good = {"risk": risk(), "policy": policy(), "intake": intake()}[agent]
    decision, _ = run({agent: [bad, good]}, max_retries=1)
    assert [(r.agent, r.code) for r in decision.rejected_responses] == [(agent, code)]
    assert decision.status == "auto_approved"


def test_nan_risk_score_is_rejected(run):
    decision, _ = run({"risk": '{"claim_id": "C-1", "risk_score": NaN, "flags": []}'}, max_retries=0)
    assert [r.code for r in decision.rejected_responses] == ["NAN_RISK_SCORE"]
    assert decision.reasons == ["PARTIAL_EVIDENCE"]


def test_every_failed_attempt_is_recorded(run):
    decision, _ = run({"risk": risk(score=2.0)}, max_retries=2)
    assert len(decision.rejected_responses) == 3


def test_fenced_json_is_accepted(run):
    fenced = '```json\n{"claim_id": "C-1", "risk_score": 0.2, "flags": []}\n```'
    decision, _ = run({"risk": fenced})
    assert decision.risk_score == 0.2


def test_unconfigured_agent_is_not_retried():
    llm = MockLLMClient({"intake": {CLAIM_ID: intake()}, "policy": {CLAIM_ID: policy()}})
    from src.agents.intake_agent import IntakeAgent
    from src.agents.policy_agent import PolicyAgent
    agents = AgentRegistry(intake=IntakeAgent(llm), policy=PolicyAgent(llm))
    decision = Workflow(agents, WorkflowConfig(max_retries=3)).process(raw())
    risk_trace = [(t.status, t.detail) for t in decision.trace if t.step == "risk"]
    assert risk_trace == [("unavailable", "agent not configured")]
    assert decision.reasons == ["PARTIAL_EVIDENCE"]


# --- Routing in the workflow -------------------------------------------------

def test_trusted_small_claim_skips_risk(run):
    decision, llm = run({"intake": intake(vendor="Uber", amount=40.0)})
    assert all(c[0] != "risk" for c in llm.calls)
    assert decision.routing[2]["agent"] == "risk" and decision.routing[2]["action"] == "skip"
    assert decision.status == "auto_approved"


def test_duplicate_runs_only_with_batch_context(run):
    _, llm = run()
    assert all(c[0] != "duplicate" for c in llm.calls)
    _, llm = run(batch_context=PRIOR)
    assert any(c[0] == "duplicate" for c in llm.calls)


def test_unknown_operator_runs_agent_and_is_traced(run):
    rules = {"risk": {"skip_when": {"op": "moon_phase"}}}
    decision, llm = run(routing_rules=rules)
    assert any(c[0] == "risk" for c in llm.calls)
    assert any(t.status == "unknown_operator" and t.detail == "moon_phase" for t in decision.trace)


# --- Batches ----------------------------------------------------------------

def test_batch_builds_duplicate_context_from_parsed_claims():
    responses = {"intake": {}, "policy": {}, "risk": {}, "duplicate": {}}
    for cid in ("A", "B", "C"):
        responses["intake"][cid] = intake(cid)
        responses["policy"][cid] = policy(cid)
        responses["risk"][cid] = risk(cid)
        responses["duplicate"][cid] = duplicate(cid, is_duplicate=cid == "C", matched="A")
    responses["intake"]["B"] = "UNAVAILABLE"  # B never parses, so it is not context
    llm = MockLLMClient(responses)
    workflow = build_workflow(llm, policy_rules=[], max_retries=0)
    captured = []
    duplicate_agent = workflow._agents.get("duplicate")
    original = duplicate_agent.evaluate
    duplicate_agent.evaluate = lambda p, ctx, session=0: captured.append(list(ctx)) or original(p, ctx, session)

    results = workflow.process_batch([raw("A"), raw("B"), raw("C")]).results

    assert [r.status for r in results] == ["auto_approved", "escalated_human_review", "rejected"]
    assert [[c["claim_id"] for c in ctx] for ctx in captured] == [["A"], ["A"]]


def test_batch_continues_after_unexpected_error():
    llm = MockLLMClient({"intake": {"OK": intake("OK")}, "policy": {"OK": policy("OK")},
                         "risk": {"OK": risk("OK")}})
    workflow = build_workflow(llm, policy_rules=[])
    results = workflow.process_batch([None, raw("OK")]).results
    assert results[0].status == "error"
    assert results[0].trace[0].step == "workflow"
    assert results[1].status == "auto_approved"


def test_infinite_amount_is_invalid(run):
    decision, _ = run({"intake": [intake(amount=math.inf), intake()]})
    assert [r.code for r in decision.rejected_responses] == ["INVALID_RESPONSE"]
