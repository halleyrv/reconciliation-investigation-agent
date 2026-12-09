"""Scripted ``HypothesisGenerator`` for tests: returns fixed LLM outputs in order, parsed through
the same schema as a real provider (ADR-0005). Never calls a model."""

from collections.abc import Sequence
from typing import Any

from recon.investigation.adapters.outbound.llm.schema import parse_analysis, parse_plan
from recon.investigation.application.ports import DiscrepancySnapshot, EvidenceItem
from recon.investigation.domain.hypothesis import Analysis, InvestigationPlan


class ScriptedHypothesisGenerator:
    model = "scripted"
    prompt_version = "scripted"

    def __init__(self, plans: Sequence[Any] = (), analyses: Sequence[Any] = ()) -> None:
        self._plans = list(plans)
        self._analyses = list(analyses)

    def plan(self, discrepancy: DiscrepancySnapshot) -> InvestigationPlan:
        if not self._plans:
            raise AssertionError("no scripted plan left")
        return parse_plan(self._plans.pop(0))

    def analyze(
        self, discrepancy: DiscrepancySnapshot, evidence: Sequence[EvidenceItem]
    ) -> Analysis:
        if not self._analyses:
            raise AssertionError("no scripted analysis left")
        return parse_analysis(self._analyses.pop(0))
