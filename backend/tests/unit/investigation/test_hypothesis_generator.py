"""The ``HypothesisGenerator`` port through its scripted fake: LLM output becomes validated
domain objects, and output that does not match the schema is rejected (S3, structured outputs)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from recon.investigation.adapters.outbound.scripted_hypotheses import ScriptedHypothesisGenerator
from recon.investigation.application.ports import (
    DiscrepancySnapshot,
    EvidenceItem,
    GeneratorOutputRejected,
    HypothesisGenerator,
)
from recon.investigation.domain.hypothesis import Analysis, FindingDraft, PlannedStep, ToolName
from recon.shared_kernel.money import Money

DISCREPANCY = DiscrepancySnapshot(
    id=uuid.UUID(int=1),
    run_id=uuid.UUID(int=2),
    type="refund_without_authorization",
    severity="high",
    expected_minor=0,
    actual_minor=4_500,
    delta_minor=4_500,
    currency="USD",
    status="open",
    detected_at=datetime(2026, 12, 1, tzinfo=UTC),
)
EVIDENCE_ID = uuid.UUID(int=10)
EVIDENCE = [EvidenceItem(EVIDENCE_ID, "refund", "refund R-1 of 45.00 USD, no authorization")]


def _finding(**overrides: Any) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "hypothesis": "The refund was issued without an authorization record.",
        "conclusion": "Refund R-1 has no matching authorization.",
        "confidence": "0.85",
        "evidence_ids": [str(EVIDENCE_ID)],
        "stated_amounts": [{"amount_minor": 4_500, "currency": "USD"}],
    }
    return finding | overrides


def _analysis(**overrides: Any) -> dict[str, Any]:
    analysis: dict[str, Any] = {"findings": [_finding()], "follow_up": None}
    return analysis | overrides


def test_a_scripted_plan_becomes_a_plan_naming_known_tools() -> None:
    generator = ScriptedHypothesisGenerator(
        plans=[
            {
                "steps": [
                    {"tool": "search_refunds", "reason": "find the refund"},
                    {"tool": "get_authorizations", "reason": "look for its authorization"},
                ]
            }
        ]
    )

    plan = generator.plan(DISCREPANCY)

    assert plan.steps == (
        PlannedStep(ToolName.SEARCH_REFUNDS, "find the refund"),
        PlannedStep(ToolName.GET_AUTHORIZATIONS, "look for its authorization"),
    )


def test_a_scripted_analysis_becomes_findings_that_cite_evidence_and_state_money() -> None:
    generator = ScriptedHypothesisGenerator(analyses=[_analysis()])

    analysis = generator.analyze(DISCREPANCY, EVIDENCE)

    assert analysis == Analysis(
        findings=(
            FindingDraft(
                hypothesis="The refund was issued without an authorization record.",
                conclusion="Refund R-1 has no matching authorization.",
                confidence=Decimal("0.85"),
                evidence_ids=frozenset({EVIDENCE_ID}),
                stated_amounts=(Money(4_500, "USD"),),
            ),
        ),
        follow_up=None,
    )
    assert not analysis.inconclusive


def test_an_analysis_asking_for_more_evidence_carries_its_follow_up_plan() -> None:
    follow_up = {"steps": [{"tool": "search_transactions", "reason": "find the payment"}]}
    generator = ScriptedHypothesisGenerator(analyses=[_analysis(findings=[], follow_up=follow_up)])

    analysis = generator.analyze(DISCREPANCY, EVIDENCE)

    assert analysis.findings == ()
    assert analysis.follow_up is not None
    assert analysis.follow_up.steps == (
        PlannedStep(ToolName.SEARCH_TRANSACTIONS, "find the payment"),
    )
    assert not analysis.inconclusive


def test_an_analysis_with_no_finding_and_no_follow_up_is_inconclusive() -> None:
    generator = ScriptedHypothesisGenerator(analyses=[_analysis(findings=[])])

    assert generator.analyze(DISCREPANCY, EVIDENCE).inconclusive


@pytest.mark.parametrize(
    "plan",
    [
        pytest.param({"steps": []}, id="no steps"),
        pytest.param({"steps": [{"tool": "delete_refund", "reason": "x"}]}, id="unknown tool"),
        pytest.param({"steps": [{"tool": "search_refunds", "reason": " "}]}, id="blank reason"),
        pytest.param({"steps": [{"tool": "search_refunds"}]}, id="missing reason"),
        pytest.param(
            {"steps": [{"tool": "search_refunds", "reason": "x", "sql": "DELETE"}]},
            id="unexpected field",
        ),
    ],
)
def test_a_plan_that_does_not_match_the_schema_is_rejected(plan: dict[str, Any]) -> None:
    generator = ScriptedHypothesisGenerator(plans=[plan])

    with pytest.raises(GeneratorOutputRejected):
        generator.plan(DISCREPANCY)


@pytest.mark.parametrize(
    "analysis",
    [
        pytest.param(_analysis(findings=[_finding(evidence_ids=[])]), id="no evidence ID"),
        pytest.param(_analysis(findings=[_finding(evidence_ids=["R-1"])]), id="not an ID"),
        pytest.param(_analysis(findings=[_finding(confidence="1.5")]), id="confidence above 1"),
        pytest.param(_analysis(findings=[_finding(confidence="-0.1")]), id="negative confidence"),
        pytest.param(_analysis(findings=[_finding(confidence="0.855")]), id="three decimals"),
        pytest.param(_analysis(findings=[_finding(conclusion="")]), id="blank conclusion"),
        pytest.param(_analysis(findings=[_finding(hypothesis="")]), id="blank hypothesis"),
        pytest.param(
            _analysis(
                findings=[_finding(stated_amounts=[{"amount_minor": 45.0, "currency": "USD"}])]
            ),
            id="float amount",
        ),
        pytest.param(
            _analysis(findings=[_finding(stated_amounts=[{"amount_minor": 1, "currency": "usd"}])]),
            id="bad currency",
        ),
        pytest.param(
            _analysis(follow_up={"steps": [{"tool": "search_refunds", "reason": "x"}]}),
            id="findings and a follow-up",
        ),
        pytest.param(_analysis(verdict="fraud"), id="unexpected field"),
    ],
)
def test_an_analysis_that_does_not_match_the_schema_is_rejected(analysis: dict[str, Any]) -> None:
    generator = ScriptedHypothesisGenerator(analyses=[analysis])

    with pytest.raises(GeneratorOutputRejected):
        generator.analyze(DISCREPANCY, EVIDENCE)


def test_the_scripted_generator_fails_when_its_script_runs_out() -> None:
    generator = ScriptedHypothesisGenerator()

    with pytest.raises(AssertionError, match="no scripted plan left"):
        generator.plan(DISCREPANCY)
    with pytest.raises(AssertionError, match="no scripted analysis left"):
        generator.analyze(DISCREPANCY, EVIDENCE)


def test_the_scripted_generator_names_its_model_and_prompt_version() -> None:
    generator: HypothesisGenerator = ScriptedHypothesisGenerator()  # mypy checks the port

    assert (generator.model, generator.prompt_version) == ("scripted", "scripted")
