"""PostgreSQL persistence of the Investigation context.

Discrepancies are read from Reconciliation's tables with read-only SQL (bounded-contexts.md:
foreign keys point upstream only); no Reconciliation code is imported.
"""

import uuid
from types import TracebackType
from typing import Self

from sqlalchemy import Row, column, select, table, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from recon.investigation.adapters.outbound.orm import (
    AgentRunRow,
    CalculationInputRow,
    CalculationRow,
    CaseRow,
    EvidenceRow,
    FindingEvidenceRow,
    FindingRow,
    OutboxRow,
)
from recon.investigation.application.ports import (
    CaseDetail,
    CaseFilter,
    DiscrepancySnapshot,
    DiscrepancyView,
    HistoryEntry,
    RecordRef,
)
from recon.investigation.domain.agent_run import AgentRun, RunStatus
from recon.investigation.domain.case import (
    CaseStatus,
    CloseReason,
    Priority,
    ReconciliationCase,
)
from recon.investigation.domain.evidence import Calculation, Evidence, Finding
from recon.shared_kernel.actor import Actor, ActorType
from recon.shared_kernel.events import DomainEvent, outbox_columns


def _case_from_row(row: CaseRow) -> ReconciliationCase:
    return ReconciliationCase(
        id=row.id,
        discrepancy_id=row.discrepancy_id,
        status=CaseStatus(row.status),
        priority=Priority(row.priority),
        opened_at=row.opened_at,
        version=row.version,
        assignee_id=row.assignee_id,
        closed_at=row.closed_at,
        close_reason=None if row.close_reason is None else CloseReason(row.close_reason),
    )


class SqlAlchemyCases:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find_by_discrepancy(self, discrepancy_id: uuid.UUID) -> ReconciliationCase | None:
        row = self._session.scalars(
            select(CaseRow).where(CaseRow.discrepancy_id == discrepancy_id)
        ).one_or_none()
        return None if row is None else _case_from_row(row)

    def get(self, case_id: uuid.UUID) -> ReconciliationCase | None:
        row = self._session.get(CaseRow, case_id)
        return None if row is None else _case_from_row(row)

    def update(self, case: ReconciliationCase, expected_version: int) -> bool:
        # the version predicate is the lock: a concurrent writer's commit makes it match nothing
        updated = self._session.execute(
            update(CaseRow)
            .where(CaseRow.id == case.id, CaseRow.version == expected_version)
            .values(
                priority=case.priority.value, assignee_id=case.assignee_id, version=case.version
            )
            .returning(CaseRow.id)
            .execution_options(synchronize_session=False)
        ).first()
        return updated is not None

    def carry_over(self, case: ReconciliationCase, from_discrepancy_id: uuid.UUID) -> bool:
        # waits for a concurrent carry-over of the same case, then matches nothing
        moved = self._session.execute(
            update(CaseRow)
            .where(CaseRow.id == case.id, CaseRow.discrepancy_id == from_discrepancy_id)
            .values(discrepancy_id=case.discrepancy_id)
            .returning(CaseRow.id)
            .execution_options(synchronize_session=False)
        ).first()
        return moved is not None

    def close(self, case: ReconciliationCase, expected_version: int) -> bool:
        assert case.close_reason is not None
        closed = self._session.execute(
            update(CaseRow)
            .where(CaseRow.id == case.id, CaseRow.version == expected_version)
            .values(
                status=case.status.value,
                closed_at=case.closed_at,
                close_reason=case.close_reason.value,
                version=case.version,
            )
            .returning(CaseRow.id)
            .execution_options(synchronize_session=False)
        ).first()
        return closed is not None

    def add(self, case: ReconciliationCase) -> bool:
        # waits for a concurrent insert of the same discrepancy, then skips it
        inserted = self._session.execute(
            insert(CaseRow)
            .values(
                id=case.id,
                discrepancy_id=case.discrepancy_id,
                status=case.status.value,
                priority=case.priority.value,
                assignee_id=case.assignee_id,
                opened_at=case.opened_at,
                closed_at=case.closed_at,
                version=case.version,
            )
            .on_conflict_do_nothing(index_elements=[CaseRow.discrepancy_id])
            .returning(CaseRow.id)
        ).first()
        return inserted is not None


def _run_from_row(row: AgentRunRow) -> AgentRun:
    return AgentRun(
        id=row.id,
        case_id=row.case_id,
        thread_id=row.thread_id,
        graph_version=row.graph_version,
        model=row.model,
        prompt_version=row.prompt_version,
        trace_id=row.trace_id,
        started_at=row.started_at,
        status=RunStatus(row.status),
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        finished_at=row.finished_at,
    )


