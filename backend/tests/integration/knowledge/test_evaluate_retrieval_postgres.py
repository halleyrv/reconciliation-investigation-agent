"""``recon-evaluate-retrieval`` measures the pipeline production runs: the four retrievers read
the corpus stored in PostgreSQL through ``SqlChunkSearch`` and ``HybridRetrieval``."""

from datetime import date
from pathlib import Path

from sqlalchemy import Engine

from recon.knowledge.adapters.inbound.evaluate_retrieval import run
from recon.knowledge.adapters.outbound.fake_models import HashEmbeddings, IdentityReranker
from recon.knowledge.adapters.outbound.labeled_queries import load_labeled_queries
from recon.knowledge.adapters.outbound.sql import SqlChunkSearch, SqlDocumentRepository
from recon.knowledge.application.ingest_corpus import IngestCorpus
from recon.knowledge.application.ranking import rank_by_similarity
from recon.knowledge.domain.document import DocumentKind
from recon.shared_kernel.ports import UuidIdGenerator

ROOT = Path(__file__).parents[4]
DATASET = load_labeled_queries(ROOT / "evaluation" / "retrieval" / "policy_queries.json")
EMBEDDINGS = HashEmbeddings(dimension=384)  # VECTOR(384), ADR-0023


def _ingest(engine: Engine) -> None:
    texts = [(p.stem, p.read_text()) for p in sorted((ROOT / DATASET.corpus).glob("*.md"))]
    ingest = IngestCorpus(SqlDocumentRepository(engine), EMBEDDINGS, UuidIdGenerator())
    ingest(texts, DocumentKind.POLICY, date(2026, 10, 1))


def _run(engine: Engine, report: Path) -> int:
    return run(
        ["--root", str(ROOT), "--report", str(report)],
        documents=SqlDocumentRepository(engine),
        search=SqlChunkSearch(engine),
        embeddings=EMBEDDINGS,
        reranker=IdentityReranker(),
    )


def _rows(report: Path) -> list[list[str]]:
    lines = [line for line in report.read_text().splitlines() if line.startswith("| ")]
    return [[cell.strip() for cell in line.split("|")[1:-1]] for line in lines]


def test_the_report_scores_each_retriever_on_the_corpus_stored_in_postgresql(
    engine: Engine, tmp_path: Path
) -> None:
    _ingest(engine)
    report = tmp_path / "retrieval.md"

    exit_code = _run(engine, report)

    rows = _rows(report)
    assert exit_code == 0
    assert rows[0] == ["retriever", "recall@3", "MRR", "nDCG@3", "recall@5", "missed at 3"]
    assert [r[0] for r in rows[1:]] == [
        "lexical (full text)",
        "vector (fake-hash)",
        "hybrid (RRF)",
        "hybrid + rerank (fake-identity)",
    ]
    # The lexical row needs no model, so it equals the full-text baseline of ADR-0023 at 400.
    assert rows[1][1:] == ["0.865", "0.865", "0.833", "1.000", "Q08, Q13, Q17, Q22"]
    # The identity reranker keeps the fused order, so reranking changes nothing.
    assert rows[4][1:] == rows[3][1:]
    text = report.read_text()
    assert "26 queries" in text
    assert "11 chunks in 6 documents" in text


def test_without_the_corpus_in_the_store_nothing_is_evaluated(
    engine: Engine, tmp_path: Path
) -> None:
    report = tmp_path / "retrieval.md"

    assert _run(engine, report) == 2
    assert not report.exists()


def test_the_comparator_ranks_by_vector_as_pgvector_does_for_the_same_model_and_chunks(
    engine: Engine,
) -> None:
    """L14: ``recon-compare-retrieval`` ranks in Python; production ranks in pgvector. For the
    same model and chunks both orders must agree, or the model choice was measured on another
    ranking than the one that runs."""
    _ingest(engine)
    documents = SqlDocumentRepository(engine)
    chunks = [
        ((d.key, c.ordinal), c.content)
        for p in sorted((ROOT / DATASET.corpus).glob("*.md"))
        if (d := documents.latest(p.stem)) is not None
        for c in d.chunks
    ]
    vectors = EMBEDDINGS.embed_passages([body for _, body in chunks])
    search = SqlChunkSearch(engine)

    for query in DATASET.queries:
        vector = EMBEDDINGS.embed_query(query.query)
        in_python = rank_by_similarity(
            vector, [(ref, v) for (ref, _), v in zip(chunks, vectors, strict=True)]
        )
        hits = search.vector(vector, EMBEDDINGS.model, len(chunks))
        assert [(h.document_key, h.ordinal) for h in hits] == in_python, query.id
