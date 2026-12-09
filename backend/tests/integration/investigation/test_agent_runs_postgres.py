import hashlib
import json
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from recon.investigation.adapters.outbound.sql import SqlAlchemyInvestigationUnitOfWork
from recon.investigation.application.agent_runs import (
    FinishAgentRun,
    RecordCalculation,
    RecordEvidence,
    RecordFinding,
    StartAgentRun,
)
from recon.investigation.application.update_case import CaseNotFound
from recon.investigation.domain.agent_run import AgentRun, RunFinished, RunStatus
from recon.investigation.domain.evidence import RecordKind, Reference
from recon.investigation.domain.hypothesis import FindingDraft
from recon.shared_kernel.actor import Actor
from recon.shared_kernel.money import Money
from recon.shared_kernel.ports import SystemClock, UuidIdGenerator
from tests.integration.investigation.test_cases_postgres import (
    _a_discrepancy,
    _open_case,
    _rows,
    reconciled,
)

__all__ = ["reconciled"]


def _uow(engine: Engine) -> SqlAlchemyInvestigationUnitOfWork:
    return SqlAlchemyInvestigationUnitOfWork(sessionmaker(engine), actor=Actor.system("test"))


def _start(engine: Engine, case_id: uuid.UUID, thread_id: str = "thread-1") -> AgentRun:
    return StartAgentRun(_uow(engine), SystemClock(), UuidIdGenerator())(
        case_id,
        thread_id=thread_id,
        graph_version="g1",
        model="scripted",
        prompt_version="p1",
        trace_id="trace-1",
    )


def _payment(engine: Engine) -> Reference:
    [(payment_id,)] = _rows(engine, "SELECT id FROM ingestion.payments ORDER BY id LIMIT 1")
    assert isinstance(payment_id, uuid.UUID)
    return Reference(RecordKind.PAYMENT, payment_id)


@pytest.fixture
def case_id(reconciled: Engine) -> uuid.UUID:
    return _open_case(reconciled)(_a_discrepancy(reconciled)[0]).case.id


def test_an_investigation_persists_its_run_evidence_calculation_and_finding(
    reconciled: Engine,
    case_id: uuid.UUID,
) -> None:
    payment = _payment(reconciled)
    run = _start(reconciled, case_id)
    assert _start(reconciled, case_id) == run  # the same thread again
    calculation = RecordCalculation(_uow(reconciled), SystemClock(), UuidIdGenerator())(
        case_id, "refund_impact_v1", Money(-48323, "USD"), (payment, payment)
    )
    record = RecordEvidence(_uow(reconciled), SystemClock(), UuidIdGenerator())
    seen = record(run.id, payment, {"id": str(payment.id), "amount_minor": 48323, "note": "é"})
    computed = record(run.id, Reference(RecordKind.CALCULATION, calculation.id), {"r": -48323})
    draft = FindingDraft("h", "c", Decimal("0.75"), frozenset({seen.id, computed.id}))
    finding = RecordFinding(_uow(reconciled), SystemClock(), UuidIdGenerator())(run.id, draft)
    FinishAgentRun(_uow(reconciled), SystemClock())(run.id, RunStatus.COMPLETED, 10, 2)

    assert _rows(
        reconciled,
        "SELECT case_id, thread_id, graph_version, model, prompt_version, trace_id, status,"
        " input_tokens, output_tokens, finished_at IS NOT NULL FROM investigation.agent_runs",
    ) == [(case_id, "thread-1", "g1", "scripted", "p1", "trace-1", "completed", 10, 2, True)]
    assert _rows(
        reconciled,
        "SELECT case_id, formula_code, result_minor, currency FROM investigation.calculations",
    ) == [(case_id, "refund_impact_v1", -48323, "USD")]
    assert _rows(
        reconciled,
        "SELECT ordinal, payment_id FROM investigation.calculation_inputs ORDER BY ordinal",
    ) == [(0, payment.id), (1, payment.id)]
    stored = _rows(
        reconciled,
        "SELECT id, payment_id, calculation_id, snapshot, snapshot_sha256"
        " FROM investigation.evidence ORDER BY captured_at, payment_id NULLS LAST",
    )
    assert [r[:3] for r in stored] == [
        (seen.id, payment.id, None),
        (computed.id, None, calculation.id),
    ]
    for _, _, _, snapshot, sha256 in stored:  # register R5: the stored snapshot hashes back
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        assert sha256 == hashlib.sha256(canonical.encode()).hexdigest()
    assert _rows(
        reconciled,
        "SELECT id, case_id, agent_run_id, hypothesis, conclusion, confidence"
        " FROM investigation.findings",
    ) == [(finding.id, case_id, run.id, "h", "c", Decimal("0.75"))]
    assert set(
        _rows(reconciled, "SELECT finding_id, evidence_id FROM investigation.finding_evidence")
    ) == {(finding.id, seen.id), (finding.id, computed.id)}