class SqlAlchemyAgentRuns:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, run: AgentRun) -> bool:
        # waits for a concurrent insert of the same thread, then skips it
        inserted = self._session.execute(
            insert(AgentRunRow)
            .values(
                id=run.id,
                case_id=run.case_id,
                thread_id=run.thread_id,
                graph_version=run.graph_version,
                model=run.model,
                prompt_version=run.prompt_version,
                trace_id=run.trace_id,
                status=run.status.value,
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                started_at=run.started_at,
                finished_at=run.finished_at,
            )
            .on_conflict_do_nothing(index_elements=[AgentRunRow.thread_id])
            .returning(AgentRunRow.id)
        ).first()
        return inserted is not None

    def by_thread(self, thread_id: str) -> AgentRun | None:
        row = self._session.scalars(
            select(AgentRunRow).where(AgentRunRow.thread_id == thread_id)
        ).one_or_none()
        return None if row is None else _run_from_row(row)

    def get(self, run_id: uuid.UUID) -> AgentRun | None:
        row = self._session.scalars(
            select(AgentRunRow).where(AgentRunRow.id == run_id).with_for_update()
        ).one_or_none()
        return None if row is None else _run_from_row(row)

    def finish(self, run: AgentRun) -> bool:
        finished = self._session.execute(
            update(AgentRunRow)
            .where(AgentRunRow.id == run.id, AgentRunRow.status == RunStatus.RUNNING.value)
            .values(
                status=run.status.value,
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                finished_at=run.finished_at,
            )
            .returning(AgentRunRow.id)
            .execution_options(synchronize_session=False)
        ).first()
        return finished is not None


def _target_column(kind: str) -> str:
    return f"{kind}_id"  # the exclusive arc names each target column after its kind


class SqlInvestigationRecords:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_evidence(self, evidence: Evidence) -> None:
        self._session.add(
            EvidenceRow(
                id=evidence.id,
                case_id=evidence.case_id,
                agent_run_id=evidence.agent_run_id,
                snapshot=dict(evidence.snapshot),
                snapshot_sha256=evidence.snapshot_sha256,
                captured_at=evidence.captured_at,
                **{_target_column(evidence.target.kind): evidence.target.id},
            )
        )

    def evidence_ids_of_run(self, run_id: uuid.UUID) -> frozenset[uuid.UUID]:
        self._session.flush()
        return frozenset(
            self._session.scalars(select(EvidenceRow.id).where(EvidenceRow.agent_run_id == run_id))
        )

    def add_calculation(self, calculation: Calculation) -> None:
        self._session.add(
            CalculationRow(
                id=calculation.id,
                case_id=calculation.case_id,
                formula_code=calculation.formula_code,
                result_minor=calculation.result.amount_minor,
                currency=calculation.result.currency,
                computed_at=calculation.computed_at,
            )
        )
        self._session.flush()  # the inputs reference it
        self._session.add_all(
            CalculationInputRow(
                calculation_id=calculation.id,
                ordinal=ordinal,
                **{_target_column(record.kind): record.id},
            )
            for ordinal, record in enumerate(calculation.inputs)
        )

    def add_finding(self, finding: Finding) -> None:
        draft = finding.draft
        self._session.add(
            FindingRow(
                id=finding.id,
                case_id=finding.case_id,
                agent_run_id=finding.agent_run_id,
                hypothesis=draft.hypothesis,
                conclusion=draft.conclusion,
                confidence=draft.confidence,
                recorded_at=finding.recorded_at,
            )
        )
        self._session.flush()  # its citations reference it
        self._session.add_all(
            FindingEvidenceRow(
                finding_id=finding.id, agent_run_id=finding.agent_run_id, evidence_id=evidence_id
            )
            for evidence_id in sorted(draft.evidence_ids)
        )


class SqlDiscrepancies:
    def __init__(self, session: Session) -> None:
        self._session = session

    def lock_for_case(self, discrepancy_id: uuid.UUID) -> DiscrepancyView | None:
        # FOR SHARE: a replacement superseding it waits until a case opened on it commits,
        # so the replacement's delivery carries that case over instead of opening another
        row = self._session.execute(
            text(
                "SELECT id, severity, status = 'superseded' AS superseded, superseded_by"
                " FROM recon.discrepancies WHERE id = :id FOR SHARE"
            ),
            {"id": discrepancy_id},
        ).first()
        if row is None:
            return None
        return DiscrepancyView(row.id, row.severity, row.superseded, row.superseded_by)

    def predecessor(self, discrepancy_id: uuid.UUID) -> uuid.UUID | None:
        return self._session.execute(
            text("SELECT id FROM recon.discrepancies WHERE superseded_by = :id"),
            {"id": discrepancy_id},
        ).scalar_one_or_none()


