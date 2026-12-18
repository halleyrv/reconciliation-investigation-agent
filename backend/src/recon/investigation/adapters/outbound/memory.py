"""In-memory unit of work for application tests. It keeps one case per discrepancy."""

import copy
import dataclasses
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Self

from recon.investigation.application.ports import DiscrepancyView
from recon.investigation.domain.agent_run import AgentRun, RunStatus
from recon.investigation.domain.case import ReconciliationCase
from recon.investigation.domain.evidence import Calculation, Evidence, Finding
from recon.shared_kernel.events import DomainEvent


@dataclass
class State:
    cases: dict[uuid.UUID, ReconciliationCase] = field(default_factory=dict)
    events: list[DomainEvent] = field(default_factory=list)
    agent_runs: dict[uuid.UUID, AgentRun] = field(default_factory=dict)
    evidence: dict[uuid.UUID, Evidence] = field(default_factory=dict)
    calculations: dict[uuid.UUID, Calculation] = field(default_factory=dict)
    findings: dict[uuid.UUID, Finding] = field(default_factory=dict)


class _Cases:
    def __init__(
        self,
        state: State,
        opened_concurrently: ReconciliationCase | None,
        updated_concurrently: bool,
    ) -> None:
        self._state = state
        self._concurrent = opened_concurrently
        self._updated_concurrently = updated_concurrently

    def get(self, case_id: uuid.UUID) -> ReconciliationCase | None:
        return self._state.cases.get(case_id)

    def find_by_discrepancy(self, discrepancy_id: uuid.UUID) -> ReconciliationCase | None:
        if self._concurrent is not None:
            # another caller commits its case right after this read
            self._state.cases[self._concurrent.id], self._concurrent = self._concurrent, None
            return None
        return next(
            (c for c in self._state.cases.values() if c.discrepancy_id == discrepancy_id), None
        )

    def add(self, case: ReconciliationCase) -> bool:
        if self.find_by_discrepancy(case.discrepancy_id) is not None:
            return False
        self._state.cases[case.id] = case
        return True

    def update(self, case: ReconciliationCase, expected_version: int) -> bool:
        stored = self._state.cases.get(case.id)
        if self._updated_concurrently or stored is None or stored.version != expected_version:
            return False
        # like the SQL adapter: only these fields, so a stale read cannot undo a carry-over
        self._state.cases[case.id] = dataclasses.replace(
            stored, priority=case.priority, assignee_id=case.assignee_id, version=case.version
        )
        return True

    def carry_over(self, case: ReconciliationCase, from_discrepancy_id: uuid.UUID) -> bool:
        stored = self._state.cases.get(case.id)
        if stored is None or stored.discrepancy_id != from_discrepancy_id:
            return False
        self._state.cases[case.id] = dataclasses.replace(stored, discrepancy_id=case.discrepancy_id)
        return True

    def close(self, case: ReconciliationCase, expected_version: int) -> bool:
        stored = self._state.cases.get(case.id)
        if self._updated_concurrently or stored is None or stored.version != expected_version:
            return False
        self._state.cases[case.id] = case
        return True


class _AgentRuns:
    def __init__(self, state: State) -> None:
        self._state = state

    def add(self, run: AgentRun) -> bool:
        if self.by_thread(run.thread_id) is not None:
            return False
        self._state.agent_runs[run.id] = run
        return True

    def by_thread(self, thread_id: str) -> AgentRun | None:
        return next((r for r in self._state.agent_runs.values() if r.thread_id == thread_id), None)

    def get(self, run_id: uuid.UUID) -> AgentRun | None:
        return self._state.agent_runs.get(run_id)

    def finish(self, run: AgentRun) -> bool:
        stored = self._state.agent_runs.get(run.id)
        if stored is None or stored.status is not RunStatus.RUNNING:
            return False
        self._state.agent_runs[run.id] = run
        return True


class _Records:
    def __init__(self, state: State) -> None:
        self._state = state

    def add_evidence(self, evidence: Evidence) -> None:
        self._state.evidence[evidence.id] = evidence

    def evidence_ids_of_run(self, run_id: uuid.UUID) -> frozenset[uuid.UUID]:
        return frozenset(e.id for e in self._state.evidence.values() if e.agent_run_id == run_id)

    def add_calculation(self, calculation: Calculation) -> None:
        self._state.calculations[calculation.id] = calculation

    def add_finding(self, finding: Finding) -> None:
        self._state.findings[finding.id] = finding


class _Discrepancies:
    def __init__(self, views: Iterable[DiscrepancyView]) -> None:
        self._views = {v.id: v for v in views}

    def lock_for_case(self, discrepancy_id: uuid.UUID) -> DiscrepancyView | None:
        return self._views.get(discrepancy_id)

    def predecessor(self, discrepancy_id: uuid.UUID) -> uuid.UUID | None:
        return next((v.id for v in self._views.values() if v.superseded_by == discrepancy_id), None)


class InMemoryInvestigationUnitOfWork:
    """``committed`` is what a later transaction sees; a block without ``commit`` leaves it."""

    cases: _Cases
    agent_runs: _AgentRuns
    records: _Records

    def __init__(
        self,
        discrepancies: Iterable[DiscrepancyView] = (),
        opened_concurrently: ReconciliationCase | None = None,
    ) -> None:
        self.committed = State()
        self.discrepancies = _Discrepancies(discrepancies)
        self.opened_concurrently = opened_concurrently  # test hook, used by the next transaction
        self.updated_concurrently = False  # test hook: the next transaction's update loses

    def __enter__(self) -> Self:
        self._working = copy.deepcopy(self.committed)
        self.cases = _Cases(self._working, self.opened_concurrently, self.updated_concurrently)
        self.opened_concurrently, self.updated_concurrently = None, False
        self.agent_runs = _AgentRuns(self._working)
        self.records = _Records(self._working)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        del self._working

    def commit(self) -> None:
        self.committed = copy.deepcopy(self._working)

    def add_event(self, event: DomainEvent) -> None:
        self._working.events.append(event)
