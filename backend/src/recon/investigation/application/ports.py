import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from recon.investigation.domain.agent_run import AgentRun
from recon.investigation.domain.case import CaseStatus, ReconciliationCase
from recon.investigation.domain.evidence import Calculation, Evidence, Finding, Reference
from recon.investigation.domain.hypothesis import Analysis, InvestigationPlan
from recon.shared_kernel.actor import Actor
from recon.shared_kernel.ports import UnitOfWork


@dataclass(frozen=True, slots=True)
class DiscrepancyView:
    """What Investigation needs of a Reconciliation discrepancy (anti-corruption layer)."""

    id: uuid.UUID
    severity: str
    superseded: bool = False
    superseded_by: uuid.UUID | None = None  # the one a replacing run found again


class DiscrepancyReader(Protocol):
    def lock_for_case(self, discrepancy_id: uuid.UUID) -> DiscrepancyView | None:
        """Read the discrepancy and hold it until the transaction ends, so a replacement
        cannot supersede it while its case is being opened."""
        ...

    def predecessor(self, discrepancy_id: uuid.UUID) -> uuid.UUID | None:
        """The discrepancy of the replaced run this one was found again for, if any."""
        ...


class CaseRepository(Protocol):
    def find_by_discrepancy(self, discrepancy_id: uuid.UUID) -> ReconciliationCase | None: ...

    def get(self, case_id: uuid.UUID) -> ReconciliationCase | None: ...

    def add(self, case: ReconciliationCase) -> bool:
        """Insert the case; ``False`` when its discrepancy already has one (nothing written)."""
        ...

    def update(self, case: ReconciliationCase, expected_version: int) -> bool:
        """Store the case if the stored one is still at ``expected_version``; ``False`` (nothing
        written) when another writer changed it first. Writes the priority, assignee and
        version only."""
        ...

    def carry_over(self, case: ReconciliationCase, from_discrepancy_id: uuid.UUID) -> bool:
        """Move the case to ``case.discrepancy_id`` if it is still on ``from_discrepancy_id``;
        ``False`` (nothing written) when a concurrent carry-over moved it first."""
        ...

    def close(self, case: ReconciliationCase, expected_version: int) -> bool:
        """Store the case's close if the stored one is still at ``expected_version``."""
        ...


class AgentRunRepository(Protocol):
    def add(self, run: AgentRun) -> bool:
        """Insert the run; ``False`` when its thread already has one (nothing written)."""
        ...

    def by_thread(self, thread_id: str) -> AgentRun | None: ...

    def get(self, run_id: uuid.UUID) -> AgentRun | None:
        """Read the run and lock it until the transaction ends: it cannot end while evidence
        or a finding is being recorded for it, and two ends of it run one after the other."""
        ...

    def finish(self, run: AgentRun) -> bool:
        """Store the run's end if the stored one is still running; ``False`` (nothing written)
        when it already ended."""
        ...


class InvestigationRecords(Protocol):
    """The insert-only records of an investigation: evidence, calculations and findings."""

    def add_evidence(self, evidence: Evidence) -> None: ...

    def evidence_ids_of_run(self, run_id: uuid.UUID) -> frozenset[uuid.UUID]: ...

    def add_calculation(self, calculation: Calculation) -> None: ...

    def add_finding(self, finding: Finding) -> None:
        """Insert the finding with the evidence it cites."""
        ...


class InvestigationUnitOfWork(UnitOfWork, Protocol):
    @property
    def cases(self) -> CaseRepository: ...

    @property
    def discrepancies(self) -> DiscrepancyReader: ...

    @property
    def agent_runs(self) -> AgentRunRepository: ...

    @property
    def records(self) -> InvestigationRecords: ...


@dataclass(frozen=True, slots=True)
class CaseFilter:
    status: CaseStatus | None = None
    discrepancy_type: str | None = None
    run_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class DiscrepancySnapshot:
    """A case's discrepancy as the API shows it, read from Reconciliation's tables."""

    id: uuid.UUID
    run_id: uuid.UUID
    type: str
    severity: str
    expected_minor: int
    actual_minor: int
    delta_minor: int
    currency: str
    status: str
    detected_at: datetime


@dataclass(frozen=True, slots=True)
class RecordRef:
    type: str  # the source record table: order, payment, refund, fee, settlement, ...
    id: uuid.UUID


@dataclass(frozen=True, slots=True)
class CaseDetail:
    case: ReconciliationCase
    discrepancy: DiscrepancySnapshot
    records: list[RecordRef]


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    event_type: str
    event_version: int
    occurred_at: datetime
    actor: Actor
    payload: dict[str, object]


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """One piece of evidence as the LLM is shown it; ``id`` is what a finding cites."""

    id: uuid.UUID
    kind: str  # the evidence target: order, payment, refund, document_chunk, calculation, ...
    content: str


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """A source record as stored, in plain JSON, so it can become an evidence snapshot."""

    target: Reference
    external_id: str
    content: Mapping[str, object]


class SourceRecordQueries(Protocol):
    """Read-only searches over Ingestion's records. Each matches a reference against the
    record's external ID and the references it holds; none matching is an empty list."""

    def by_references(self, refs: Sequence[RecordRef]) -> list[SourceRecord]: ...

    def transactions(self, refs: frozenset[str]) -> list[SourceRecord]:
        """Orders, payments, fees, settlements and bank transactions."""
        ...

    def refunds(self, refs: frozenset[str]) -> list[SourceRecord]: ...

    def authorizations(self, refs: frozenset[str]) -> list[SourceRecord]: ...


class GeneratorOutputRejected(Exception):
    """The LLM's output does not match its schema; nothing from it is used or persisted."""


class HypothesisGenerator(Protocol):
    """The LLM behind the investigation (ADR-0005). It plans and explains; it never calculates,
    matches or writes. Raises ``GeneratorOutputRejected`` on output that fails validation."""

    @property
    def model(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def plan(self, discrepancy: DiscrepancySnapshot) -> InvestigationPlan: ...

    def analyze(
        self, discrepancy: DiscrepancySnapshot, evidence: Sequence[EvidenceItem]
    ) -> Analysis: ...


class CaseQueries(Protocol):
    def detail(self, case_id: uuid.UUID) -> CaseDetail | None: ...

    def cases(
        self, where: CaseFilter, after: uuid.UUID | None, limit: int
    ) -> list[ReconciliationCase]:
        """Ordered by ID, those after ``after``."""
        ...

    def history(self, case_id: uuid.UUID) -> list[HistoryEntry] | None:
        """The case's audited events, oldest first; ``None`` when the case does not exist."""
        ...
