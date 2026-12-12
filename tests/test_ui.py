from src.factory import build_workflow, load_claims, to_raw_claim
from src.llm import MockLLMClient
from ui import components as ui

CONFIG = {"risk_threshold": 0.7, "auto_approve_limit": 500.0}


def sample_batch():
    records = load_claims()
    decisions = build_workflow(MockLLMClient()).process_batch([to_raw_claim(r) for r in records]).results
    return records, {d.claim_id: d for d in decisions}


def test_reasons_read_as_sentences():
    _, decisions = sample_batch()
    assert ui.reason_sentences(decisions["C-1003"], CONFIG) == [
        "$1,240.00 is over the $500.00 auto-approval limit."]
    assert ui.reason_sentences(decisions["C-1004"], CONFIG) == [
        "Missing receipt. Ask the employee to resubmit."]
    assert ui.reason_sentences(decisions["C-1001"], CONFIG) == [
        "Every check passed and the amount is within the limit."]


def test_agent_steps_describe_skips_retries_and_failures():
    _, decisions = sample_batch()
    steps = {d: {s["key"]: s for s in ui.agent_steps(decisions[d])} for d in ("C-1001", "C-1009", "C-1010")}
    assert steps["C-1001"]["risk"]["state"] == "skipped"
    assert steps["C-1001"]["risk"]["note"] == "Skipped: trusted vendor and amount within the exempt limit."
    assert steps["C-1009"]["risk"]["state"] == "failed"
    assert steps["C-1009"]["risk"]["note"] == "No usable answer after 2 tries. It did not respond."
    assert steps["C-1010"]["risk"]["note"] == "Done on try 2. Earlier it answered about a different claim."
    assert steps["C-1010"]["risk"]["result"] == "0.10"


def test_html_escapes_claim_text():
    record = {"claim_id": "C-<1>", "employee_id": "E-1", "submitted_text": "<script>x</script>",
              "receipt_text": "Shop <b> | Total: $5.00"}
    html = ui.claim_slip(record)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "Shop &lt;b&gt;" in html


def test_ledger_totals():
    records, decisions = sample_batch()
    html = ui.ledger(records, list(decisions.values()))
    assert "$3,241.30" in html  # total claimed across the ten sample claims
    assert "$1,088.40" in html  # auto-approved: C-1001, C-1002, C-1008, C-1010