# the exclusive arc of recon.discrepancy_records: one typed column per source record table
_RECORD_COLUMNS = {
    "order": "order_id",
    "payment": "payment_id",
    "refund": "refund_id",
    "fee": "fee_id",
    "settlement": "settlement_id",
    "bank_transaction": "bank_transaction_id",
    "authorization": "authorization_id",
}


# the columns of recon.discrepancies the case filters need, named without its ORM model
_DISCREPANCIES = table(
    "discrepancies", column("id"), column("type"), column("run_id"), schema="recon"
)


def _snapshot(row: Row[tuple[object, ...]]) -> DiscrepancySnapshot:
    m = row._mapping
    return DiscrepancySnapshot(
        id=m["id"],
        run_id=m["run_id"],
        type=m["type"],
        severity=m["severity"],
        expected_minor=m["expected_minor"],
        actual_minor=m["actual_minor"],
        delta_minor=m["delta_minor"],
        currency=m["currency"],
        status=m["status"],
        detected_at=m["detected_at"],
    )


class SqlCaseQueries:
    """Read-only, each call its own short transaction. The discrepancy, its records and the
    audit trail are read with SQL over ``recon`` and ``audit``; no other context is imported."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def detail(self, case_id: uuid.UUID) -> CaseDetail | None:
        with self._session_factory() as session:
            case = session.get(CaseRow, case_id)
            if case is None:
                return None
            discrepancy = session.execute(
                text(
                    "SELECT id, run_id, type, severity, expected_minor, actual_minor,"
                    " delta_minor, currency, status, detected_at"
                    " FROM recon.discrepancies WHERE id = :id"
                ),
                {"id": case.discrepancy_id},
            ).one()
            columns = ", ".join(_RECORD_COLUMNS.values())
            records = [
                RecordRef(kind, record_id)
                for row in session.execute(
                    text(
                        f"SELECT {columns} FROM recon.discrepancy_records"
                        " WHERE discrepancy_id = :id ORDER BY id"
                    ),
                    {"id": case.discrepancy_id},
                )
                for kind, record_id in zip(_RECORD_COLUMNS, row, strict=True)
                if record_id is not None
            ]
            return CaseDetail(_case_from_row(case), _snapshot(discrepancy), records)

    def cases(
        self, where: CaseFilter, after: uuid.UUID | None, limit: int
    ) -> list[ReconciliationCase]:
        query = select(CaseRow).order_by(CaseRow.id).limit(limit)
        if after is not None:
            query = query.where(CaseRow.id > after)
        if where.status is not None:
            query = query.where(CaseRow.status == where.status.value)
        if where.discrepancy_type is not None or where.run_id is not None:
            query = query.join(_DISCREPANCIES, _DISCREPANCIES.c.id == CaseRow.discrepancy_id)
        if where.discrepancy_type is not None:
            query = query.where(_DISCREPANCIES.c.type == where.discrepancy_type)
        if where.run_id is not None:
            query = query.where(_DISCREPANCIES.c.run_id == where.run_id)
        with self._session_factory() as session:
            return [_case_from_row(row) for row in session.scalars(query)]

    def history(self, case_id: uuid.UUID) -> list[HistoryEntry] | None:
        with self._session_factory() as session:
            if session.get(CaseRow, case_id) is None:
                return None
            rows = session.execute(
                text(
                    "SELECT event_type, event_version, occurred_at, actor_type, actor_id, payload"
                    " FROM audit.events"
                    " WHERE aggregate_type = 'ReconciliationCase' AND aggregate_id = :id"
                    " ORDER BY id"
                ),
                {"id": case_id},
            )
            return [
                HistoryEntry(
                    r.event_type,
                    r.event_version,
                    r.occurred_at,
                    Actor(ActorType(r.actor_type), r.actor_id),
                    r.payload,
                )
                for r in rows
            ]


class SqlAlchemyInvestigationUnitOfWork:
    """One database transaction per ``with`` block; leaving it without ``commit`` rolls back."""

    cases: SqlAlchemyCases
    discrepancies: SqlDiscrepancies
    agent_runs: SqlAlchemyAgentRuns
    records: SqlInvestigationRecords

    def __init__(self, session_factory: sessionmaker[Session], *, actor: Actor) -> None:
        self._session_factory = session_factory
        self._actor = actor  # stamped on every event this unit of work writes (ADR-0018)

    def __enter__(self) -> Self:
        self._session = self._session_factory()
        self.cases = SqlAlchemyCases(self._session)
        self.discrepancies = SqlDiscrepancies(self._session)
        self.agent_runs = SqlAlchemyAgentRuns(self._session)
        self.records = SqlInvestigationRecords(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._session.rollback()
        self._session.close()

    def commit(self) -> None:
        self._session.commit()

    def add_event(self, event: DomainEvent) -> None:
        self._session.add(OutboxRow(**outbox_columns(event, self._actor)))
