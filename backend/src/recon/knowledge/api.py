"""Published interface of the Knowledge context. Other contexts import only this module.

Callers receive a composed ``HybridRetrieval`` and call ``retrieve(query, filters)``, and a
``VerifyEvidence`` to check the citations of their claims against the stored text."""

from recon.knowledge.application.hybrid_retrieval import (
    RERANK_DEPTH,
    RRF_K,
    HybridRetrieval,
    RetrievedChunk,
)
from recon.knowledge.application.ports import ChunkHit, RetrievalFilters
from recon.knowledge.application.verify_evidence import (
    CitationCheck,
    CitationOutcome,
    ClaimVerification,
    VerifyEvidence,
)
from recon.knowledge.domain.claim import Citation, Claim, ClaimKind, InvalidClaim

__all__ = [
    "RERANK_DEPTH",
    "RRF_K",
    "ChunkHit",
    "Citation",
    "CitationCheck",
    "CitationOutcome",
    "Claim",
    "ClaimKind",
    "ClaimVerification",
    "HybridRetrieval",
    "InvalidClaim",
    "RetrievalFilters",
    "RetrievedChunk",
    "VerifyEvidence",
]
