"""End-to-end run over the bundled sample claims with the scripted mock backend."""

import json

from src.cli import main
from src.factory import build_workflow, load_claims, to_raw_claim
from src.llm import MockLLMClient

EXPECTED = {
    "C-1001": ("auto_approved", []),
    "C-1002": ("auto_approved", []),
    "C-1003": ("escalated_human_review", ["AMOUNT_ABOVE_AUTO_LIMIT"]),
    "C-1004": ("needs_more_info", ["MISSING_REQUIRED_FIELDS"]),
    "C-1005": ("rejected", ["DUPLICATE_CLAIM"]),
    "C-1006": ("rejected", ["POLICY_VIOLATION"]),
    "C-1007": ("escalated_human_review", ["POLICY_AMBIGUOUS", "RISK_ABOVE_THRESHOLD"]),
    "C-1008": ("auto_approved", []),
    "C-1009": ("escalated_human_review", ["PARTIAL_EVIDENCE"]),
    "C-1010": ("auto_approved", []),
}


def test_sample_batch_outcomes():
    workflow = build_workflow(MockLLMClient())
    results = workflow.process_batch([to_raw_claim(r) for r in load_claims()]).results
    assert {d.claim_id: (d.status, d.reasons) for d in results} == EXPECTED


def test_cli_json_output(capsys):
    assert main(["--backend", "mock", "--json"]) == 0
    decisions = json.loads(capsys.readouterr().out)
    assert {d["claim_id"]: d["status"] for d in decisions} == {k: v[0] for k, v in EXPECTED.items()}


def test_cli_single_claim_has_no_batch_context(capsys):
    assert main(["--backend", "mock", "--claim-id", "C-1005"]) == 0
    assert "auto_approved" in capsys.readouterr().out


def test_cli_unknown_claim_fails():
    assert main(["--backend", "mock", "--claim-id", "C-404"]) == 1
