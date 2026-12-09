import hashlib
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from recon.investigation.adapters.outbound.memory import InMemoryInvestigationUnitOfWork
from recon.investigation.application.agent_runs import (
    EvidenceNotInRun,
    FinishAgentRun,
    RecordCalculation,
    RecordEvidence,
    RecordFinding,
    RunNotFound,
    StartAgentRun,
)
from recon.investigation.application.update_case import CaseNotFound
from recon.investigation.domain.agent_run import AgentRun, RunFinished, RunStatus
from recon.investigation.domain.case import Priority, ReconciliationCase
from recon.investigation.domain.evidence import RecordKind, Reference
from recon.investigation.domain.hypothesis import FindingDraft
from recon.shared_kernel.money import Money
from recon.shared_kernel.ports import FixedClock, SequenceIdGenerator, UuidIdGenerator

AT = datetime(2026, 12, 9, 12, tzinfo=UTC)
CASE = uuid.UUID(int=500)
PAYMENT = Reference(RecordKind.PAYMENT, uuid.UUID(int=700))
REFUND = Reference(RecordKind.REFUND, uuid.UUID(int=701))
SNAPSHOT: dict[str, object] = {"id": str(PAYMENT.id), "amount_minor": 48323, "currency": "USD"}


def _uow() -> InMemoryInvestigationUnitOfWork:
    uow = InMemoryInvestigationUnitOfWork()
    uow.committed.cases[CASE] = ReconciliationCase.open(CASE, uuid.UUID(int=900), Priority.HIGH, AT)
    return uow


def _start(uow: InMemoryInvestigationUnitOfWork, thread_id: str = "thread-1") -> AgentRun:
    return StartAgentRun(uow, FixedClock(AT), UuidIdGenerator())(
        CASE,
        thread_id=thread_id,
        graph_version="g1",
        model="scripted",
        prompt_version="p1",
        trace_id="trace-1",
    )


def _draft(*evidence_ids: uuid.UUID) -> FindingDraft:
    return FindingDraft("refund not authorized", "the refund lacks an authorization",
                        Decimal("0.80"), frozenset(evidence_ids))  # fmt: skip


def test_starting_a_run_on_a_case_records_it_running_with_its_versions_and_trace() -> None:
    uow = _uow()

    run = _start(uow)

    assert uow.committed.agent_runs == {run.id: run}
    assert (run.case_id, run.thread_id, run.status, run.started_at, run.finished_at) == (
        CASE,
        "thread-1",
        RunStatus.RUNNING,
        AT,
        None,
    )
    assert (run.graph_version, run.model, run.prompt_version, run.trace_id) == (
        "g1",
        "scripted",
        "p1",
        "trace-1",
    )


def test_a_run_on_an_unknown_case_is_rejected_and_nothing_is_recorded() -> None:
    uow = InMemoryInvestigationUnitOfWork()

    with pytest.raises(CaseNotFound):
        _start(uow)

    assert uow.committed.agent_runs == {}


def test_starting_the_same_thread_again_returns_its_run_and_records_one() -> None:
    uow = _uow()

    first = _start(uow)
    again = _start(uow)

    assert again == first
    assert list(uow.committed.agent_runs) == [first.id]


def test_a_run_ends_once_with_its_status_and_token_counts() -> None:
    uow = _uow()
    run = _start(uow)
    finish = FinishAgentRun(uow, FixedClock(AT))

    ended = finish(run.id, RunStatus.INCONCLUSIVE, input_tokens=120, output_tokens=30)

    assert uow.committed.agent_runs[run.id] == ended
    assert (ended.status, ended.finished_at, ended.input_tokens, ended.output_tokens) == (
        RunStatus.INCONCLUSIVE,
        AT,
        120,
        30,
    )
    with pytest.raises(RunFinished):
        finish(run.id, RunStatus.COMPLETED)
    assert uow.committed.agent_runs[run.id] == ended


def test_a_run_cannot_end_as_running_or_end_when_unknown() -> None:
    uow = _uow()
    run = _start(uow)

    with pytest.raises(ValueError, match="running"):
        FinishAgentRun(uow, FixedClock(AT))(run.id, RunStatus.RUNNING)
    with pytest.raises(RunNotFound):
        FinishAgentRun(uow, FixedClock(AT))(uuid.UUID(int=1234), RunStatus.FAILED)
    assert uow.committed.agent_runs[run.id] == run


