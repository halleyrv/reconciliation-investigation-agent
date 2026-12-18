"""The six investigation tools over the reconciled sample (orders-200-seed-42) and a stored
policy corpus. Every reference below is a record of the sample's CSV files."""

import dataclasses
import uuid
from collections import Counter
from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import sessionmaker

from recon.investigation.adapters.outbound.source_records import SqlSourceRecordQueries
from recon.investigation.adapters.outbound.sql import (
    SqlAlchemyInvestigationUnitOfWork,
    SqlCaseQueries,
)
from recon.investigation.application.agent_runs import RecordCalculation
from recon.investigation.application.ports import SourceRecord
from recon.investigation.application.tools import (
    CalculateImpact,
    GetAuthorizations,
    GetCaseEvidence,
    PolicySearch,
    RecordSearch,
    SearchPolicies,
    SearchRefunds,
    SearchTransactions,
)
from recon.investigation.application.update_case import CaseNotFound
from recon.investigation.domain.evidence import AMOUNT_KINDS, RecordKind
from recon.knowledge.adapters.outbound.fake_models import HashEmbeddings, IdentityReranker
from recon.knowledge.adapters.outbound.sql import SqlChunkSearch, SqlDocumentRepository
from recon.knowledge.api import HybridRetrieval
from recon.knowledge.domain.document import Document, DocumentKind
from recon.shared_kernel.actor import Actor
from recon.shared_kernel.money import Money
from recon.shared_kernel.ports import SystemClock, UuidIdGenerator
from tests.integration.investigation.test_cases_postgres import _open_case, _rows, reconciled

__all__ = ["reconciled"]

EMBEDDINGS = HashEmbeddings(dimension=384)
REFUNDS = "# Refund Limits\n\nRefund window: 5 calendar days.\n\n## Repeats\n\nNo second refund.\n"


def _records(engine: Engine) -> SqlSourceRecordQueries:
    return SqlSourceRecordQueries(sessionmaker(engine))


def _found(records: list[SourceRecord]) -> Counter[tuple[RecordKind, str]]:
    return Counter((r.target.kind, r.external_id) for r in records)


def _case_on(engine: Engine, discrepancy_id: uuid.UUID) -> uuid.UUID:
    return _open_case(engine)(discrepancy_id).case.id


def _discrepancy_with_payment(engine: Engine) -> uuid.UUID:
    [(discrepancy_id,)] = _rows(
        engine,
        "SELECT d.id FROM recon.discrepancies d JOIN recon.discrepancy_records r"
        " ON r.discrepancy_id = d.id WHERE r.payment_id IS NOT NULL"
        " ORDER BY d.fingerprint LIMIT 1",
    )
    assert isinstance(discrepancy_id, uuid.UUID)
    return discrepancy_id


def _calculate(engine: Engine) -> CalculateImpact:
    uow = SqlAlchemyInvestigationUnitOfWork(sessionmaker(engine), actor=Actor.system("test"))
    return CalculateImpact(
        SqlCaseQueries(sessionmaker(engine)),
        RecordCalculation(uow, SystemClock(), UuidIdGenerator()),
    )


def test_searching_transactions_by_a_settlement_finds_every_record_that_names_it(
    reconciled: Engine,
) -> None:
    found = SearchTransactions(_records(reconciled))(RecordSearch(frozenset({"STL-000002"})))

    kinds = Counter(r.target.kind for r in found)
    assert kinds == {
        RecordKind.SETTLEMENT: 1,
        RecordKind.PAYMENT: 2,
        RecordKind.FEE: 2,
        RecordKind.BANK_TRANSACTION: 1,  # its description names the settlement
    }
    assert _found(found)[(RecordKind.BANK_TRANSACTION, "BNK-0A9384EC2B")] == 1
    payments = [r for r in found if r.target.kind is RecordKind.PAYMENT]
    assert all(p.content["settlement_batch_ref"] == "STL-000002" for p in payments)
    settlement = next(r for r in found if r.target.kind is RecordKind.SETTLEMENT)
    assert settlement.content["net_amount_minor"] == 58241
    assert settlement.content["id"] == str(settlement.target.id)


def test_searching_transactions_by_an_order_finds_the_order_and_its_payment(
    reconciled: Engine,
) -> None:
    found = SearchTransactions(_records(reconciled))(RecordSearch(frozenset({"ORD-000001"})))

    assert _found(found) == {
        (RecordKind.ORDER, "ORD-000001"): 1,
        (RecordKind.PAYMENT, "PAY-000001"): 1,
    }
    payment = next(r for r in found if r.target.kind is RecordKind.PAYMENT)
    assert (payment.content["amount_minor"], payment.content["currency"]) == (48323, "USD")


def test_a_search_that_matches_nothing_returns_an_empty_result(reconciled: Engine) -> None:
    nothing = RecordSearch(frozenset({"ORD-999999"}))

    assert SearchTransactions(_records(reconciled))(nothing) == []
    assert SearchRefunds(_records(reconciled))(nothing) == []
    assert GetAuthorizations(_records(reconciled))(nothing) == []


