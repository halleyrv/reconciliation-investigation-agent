# AI Reconciliation & Investigation Agent

[![check](https://github.com/halleyrv/reconciliation-investigation-agent/actions/workflows/check.yml/badge.svg)](https://github.com/halleyrv/reconciliation-investigation-agent/actions/workflows/check.yml)

A financial reconciliation and investigation system. It ingests records from independent sources (orders, payment gateway captures, bank statements, refunds, fees, authorizations), detects discrepancies with a deterministic engine, and retrieves the policies that explain them with hybrid RAG and explicit evidence verification. The goal is an investigation agent that proposes resolutions which a human must approve. The agent comes next (Phase 4).

All data is synthetic, produced by an independent Financial Data Simulator. No real customer or financial data is used.

## What works today

| Phase | Delivered | Evidence |
|-------|-----------|----------|
| 1. Financial Data Simulator | Reproducible datasets (same seed = byte-identical files) with injected anomalies and a ground-truth file | [simulator/README.md](simulator/README.md) |
| 2. Backend and reconciliation engine | Idempotent ingestion, a deterministic matching engine, cases, a hash-chained audit trail and an HTTP API | Precision and recall **100%** on all 13 discrepancy types, on the [200-order sample](docs/evaluation/p2b-seed-42-orders-200.md) and a [2,000-order held-out seed](docs/evaluation/p2b-heldout-seed-20261110-orders-2000.md) |
| 3. Hybrid RAG and evidence verification | Versioned policy corpus in PostgreSQL, full-text + pgvector search fused by Reciprocal Rank Fusion and reranked by a cross-encoder, typed claims whose citations are checked against the stored text | recall@3 **0.981** on 26 labeled queries, against 0.865 for full text alone ([report](docs/evaluation/p3-retrieval-policy-queries.md)) |

Next: the LangGraph investigation agent (4), resolution with human approval (5), evaluation and benchmarking (6), the frontend (7), and reliability and deployment (8). See the [roadmap](docs/roadmap/README.md).

## How it fits together

```mermaid
flowchart LR
    SIM[Financial Data Simulator] -- export files --> ING[Ingestion]
    ING -- canonical records --> REC[Reconciliation engine]
    REC -- DiscrepancyDetected --> INV[Investigation: cases]
    INV -- "retrieve(), verify()" --> KNO[Knowledge: hybrid RAG]
    ING & REC & INV -- every domain event --> AUD[Audit: hash chain]
    INV -. Phase 4 .-> AGENT[LangGraph agent]
    AGENT -. Phase 5 .-> RES[Resolution + human approval]
```

A modular monolith: one Python package and one PostgreSQL schema per bounded context ([bounded contexts](docs/architecture/bounded-contexts.md)).

## Engineering highlights

The corpus is small and synthetic, and the patterns are the ones a production system needs. They are applied on purpose, and the decisions behind them are recorded as ADRs.

- **Deterministic money.** Amounts are integer minor units plus a currency, never `float` ([ADR-0002](docs/adr/0002-money-as-integer-minor-units.md)). The LLM never does arithmetic or matching.
- **Hexagonal layers, enforced.** `domain` imports only the standard library. Frameworks live in adapters. Contexts talk only through each other's `api` module. Fifteen `import-linter` contracts check this on every commit and in CI.
- **The database guarantees idempotency.** Re-importing a file, re-running a period or re-ingesting a policy is safe because of `UNIQUE` keys and constraints, not only application checks.
- **Auditable by design.** Every domain event lands in an append-only, hash-chained audit log ([ADR-0022](docs/adr/0022-audit-trail-hash-chain.md)).
- **Measured, not assumed.** The embedding model, the reranker and the chunk size were chosen by a labeled evaluation ([ADR-0023](docs/adr/0023-retrieval-models-and-chunk-size.md)). Retrieval never guarantees truth, so citations are verified explicitly.
- **Test-first.** Every behavior starts with a failing test. Integration tests run against a real PostgreSQL. 23 architecture decision records explain the trade-offs ([index](docs/adr/README.md)).

## Stack

Python 3.14 · uv · PostgreSQL 18 + pgvector · SQLAlchemy 2 · Alembic · FastAPI · fastembed (ONNX: `bge-small-en-v1.5`, `ms-marco-MiniLM-L-6-v2`) · pytest · ruff · mypy · import-linter · Docker Compose · GitHub Actions. LangGraph arrives in Phase 4.

## Quickstart

Requirements: [`uv`](https://docs.astral.sh/uv/) (verified with 0.12.5) and Docker with Compose (verified with Docker 29.4.0). Python 3.14 is pinned in `.python-version`, and `uv` downloads it when it is missing.

```bash
git clone https://github.com/halleyrv/reconciliation-investigation-agent.git
cd reconciliation-investigation-agent
uv sync --locked
git config core.hooksPath .githooks       # run the quality gate before every commit
```

Reconcile the committed 200-order sample and score the result against its ground truth:

```bash
docker compose up -d --wait db                          # PostgreSQL 18 + pgvector
uv run --locked alembic -c backend/alembic.ini upgrade head
uv run --locked recon-import simulator/samples/orders-200-seed-42
uv run --locked recon-reference backend/reference/gateway-policy-2026.json
uv run --locked recon-reconcile --from 2026-10-01 --to 2026-10-31
uv run --locked recon-evaluate simulator/samples/orders-200-seed-42 --from 2026-10-01 --to 2026-10-31 \
    --report /tmp/evaluation.md
```

Ingest the policies and measure retrieval. The models run in the `models` Compose service, because the ONNX runtime has no Intel macOS wheel for Python 3.14:

```bash
docker compose run --rm models uv run --locked recon-ingest-corpus \
    simulator/samples/orders-200-seed-42/policies --effective-from 2026-10-01
docker compose run --rm models uv run --locked recon-evaluate-retrieval --report /tmp/retrieval.md
```

Every command, its options, exit codes and the HTTP API are in [backend/README.md](backend/README.md).

## Quality gate

```bash
scripts/check.sh
```

It runs the format check, lint, the import contracts, the type checks and the full test suite against the Compose PostgreSQL, and stops at the first failure. The pre-commit hook and CI run the same script. Where fastembed cannot be installed (Intel macOS), the real-model tests are skipped, and CI runs them.

## Principles

- PostgreSQL is the source of truth.
- Financial calculations and transaction matching are deterministic. The LLM never does arithmetic or matching.
- The LLM never invents transactions, approvals or evidence, and every conclusion references its evidence.
- Every consequential action requires explicit human approval.
- Every operation is idempotent, and every case has an auditable history.

## Documentation

| Topic | Document |
|-------|----------|
| Product brief | [docs/product-brief.md](docs/product-brief.md) |
| Roadmap and phase specs | [docs/roadmap/](docs/roadmap/README.md) |
| Architecture | [docs/architecture/](docs/architecture/README.md) |
| Architecture decisions (ADRs) | [docs/adr/](docs/adr/README.md) |
| Backend commands and HTTP API | [backend/README.md](backend/README.md) |
| Evaluation reports | [docs/evaluation/](docs/evaluation/) |
| Financial Data Simulator | [simulator/README.md](simulator/README.md) |
| Phase review process | [docs/process/phase-review.md](docs/process/phase-review.md) |
| How the project is built with coding agents (task logs, evidence) | [AGENTS.md](AGENTS.md), [odd/tasks/](odd/tasks/) |

## License

Copyright (c) 2026 Halley Rios. All rights reserved. The code is public for review only. No license is granted to use, copy, modify or distribute it.