def test_evidence_keeps_the_snapshot_the_agent_saw_with_its_sha256() -> None:
    uow = _uow()
    run = _start(uow)

    evidence = RecordEvidence(uow, FixedClock(AT), SequenceIdGenerator())(run.id, PAYMENT, SNAPSHOT)

    assert uow.committed.evidence == {evidence.id: evidence}
    assert (evidence.case_id, evidence.agent_run_id, evidence.target) == (CASE, run.id, PAYMENT)
    assert (evidence.snapshot, evidence.captured_at) == (SNAPSHOT, AT)
    canonical = json.dumps(SNAPSHOT, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert evidence.snapshot_sha256 == hashlib.sha256(canonical.encode()).hexdigest()


@pytest.mark.parametrize("snapshot", [{}, {"amount": Decimal("1.00")}])
def test_evidence_with_an_empty_or_non_json_snapshot_is_rejected(
    snapshot: dict[str, object],
) -> None:
    uow = _uow()
    run = _start(uow)

    with pytest.raises(ValueError, match="snapshot"):
        RecordEvidence(uow, FixedClock(AT), SequenceIdGenerator())(run.id, PAYMENT, snapshot)

    assert uow.committed.evidence == {}


def test_a_finished_run_takes_no_more_evidence_or_findings() -> None:
    uow = _uow()
    run = _start(uow)
    ids = SequenceIdGenerator()
    evidence = RecordEvidence(uow, FixedClock(AT), ids)(run.id, PAYMENT, SNAPSHOT)
    FinishAgentRun(uow, FixedClock(AT))(run.id, RunStatus.COMPLETED)

    with pytest.raises(RunFinished):
        RecordEvidence(uow, FixedClock(AT), ids)(run.id, REFUND, SNAPSHOT)
    with pytest.raises(RunFinished):
        RecordFinding(uow, FixedClock(AT), ids)(run.id, _draft(evidence.id))

    assert list(uow.committed.evidence) == [evidence.id]
    assert uow.committed.findings == {}


def test_a_calculation_stores_its_result_and_its_ordered_input_records() -> None:
    uow = _uow()
    result = Money(-48323, "USD")

    calculation = RecordCalculation(uow, FixedClock(AT), SequenceIdGenerator())(
        CASE, "refund_impact_v1", result, (PAYMENT, REFUND)
    )

    assert uow.committed.calculations == {calculation.id: calculation}
    assert (calculation.case_id, calculation.formula_code, calculation.result) == (
        CASE,
        "refund_impact_v1",
        result,
    )
    assert (calculation.inputs, calculation.computed_at) == ((PAYMENT, REFUND), AT)


@pytest.mark.parametrize(
    "inputs",
    [(), (Reference(RecordKind.DOCUMENT_CHUNK, uuid.UUID(int=1)),)],
    ids=["no input", "a document chunk"],
)
def test_a_calculation_needs_source_records_with_amounts(inputs: tuple[Reference, ...]) -> None:
    uow = _uow()

    with pytest.raises(ValueError, match="input"):
        RecordCalculation(uow, FixedClock(AT), SequenceIdGenerator())(
            CASE, "refund_impact_v1", Money(1, "USD"), inputs
        )

    assert uow.committed.calculations == {}


def test_a_calculation_on_an_unknown_case_is_rejected() -> None:
    uow = InMemoryInvestigationUnitOfWork()

    with pytest.raises(CaseNotFound):
        RecordCalculation(uow, FixedClock(AT), SequenceIdGenerator())(
            CASE, "refund_impact_v1", Money(1, "USD"), (PAYMENT,)
        )

    assert uow.committed.calculations == {}


def test_a_finding_citing_evidence_of_its_run_is_recorded_with_it() -> None:
    uow = _uow()
    run = _start(uow)
    ids = SequenceIdGenerator()
    evidence = RecordEvidence(uow, FixedClock(AT), ids)(run.id, PAYMENT, SNAPSHOT)
    draft = _draft(evidence.id)

    finding = RecordFinding(uow, FixedClock(AT), ids)(run.id, draft)

    assert uow.committed.findings == {finding.id: finding}
    assert (finding.case_id, finding.agent_run_id, finding.draft, finding.recorded_at) == (
        CASE,
        run.id,
        draft,
        AT,
    )


def test_a_finding_citing_evidence_this_run_did_not_record_is_rejected() -> None:
    uow = _uow()
    other = _start(uow, thread_id="thread-0")
    ids = SequenceIdGenerator()
    elsewhere = RecordEvidence(uow, FixedClock(AT), ids)(other.id, PAYMENT, SNAPSHOT)
    run = _start(uow)
    mine = RecordEvidence(uow, FixedClock(AT), ids)(run.id, PAYMENT, SNAPSHOT)

    with pytest.raises(EvidenceNotInRun, match=str(elsewhere.id)):
        RecordFinding(uow, FixedClock(AT), ids)(run.id, _draft(mine.id, elsewhere.id))

    assert uow.committed.findings == {}
