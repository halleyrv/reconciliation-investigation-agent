"""The structured-output schema of the LLM (S3): what a provider adapter asks the model for and
validates its answer against, then maps to domain objects. The scripted fake parses through the
same models, so a rejection behaves the same with or without a real provider."""

import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, StrictInt, ValidationError

from recon.investigation.application.ports import GeneratorOutputRejected
from recon.investigation.domain.hypothesis import (
    Analysis,
    FindingDraft,
    InvestigationPlan,
    PlannedStep,
    ToolName,
)
from recon.shared_kernel.money import Money


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StepOutput(_Strict):
    tool: ToolName
    reason: str


class PlanOutput(_Strict):
    steps: list[StepOutput]

    def to_domain(self) -> InvestigationPlan:
        return InvestigationPlan(tuple(PlannedStep(s.tool, s.reason) for s in self.steps))


class AmountOutput(_Strict):
    amount_minor: StrictInt
    currency: str


class FindingOutput(_Strict):
    hypothesis: str
    conclusion: str
    confidence: Decimal
    evidence_ids: list[uuid.UUID]
    stated_amounts: list[AmountOutput]


class AnalysisOutput(_Strict):
    findings: list[FindingOutput]
    follow_up: PlanOutput | None

    def to_domain(self) -> Analysis:
        return Analysis(
            tuple(
                FindingDraft(
                    f.hypothesis,
                    f.conclusion,
                    f.confidence,
                    frozenset(f.evidence_ids),
                    tuple(Money(a.amount_minor, a.currency) for a in f.stated_amounts),
                )
                for f in self.findings
            ),
            self.follow_up.to_domain() if self.follow_up is not None else None,
        )


def parse_plan(raw: Any) -> InvestigationPlan:
    try:
        return PlanOutput.model_validate(raw).to_domain()
    except (ValidationError, ValueError) as error:
        raise GeneratorOutputRejected(f"plan rejected: {error}") from error


def parse_analysis(raw: Any) -> Analysis:
    try:
        return AnalysisOutput.model_validate(raw).to_domain()
    except (ValidationError, ValueError) as error:
        raise GeneratorOutputRejected(f"analysis rejected: {error}") from error
