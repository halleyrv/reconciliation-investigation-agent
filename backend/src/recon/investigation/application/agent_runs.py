"""Use cases that record an investigation: its run, the evidence and calculations it rests on,
and its findings. The graph's nodes call them; they hold the rules, the nodes do not (S1)."""

import uuid
from collections.abc import Mapping, Sequence

from recon.investigation.application.ports import InvestigationUnitOfWork
from recon.investigation.application.update_case import CaseNotFound
from recon.investigation.domain.agent_run import AgentRun, RunFinished, RunStatus
from recon.investigation.domain.evidence import Calculation, Evidence, Finding, Reference
from recon.investigation.domain.hypothesis import FindingDraft
from recon.shared_kernel.money import Money
from recon.shared_kernel.ports import Clock, IdGenerator


class RunNotFound(Exception):
    def __init__(self, run_id: uuid.UUID) -> None:
        super().__init__(f"no agent run {run_id}")


class EvidenceNotInRun(Exception):
    """A finding cites evidence its own run did not record (S5)."""


def _running(uow: InvestigationUnitOfWork, run_id: uuid.UUID) -> AgentRun:
    run = uow.agent_runs.get(run_id)
    if run is None:
        raise RunNotFound(run_id)
    run.ensure_running()
    return run


class StartAgentRun:
    """Record the start of a run on an existing case. Idempotent per thread: starting a thread
    again returns its run (principle 7)."""

    def __init__(self, uow: InvestigationUnitOfWork, clock: Clock, ids: IdGenerator) -> None:
        self._uow = uow
        self._clock = clock
        self._ids = ids

    def __call__(
        self,
        case_id: uuid.UUID,
        *,
        thread_id: str,
        graph_version: str,
        model: str,
        prompt_version: str,
        trace_id: str,
    ) -> AgentRun:
        with self._uow as uow:
            existing = uow.agent_runs.by_thread(thread_id)
            if existing is not None:
                return existing
            if uow.cases.get(case_id) is None:
                raise CaseNotFound(case_id)
            run = AgentRun(
                self._ids.new(),
                case_id,
                thread_id,
                graph_version,
                model,
                prompt_version,
                trace_id,
                self._clock.now(),
            )
            if not uow.agent_runs.add(run):
                # a concurrent start of the same thread inserted first
                winner = uow.agent_runs.by_thread(thread_id)
                assert winner is not None
                return winner
            uow.commit()
            return run


class FinishAgentRun:
    """End a run once; a second end raises ``RunFinished`` and changes nothing."""

    def __init__(self, uow: InvestigationUnitOfWork, clock: Clock) -> None:
        self._uow = uow
        self._clock = clock

    def __call__(
        self,
        run_id: uuid.UUID,
        status: RunStatus,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> AgentRun:
        with self._uow as uow:
            ended = _running(uow, run_id).finish(
                status, self._clock.now(), input_tokens, output_tokens
            )
            if not uow.agent_runs.finish(ended):
                # defense: get() holds the run, so another end cannot commit in between
                raise RunFinished(f"agent run {run_id} already ended")
            uow.commit()
            return ended


class RecordEvidence:
    """Keep what a running run saw of a record, chunk or calculation."""

    def __init__(self, uow: InvestigationUnitOfWork, clock: Clock, ids: IdGenerator) -> None:
        self._uow = uow
        self._clock = clock
        self._ids = ids

    def __call__(
        self, run_id: uuid.UUID, target: Reference, snapshot: Mapping[str, object]
    ) -> Evidence:
        with self._uow as uow:
            run = _running(uow, run_id)
            evidence = Evidence(
                self._ids.new(), run.case_id, run.id, target, snapshot, self._clock.now()
            )
            uow.records.add_evidence(evidence)
            uow.commit()
            return evidence


class RecordCalculation:
    """Keep a deterministic result and the records it was computed from (S6)."""

    def __init__(self, uow: InvestigationUnitOfWork, clock: Clock, ids: IdGenerator) -> None:
        self._uow = uow
        self._clock = clock
        self._ids = ids

    def __call__(
        self, case_id: uuid.UUID, formula_code: str, result: Money, inputs: Sequence[Reference]
    ) -> Calculation:
        with self._uow as uow:
            calculation = Calculation(
                self._ids.new(), case_id, formula_code, result, tuple(inputs), self._clock.now()
            )
            if uow.cases.get(case_id) is None:
                raise CaseNotFound(case_id)
            uow.records.add_calculation(calculation)
            uow.commit()
            return calculation


class RecordFinding:
    """Keep a finding of a running run. Every evidence ID it cites must be evidence that run
    recorded; otherwise nothing is kept (S5)."""

    def __init__(self, uow: InvestigationUnitOfWork, clock: Clock, ids: IdGenerator) -> None:
        self._uow = uow
        self._clock = clock
        self._ids = ids

    def __call__(self, run_id: uuid.UUID, draft: FindingDraft) -> Finding:
        with self._uow as uow:
            run = _running(uow, run_id)
            unknown = draft.evidence_ids - uow.records.evidence_ids_of_run(run.id)
            if unknown:
                cited = ", ".join(sorted(map(str, unknown)))
                raise EvidenceNotInRun(f"run {run.id} recorded no evidence {cited}")
            finding = Finding(self._ids.new(), run.case_id, run.id, draft, self._clock.now())
            uow.records.add_finding(finding)
            uow.commit()
            return finding
