"""``recon-evaluate-retrieval``: scores the retrieval production runs on the labeled dataset,
over the corpus stored in PostgreSQL: lexical, vector, hybrid (RRF) and hybrid + rerank
(S6). Writes a Markdown report. ``recon-compare-retrieval`` chooses the models; this measures
what they retrieve once stored."""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from recon.knowledge.adapters.outbound.fake_models import IdentityReranker
from recon.knowledge.adapters.outbound.labeled_queries import load_labeled_queries
from recon.knowledge.application.hybrid_retrieval import RERANK_DEPTH, HybridRetrieval
from recon.knowledge.application.ports import (
    NO_FILTERS,
    ChunkSearch,
    DocumentRepository,
    EmbeddingProvider,
    Reranker,
)
from recon.knowledge.application.retrieval_evaluation import (
    ChunkRef,
    InvalidLabel,
    evaluate,
    missed_at,
    relevant_chunks,
)

type Retriever = Callable[[str], list[ChunkRef]]

DATASET = Path("evaluation/retrieval/policy_queries.json")
DEPTH = RERANK_DEPTH  # every retriever returns its top 10, the most the hybrid one returns


def _retrievers(
    search: ChunkSearch, embeddings: EmbeddingProvider, reranker: Reranker
) -> dict[str, Retriever]:
    # The identity reranker keeps the fused order: the hybrid row without a cross-encoder.
    fused = HybridRetrieval(search, embeddings, IdentityReranker())
    reranked = HybridRetrieval(search, embeddings, reranker)
    return {
        "lexical (full text)": lambda q: [
            (h.document_key, h.ordinal) for h in search.full_text(q, DEPTH, NO_FILTERS)
        ],
        f"vector ({embeddings.model})": lambda q: [
            (h.document_key, h.ordinal)
            for h in search.vector(embeddings.embed_query(q), embeddings.model, DEPTH, NO_FILTERS)
        ],
        "hybrid (RRF)": lambda q: [
            (c.document_key, c.ordinal) for c in fused.retrieve(q, limit=DEPTH)
        ],
        f"hybrid + rerank ({reranker.model})": lambda q: [
            (c.document_key, c.ordinal) for c in reranked.retrieve(q, limit=DEPTH)
        ],
    }


def _nothing_evaluated(reason: str) -> int:
    print(f"recon-evaluate-retrieval: nothing evaluated: {reason}", file=sys.stderr)
    return 2


def run(
    argv: Sequence[str] | None,
    *,
    documents: DocumentRepository,
    search: ChunkSearch,
    embeddings: EmbeddingProvider,
    reranker: Reranker,
) -> int:
    """Exit codes: 0 the report is written, 2 nothing was evaluated (no dataset, or the
    corpus is not stored: run ``recon-ingest-corpus`` first)."""
    parser = argparse.ArgumentParser(prog="recon-evaluate-retrieval", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root")
    parser.add_argument("--report", type=Path, required=True, help="Markdown report to write")
    args = parser.parse_args(argv)

    try:
        dataset = load_labeled_queries(args.root / DATASET)
        keys = [path.stem for path in sorted((args.root / dataset.corpus).glob("*.md"))]
    except (OSError, InvalidLabel) as exc:
        return _nothing_evaluated(str(exc))
    stored = {key: documents.latest(key) for key in keys}
    corpus = {key: d for key, d in stored.items() if d is not None}
    if not keys or len(corpus) < len(keys):
        absent = sorted(set(keys) - corpus.keys()) or [str(dataset.corpus)]
        return _nothing_evaluated(f"not in the store: {', '.join(absent)}")
    try:
        relevant = [relevant_chunks(q, corpus) for q in dataset.queries]
    except InvalidLabel as exc:  # the stored text is not the labeled one
        return _nothing_evaluated(str(exc))

    chunks = sum(len(d.chunks) for d in corpus.values())
    lines = [
        "# Retrieval evaluation",
        "",
        f"- Dataset: `{DATASET}`, {len(dataset.queries)} queries over `{dataset.corpus}`",
        f"- Store: PostgreSQL, {chunks} chunks in {len(corpus)} documents (current versions)",
        f"- Models: embedding `{embeddings.model}`, reranker `{reranker.model}`",
        f"- Each retriever returns its top {DEPTH}; a query is missed when recall@3 < 1.",
        "",
        "| retriever | recall@3 | MRR | nDCG@3 | recall@5 | missed at 3 |",
        "|---|---|---|---|---|---|",
    ]
    for name, retrieve in _retrievers(search, embeddings, reranker).items():
        results = [
            (retrieve(q.query), rel) for q, rel in zip(dataset.queries, relevant, strict=True)
        ]
        at3, at5 = evaluate(results, k=3), evaluate(results, k=5)
        missed = missed_at(dataset.queries, results, k=3)
        lines.append(
            f"| {name} | {at3.recall_at_k:.3f} | {at3.mrr:.3f} | {at3.ndcg_at_k:.3f}"
            f" | {at5.recall_at_k:.3f} | {', '.join(missed)} |"
        )
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report: {args.report}")
    return 0
