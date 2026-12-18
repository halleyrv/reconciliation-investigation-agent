"""Read-only SQL over Ingestion's record tables for the investigation tools. No Ingestion code
is imported (bounded-contexts.md); each call is its own short transaction that writes nothing."""

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from recon.investigation.application.ports import RecordRef, SourceRecord
from recon.investigation.domain.evidence import RecordKind, Reference

_TABLES = {
    RecordKind.ORDER: "orders",
    RecordKind.PAYMENT: "payments",
    RecordKind.FEE: "fees",
    RecordKind.SETTLEMENT: "settlements",
    RecordKind.BANK_TRANSACTION: "bank_transactions",
    RecordKind.REFUND: "refunds",
    RecordKind.AUTHORIZATION: "authorizations",
}

# the columns, besides external_id, that hold another record's external reference
_REFERENCE_COLUMNS = {
    RecordKind.ORDER: (),
    RecordKind.PAYMENT: ("order_external_ref", "settlement_batch_ref"),
    RecordKind.FEE: ("payment_external_ref", "settlement_batch_ref"),
    RecordKind.SETTLEMENT: (),
    RecordKind.BANK_TRANSACTION: (),
    RecordKind.REFUND: ("payment_external_ref", "settlement_batch_ref"),
    RecordKind.AUTHORIZATION: ("subject_external_ref",),
}

# a bank payout names its settlement only in the free-text description
_DESCRIPTION_NAMES_A_REF = (
    "EXISTS (SELECT 1 FROM unnest(CAST(:refs AS TEXT[])) r WHERE strpos(t.description, r) > 0)"
)

# the record as plain JSON, without lineage columns and the generated search vector
_CONTENT = "to_jsonb(t) - 'source_id' - 'raw_record_id' - 'description_tsv'"


class SqlSourceRecordQueries:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def _select(
        self, kind: RecordKind, where: str, params: dict[str, object]
    ) -> list[SourceRecord]:
        with self._session_factory() as session:
            rows = session.execute(
                text(
                    f"SELECT t.id, t.external_id, {_CONTENT} AS content"
                    f" FROM ingestion.{_TABLES[kind]} t WHERE {where} ORDER BY t.external_id"
                ),
                params,
            )
            return [SourceRecord(Reference(kind, r.id), r.external_id, r.content) for r in rows]

    def _search(self, kinds: Sequence[RecordKind], refs: frozenset[str]) -> list[SourceRecord]:
        found: list[SourceRecord] = []
        for kind in kinds:
            matches = [
                f"t.{column} = ANY(:refs)" for column in ("external_id", *_REFERENCE_COLUMNS[kind])
            ]
            if kind is RecordKind.BANK_TRANSACTION:
                matches.append(_DESCRIPTION_NAMES_A_REF)
            found += self._select(kind, " OR ".join(matches), {"refs": sorted(refs)})
        return found

    def by_references(self, refs: Sequence[RecordRef]) -> list[SourceRecord]:
        found: list[SourceRecord] = []
        for kind in _TABLES:
            ids = [r.id for r in refs if r.type == kind]
            if ids:
                found += self._select(kind, "t.id = ANY(:ids)", {"ids": ids})
        return found

    def transactions(self, refs: frozenset[str]) -> list[SourceRecord]:
        return self._search(
            (
                RecordKind.ORDER,
                RecordKind.PAYMENT,
                RecordKind.FEE,
                RecordKind.SETTLEMENT,
                RecordKind.BANK_TRANSACTION,
            ),
            refs,
        )

    def refunds(self, refs: frozenset[str]) -> list[SourceRecord]:
        return self._search((RecordKind.REFUND,), refs)

    def authorizations(self, refs: frozenset[str]) -> list[SourceRecord]:
        return self._search((RecordKind.AUTHORIZATION,), refs)
