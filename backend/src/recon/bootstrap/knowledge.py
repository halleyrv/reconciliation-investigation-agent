"""Knowledge composed for its callers (Phase 3 follow-up M4)."""

from sqlalchemy import Engine

from recon.knowledge.api import HybridRetrieval


def hybrid_retrieval(engine: Engine) -> HybridRetrieval:
    """Policy retrieval over PostgreSQL with the models of ADR-0023, as the investigation's
    policy-search tool uses it. Raises ``ModuleNotFoundError`` where fastembed is not installed
    (Intel macOS, D4)."""
    from recon.knowledge.adapters.outbound.fastembed_models import (
        EMBEDDING_MODEL,
        RERANKER_MODEL,
        FastembedEmbeddings,
        FastembedReranker,
    )
    from recon.knowledge.adapters.outbound.sql import SqlChunkSearch

    return HybridRetrieval(
        SqlChunkSearch(engine),
        FastembedEmbeddings(EMBEDDING_MODEL),
        FastembedReranker(RERANKER_MODEL),
    )