def test_a_run_on_an_unknown_case_records_nothing(reconciled: Engine) -> None:
    with pytest.raises(CaseNotFound):
        _start(reconciled, uuid.uuid4())

    assert _rows(reconciled, "SELECT id FROM investigation.agent_runs") == []


def test_a_run_ends_once(reconciled: Engine, case_id: uuid.UUID) -> None:
    run = _start(reconciled, case_id)
    finish = FinishAgentRun(_uow(reconciled), SystemClock())
    finish(run.id, RunStatus.FAILED)

    with pytest.raises(RunFinished):
        finish(run.id, RunStatus.COMPLETED)

    assert _rows(reconciled, "SELECT status FROM investigation.agent_runs") == [("failed",)]
    with pytest.raises(IntegrityError), reconciled.begin() as connection:
        connection.execute(text("UPDATE investigation.agent_runs SET finished_at = NULL"))


def _insert_evidence(engine: Engine, run: AgentRun, **targets: uuid.UUID) -> None:
    columns = "".join(f", {c}" for c in targets)
    values = "".join(f", :{c}" for c in targets)
    with engine.begin() as connection:
        connection.execute(
            text(
                f"INSERT INTO investigation.evidence (id, case_id, agent_run_id{columns},"
                f" snapshot, snapshot_sha256, captured_at) VALUES (:id, :case_id, :run{values},"
                " '{}', repeat('0', 64), now())"
            ),
            {"id": uuid.uuid4(), "case_id": run.case_id, "run": run.id, **targets},
        )


def test_the_database_rejects_evidence_pointing_to_zero_or_two_targets(
    reconciled: Engine,
    case_id: uuid.UUID,
) -> None:
    run = _start(reconciled, case_id)
    payment = _payment(reconciled)
    [(refund_id,)] = _rows(reconciled, "SELECT id FROM ingestion.refunds LIMIT 1")
    assert isinstance(refund_id, uuid.UUID)

    with pytest.raises(IntegrityError):
        _insert_evidence(reconciled, run)
    with pytest.raises(IntegrityError):
        _insert_evidence(reconciled, run, payment_id=payment.id, refund_id=refund_id)
    _insert_evidence(reconciled, run, payment_id=payment.id)


def _insert_finding(engine: Engine, run: AgentRun, *evidence_ids: uuid.UUID) -> None:
    finding_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO investigation.findings (id, case_id, agent_run_id, hypothesis,"
                " conclusion, confidence, recorded_at) VALUES (:id, :case_id, :run, 'h', 'c',"
                " 0.5, now())"
            ),
            {"id": finding_id, "case_id": run.case_id, "run": run.id},
        )
        for evidence_id in evidence_ids:
            connection.execute(
                text(
                    "INSERT INTO investigation.finding_evidence"
                    " (finding_id, agent_run_id, evidence_id) VALUES (:f, :run, :e)"
                ),
                {"f": finding_id, "run": run.id, "e": evidence_id},
            )


def test_the_database_rejects_a_finding_without_evidence_or_with_another_runs_evidence(
    reconciled: Engine,
    case_id: uuid.UUID,
) -> None:
    payment = _payment(reconciled)
    other = _start(reconciled, case_id, thread_id="thread-0")
    record = RecordEvidence(_uow(reconciled), SystemClock(), UuidIdGenerator())
    elsewhere = record(other.id, payment, {"id": str(payment.id)})
    run = _start(reconciled, case_id)
    mine = record(run.id, payment, {"id": str(payment.id)})

    with pytest.raises(IntegrityError, match="cites no evidence"):
        _insert_finding(reconciled, run)
    with pytest.raises(IntegrityError):
        _insert_finding(reconciled, run, elsewhere.id)
    _insert_finding(reconciled, run, mine.id)

    assert len(_rows(reconciled, "SELECT id FROM investigation.findings")) == 1


def test_a_finished_run_records_no_more_evidence(
    reconciled: Engine,
    case_id: uuid.UUID,
) -> None:
    payment = _payment(reconciled)
    run = _start(reconciled, case_id)
    FinishAgentRun(_uow(reconciled), SystemClock())(run.id, RunStatus.INCONCLUSIVE)

    with pytest.raises(RunFinished):
        RecordEvidence(_uow(reconciled), SystemClock(), UuidIdGenerator())(
            run.id, payment, {"id": str(payment.id)}
        )

    assert _rows(reconciled, "SELECT id FROM investigation.evidence") == []
