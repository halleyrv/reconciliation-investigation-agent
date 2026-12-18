"""The six tools of the investigation (S2). Five only read; ``CalculateImpact`` stores its
deterministic result in ``investigation.*`` and never touches a financial record (S6).

Arguments are validated when they are built, so a tool never runs on invalid ones (S3). A
search that finds nothing returns an empty list: the agent is never handed an invented record."""

import uuid
from dataclasses import dataclass

from recon.investigation.application.agent_runs import RecordCalculation
from recon.investigation.application.ports import (
    CaseQueries,
    DiscrepancySnapshot,
    SourceRecord,
    SourceRecordQueries,
)
from recon.investigation.application.update_case import CaseNotFound
from recon.investigation.domain.evidence import AMOUNT_KINDS, Calculation, RecordKind, Reference
from recon.investigation.domain.impact import IMPACT_FORMULA, discrepancy_impact
from recon.knowledge.api import RERANK_DEPTH, HybridRetrieval, RetrievedChunk
from recon.shared_kernel.money import Money

MAX_REFS = 20  # references one search may name: a case involves a handful of records


class InvalidToolArguments(ValueError):
    """A tool was called with arguments it does not accept; it did not run."""


@dataclass(frozen=True, slots=True)
class RecordSearch:
    """External references to look for: record IDs (``PAY-000001``) or references they hold."""

    refs: frozenset[str]

    def __post_init__(self) -> None:
        if not isinstance(self.refs, frozenset) or not all(isinstance(r, str) for r in self.refs):
            raise InvalidToolArguments("refs must be a set of text references")
        refs = frozenset(r.strip() for r in self.refs)
        if not refs or "" in refs or len(refs) > MAX_REFS:
            raise InvalidToolArguments(f"refs must be 1 to {MAX_REFS} non-blank references")
        object.__setattr__(self, "refs", refs)


@dataclass(frozen=True, slots=True)
class PolicySearch:
    query: str
    limit: int = 5  # HybridRetrieval's default; T9 re-runs recall@k with it (P3 L20)

    def __post_init__(self) -> None:
        if not isinstance(self.query, str) or not self.query.strip():
            raise InvalidToolArguments("query must be non-blank text")
        if type(self.limit) is not int or not 1 <= self.limit <= RERANK_DEPTH:
            raise InvalidToolArguments(f"limit must be 1 to {RERANK_DEPTH}")


class SearchTransactions:
    def __init__(self, records: SourceRecordQueries) -> None:
        self._records = records

    def __call__(self, search: RecordSearch) -> list[SourceRecord]:
        return self._records.transactions(search.refs)


class SearchRefunds:
    def __init__(self, records: SourceRecordQueries) -> None:
        self._records = records

    def __call__(self, search: RecordSearch) -> list[SourceRecord]:
        return self._records.refunds(search.refs)


class GetAuthorizations:
    """The internal authorization records (A2: the refund and write-off approvals Ingestion
    stores) that approve one of the given records."""

    def __init__(self, records: SourceRecordQueries) -> None:
        self._records = records

    def __call__(self, search: RecordSearch) -> list[SourceRecord]:
        return self._records.authorizations(search.refs)


class SearchPolicies:
    """Knowledge's hybrid retrieval: chunks with document key, version and ordinal."""

    def __init__(self, retrieval: HybridRetrieval) -> None:
        self._retrieval = retrieval

    def __call__(self, search: PolicySearch) -> list[RetrievedChunk]:
        return self._retrieval.retrieve(search.query, limit=search.limit)


@dataclass(frozen=True, slots=True)
class CaseEvidence:
    discrepancy: DiscrepancySnapshot
    records: list[SourceRecord]  # the records the engine linked to the discrepancy


class GetCaseEvidence:
    def __init__(self, queries: CaseQueries, records: SourceRecordQueries) -> None:
        self._queries = queries
        self._records = records

    def __call__(self, case_id: uuid.UUID) -> CaseEvidence:
        detail = self._queries.detail(case_id)
        if detail is None:
            raise CaseNotFound(case_id)
        return CaseEvidence(detail.discrepancy, self._records.by_references(detail.records))


class CalculateImpact:
    """Compute and store the case's impact over the records the engine compared. ``None``, and
    nothing stored, when none of them carries an amount: there is nothing to compute from."""

    def __init__(self, queries: CaseQueries, record: RecordCalculation) -> None:
        self._queries = queries
        self._record = record

    def __call__(self, case_id: uuid.UUID) -> Calculation | None:
        detail = self._queries.detail(case_id)
        if detail is None:
            raise CaseNotFound(case_id)
        inputs = [
            Reference(RecordKind(r.type), r.id)
            for r in detail.records
            if RecordKind(r.type) in AMOUNT_KINDS
        ]
        if not inputs:
            return None
        d = detail.discrepancy
        impact = discrepancy_impact(
            Money(d.expected_minor, d.currency), Money(d.actual_minor, d.currency)
        )
        return self._record(case_id, IMPACT_FORMULA, impact, inputs)
