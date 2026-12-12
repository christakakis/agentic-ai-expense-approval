from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ValidationCode(str, Enum):
    INVALID_RESPONSE = "INVALID_RESPONSE"
    WRONG_CLAIM_ID = "WRONG_CLAIM_ID"
    RISK_SCORE_OUT_OF_RANGE = "RISK_SCORE_OUT_OF_RANGE"
    NAN_RISK_SCORE = "NAN_RISK_SCORE"


class Reason(str, Enum):
    MISSING_REQUIRED_FIELDS = "MISSING_REQUIRED_FIELDS"
    DUPLICATE_CLAIM = "DUPLICATE_CLAIM"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    POLICY_AMBIGUOUS = "POLICY_AMBIGUOUS"
    PARTIAL_EVIDENCE = "PARTIAL_EVIDENCE"
    RISK_ABOVE_THRESHOLD = "RISK_ABOVE_THRESHOLD"
    AMOUNT_ABOVE_AUTO_LIMIT = "AMOUNT_ABOVE_AUTO_LIMIT"


class ErrorCode(str, Enum):
    PROCESSING_ERROR = "PROCESSING_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"


class Status(str, Enum):
    AUTO_APPROVED = "auto_approved"
    REJECTED = "rejected"
    ESCALATED_HUMAN_REVIEW = "escalated_human_review"
    NEEDS_MORE_INFO = "needs_more_info"
    ERROR = "error"


class PolicyResult(str, Enum):
    COMPLIANT = "compliant"
    VIOLATION = "violation"
    AMBIGUOUS = "ambiguous"


class AgentUnavailableError(Exception):
    pass


REQUIRED_FIELDS = ("amount", "vendor", "category", "receipt", "date")


@dataclass
class WorkflowConfig:
    auto_approve_limit: float = 500.0
    risk_threshold: float = 0.7
    risk_exempt_limit: float = 100.0
    routing_rules: dict = field(default_factory=dict)
    max_retries: int = 1


@dataclass
class RawClaim:
    claim_id: str
    employee_id: str
    submitted_text: str
    receipt_text: Optional[str] = None
    submitted_at: Optional[str] = None


@dataclass
class ParsedClaim:
    claim_id: str
    employee_id: Optional[str] = None
    amount: Optional[float] = None
    vendor: Optional[str] = None
    category: Optional[str] = None
    date: Optional[str] = None
    receipt_present: bool = False
    batch_context_present: bool = False
    missing_fields: list = field(default_factory=list)


@dataclass
class PolicyFinding:
    claim_id: str
    result: str
    rule_ids: list = field(default_factory=list)


@dataclass
class RiskFinding:
    claim_id: str
    risk_score: float
    flags: list = field(default_factory=list)


@dataclass
class DuplicateFinding:
    claim_id: str
    is_duplicate: bool
    matched_claim_id: Optional[str] = None


@dataclass
class StepResult:
    agent: str
    status: str
    finding: Optional[dict] = None
    validation_code: Optional[str] = None


@dataclass
class TraceEvent:
    step: str
    status: str
    detail: Optional[str] = None


@dataclass
class RejectedResponse:
    agent: str
    code: str


@dataclass
class ClaimDecision:
    claim_id: str
    status: str
    amount: Optional[float] = None
    policy_result: Optional[str] = None
    risk_score: Optional[float] = None
    reasons: list = field(default_factory=list)
    missing_fields: list = field(default_factory=list)
    routing: list = field(default_factory=list)
    rejected_responses: list = field(default_factory=list)
    trace: list = field(default_factory=list)


@dataclass
class BatchResult:
    results: list = field(default_factory=list)


class AgentRegistry:

    def __init__(self, intake=None, policy=None, risk=None, duplicate=None):
        self._agents = {
            "intake": intake,
            "policy": policy,
            "risk": risk,
            "duplicate": duplicate,
        }

    def get(self, name):
        return self._agents.get(name)
