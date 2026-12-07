"""What the LLM may hand the investigation (ADR-0005): a plan naming read-only tools, and an
analysis made of finding drafts, a follow-up plan, or nothing (inconclusive). A draft is not
yet a finding: ``verify_findings`` checks its evidence IDs and amounts against the run."""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from recon.shared_kernel.money import Money


class ToolName(StrEnum):
    """The six read-only tools of the investigation (phase 4, S2)."""

    SEARCH_TRANSACTIONS = "search_transactions"
    SEARCH_REFUNDS = "search_refunds"
    GET_AUTHORIZATIONS = "get_authorizations"
    SEARCH_POLICIES = "search_policies"
    CALCULATE_IMPACT = "calculate_impact"
    GET_CASE_EVIDENCE = "get_case_evidence"


def _require_text(value: str, what: str) -> None:
    if not value.strip():
        raise ValueError(f"{what} must not be blank")


@dataclass(frozen=True, slots=True)
class PlannedStep:
    tool: ToolName
    reason: str

    def __post_init__(self) -> None:
        _require_text(self.reason, "a planned step's reason")


@dataclass(frozen=True, slots=True)
class InvestigationPlan:
    steps: tuple[PlannedStep, ...]

    def __post_init__(self) -> None:
        if not self.steps:
            raise ValueError("a plan has at least one step")


@dataclass(frozen=True, slots=True)
class FindingDraft:
    hypothesis: str
    conclusion: str
    confidence: Decimal  # 0 to 1, two decimals: investigation.findings.confidence NUMERIC(3,2)
    evidence_ids: frozenset[uuid.UUID]
    stated_amounts: tuple[Money, ...] = ()  # checked against stored calculations (S6)

    def __post_init__(self) -> None:
        _require_text(self.hypothesis, "a finding's hypothesis")
        _require_text(self.conclusion, "a finding's conclusion")
        exponent = self.confidence.as_tuple().exponent
        if not (Decimal(0) <= self.confidence <= Decimal(1)) or (
            isinstance(exponent, int) and exponent < -2
        ):
            raise ValueError(f"confidence must be 0 to 1 with two decimals, got {self.confidence}")
        if not self.evidence_ids:
            raise ValueError("a finding cites at least one evidence ID")


@dataclass(frozen=True, slots=True)
class Analysis:
    findings: tuple[FindingDraft, ...]
    follow_up: InvestigationPlan | None = None

    def __post_init__(self) -> None:
        if self.findings and self.follow_up is not None:
            raise ValueError("an analysis either concludes or asks for more evidence, not both")

    @property
    def inconclusive(self) -> bool:
        """No finding and nothing more to look for: the evidence is missing (S5)."""
        return not self.findings and self.follow_up is None
