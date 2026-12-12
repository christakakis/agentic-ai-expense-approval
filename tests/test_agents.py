import json

import pytest

from src.agents.base import BaseAgent
from src.agents.intake_agent import IntakeAgent
from src.llm import MockLLMClient
from src.models import AgentUnavailableError
from tests.conftest import intake, raw


@pytest.mark.parametrize("raw_text", [
    '{"a": 1}',
    '  {"a": 1}  ',
    '```json\n{"a": 1}\n```',
    '```\n{"a": 1}\n```',
])
def test_strip_fences(raw_text):
    assert json.loads(BaseAgent._strip_fences(raw_text)) == {"a": 1}


@pytest.mark.parametrize("reply", ["UNAVAILABLE", "I think it is fine", ""])
def test_unusable_replies_raise_unavailable(reply):
    agent = IntakeAgent(MockLLMClient({"intake": {"C-1": reply}}))
    with pytest.raises(AgentUnavailableError):
        agent.evaluate(raw())


def test_intake_computes_missing_fields_and_keeps_employee():
    agent = IntakeAgent(MockLLMClient({"intake": {"C-1": intake(amount=None, receipt_present=False)}}))
    parsed = agent.evaluate(raw())
    assert parsed.missing_fields == ["amount", "receipt"]
    assert parsed.employee_id == "E-1"


def test_mock_replays_sessions_and_repeats_last():
    llm = MockLLMClient({"risk": {"C-1": ["first", {"x": 1}]}})
    replies = [llm.complete("risk", "C-1", session, "prompt") for session in range(3)]
    assert replies == ["first", '{"x": 1}', '{"x": 1}']
    assert llm.complete("risk", "C-404", 0, "prompt") == "UNAVAILABLE"