def test_searching_refunds_by_a_payment_finds_its_refunds(reconciled: Engine) -> None:
    found = SearchRefunds(_records(reconciled))(RecordSearch(frozenset({"PAY-000098"})))

    assert _found(found)[(RecordKind.REFUND, "RFD-000001")] == 1
    assert {r.target.kind for r in found} == {RecordKind.REFUND}
    assert all(r.content["payment_external_ref"] == "PAY-000098" for r in found)


def test_retrieving_authorizations_by_a_refund_finds_the_one_that_approves_it(
    reconciled: Engine,
) -> None:
    found = GetAuthorizations(_records(reconciled))(RecordSearch(frozenset({"RFD-000005"})))

    assert _found(found) == {(RecordKind.AUTHORIZATION, "AUT-000001"): 1}
    assert found[0].content["max_amount_minor"] == 17437
    assert found[0].content["approved_by"] == "James Martin"


def test_the_case_evidence_is_the_discrepancy_and_the_content_of_its_records(
    reconciled: Engine,
) -> None:
    discrepancy_id = _discrepancy_with_payment(reconciled)
    case_id = _case_on(reconciled, discrepancy_id)

    evidence = GetCaseEvidence(SqlCaseQueries(sessionmaker(reconciled)), _records(reconciled))(
        case_id
    )

    assert evidence.discrepancy.id == discrepancy_id
    linked = _rows(
        reconciled,
        "SELECT coalesce(order_id, payment_id, refund_id, fee_id, settlement_id,"
        " bank_transaction_id, authorization_id) FROM recon.discrepancy_records"
        " WHERE discrepancy_id = :d",
        d=discrepancy_id,
    )
    assert sorted(str(r.target.id) for r in evidence.records) == sorted(str(i) for (i,) in linked)
    assert all(r.content["id"] == str(r.target.id) for r in evidence.records)
    assert all(r.content["external_id"] == r.external_id for r in evidence.records)


def test_the_evidence_of_an_unknown_case_is_rejected(reconciled: Engine) -> None:
    with pytest.raises(CaseNotFound):
        GetCaseEvidence(SqlCaseQueries(sessionmaker(reconciled)), _records(reconciled))(
            uuid.uuid4()
        )


def test_calculating_the_impact_stores_actual_minus_expected_over_the_case_records(
    reconciled: Engine,
) -> None:
    discrepancy_id = _discrepancy_with_payment(reconciled)
    case_id = _case_on(reconciled, discrepancy_id)
    [(delta, currency)] = _rows(
        reconciled,
        "SELECT delta_minor, currency FROM recon.discrepancies WHERE id = :d",
        d=discrepancy_id,
    )

    calculation = _calculate(reconciled)(case_id)

    assert calculation is not None
    assert calculation.result == Money(delta, currency)  # type: ignore[arg-type]
    assert calculation.formula_code == "discrepancy_delta_v1"
    assert calculation.inputs and all(i.kind in AMOUNT_KINDS for i in calculation.inputs)
    assert _rows(
        reconciled,
        "SELECT case_id, formula_code, result_minor, currency FROM investigation.calculations",
    ) == [(case_id, "discrepancy_delta_v1", delta, currency)]
    [(inputs,)] = _rows(reconciled, "SELECT count(*) FROM investigation.calculation_inputs")
    assert inputs == len(calculation.inputs)


def test_a_case_without_a_record_carrying_an_amount_has_no_impact_and_stores_nothing(
    reconciled: Engine,
) -> None:
    discrepancy_id = _discrepancy_with_payment(reconciled)
    case_id = _case_on(reconciled, discrepancy_id)
    with reconciled.begin() as connection:  # setup: the discrepancy keeps no amount record
        connection.execute(
            text("DELETE FROM recon.discrepancy_records WHERE discrepancy_id = :d"),
            {"d": discrepancy_id},
        )

    assert _calculate(reconciled)(case_id) is None
    assert _rows(reconciled, "SELECT count(*) FROM investigation.calculations") == [(0,)]


def test_calculating_the_impact_of_an_unknown_case_is_rejected(reconciled: Engine) -> None:
    with pytest.raises(CaseNotFound):
        _calculate(reconciled)(uuid.uuid4())


def test_searching_policies_returns_the_retrieved_chunks_with_key_version_and_ordinal(
    engine: Engine,
) -> None:
    first = Document.first(
        id=uuid.uuid4(),
        key="refund_limits",
        kind=DocumentKind.POLICY,
        content=REFUNDS,
        effective_from=date(2026, 10, 1),
    )
    document = dataclasses.replace(first, version=2)
    vectors = EMBEDDINGS.embed_passages([c.content for c in document.chunks])
    SqlDocumentRepository(engine).add(document, EMBEDDINGS.model, vectors)
    search = SearchPolicies(HybridRetrieval(SqlChunkSearch(engine), EMBEDDINGS, IdentityReranker()))

    found = search(PolicySearch(document.chunks[1].content, limit=1))

    assert [(c.document_key, c.version, c.ordinal) for c in found] == [("refund_limits", 2, 1)]
    assert found[0].content == document.chunks[1].content


def test_searching_policies_in_an_empty_store_returns_an_empty_result(engine: Engine) -> None:
    search = SearchPolicies(HybridRetrieval(SqlChunkSearch(engine), EMBEDDINGS, IdentityReranker()))

    assert search(PolicySearch("refund window")) == []
