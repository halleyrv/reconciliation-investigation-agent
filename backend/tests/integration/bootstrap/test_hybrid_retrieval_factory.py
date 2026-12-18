"""The composed policy retrieval (Phase 3 follow-up M4) with the real models. fastembed has no
wheel for Intel macOS with Python 3.14 (D4): this runs in CI and the ``models`` service."""

import uuid
from datetime import date

import pytest
from sqlalchemy import Engine

from recon.bootstrap.knowledge import hybrid_retrieval

pytest.importorskip("fastembed", reason="fastembed is not installed on this platform (D4)")

from recon.knowledge.adapters.outbound.fastembed_models import (
    EMBEDDING_MODEL,
    FastembedEmbeddings,
)
from recon.knowledge.adapters.outbound.sql import SqlDocumentRepository
from recon.knowledge.domain.document import Document, DocumentKind

REFUNDS = "# Refund Limits\n\nRefund window: 5 calendar days after the payment is captured.\n"
FEES = "# Fee Schedule\n\nGateway fees are charged per transaction and settled monthly.\n"


def _store(engine: Engine, key: str, content: str) -> None:
    document = Document.first(
        id=uuid.uuid4(),
        key=key,
        kind=DocumentKind.POLICY,
        content=content,
        effective_from=date(2026, 10, 1),
    )
    embeddings = FastembedEmbeddings(EMBEDDING_MODEL)
    vectors = embeddings.embed_passages([c.content for c in document.chunks])
    SqlDocumentRepository(engine).add(document, embeddings.model, vectors)


def test_the_composed_retrieval_ranks_the_relevant_policy_first(engine: Engine) -> None:
    _store(engine, "fee_schedule", FEES)
    _store(engine, "refund_limits", REFUNDS)

    results = hybrid_retrieval(engine).retrieve("How long after capture can I refund?", limit=1)

    assert [(r.document_key, r.version, r.ordinal) for r in results] == [("refund_limits", 1, 0)]
