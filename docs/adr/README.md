# Architecture Decision Records

Every significant architecture or modeling decision has its own ADR here. `docs/architecture/` describes the system **as it is**. The ADRs record **why** it is that way, including decisions that were later replaced.

## Rules

1. One decision per file: `NNNN-short-kebab-title.md`, numbered in sequence and never reused.
2. Copy [0000-template.md](0000-template.md).
3. Once an ADR is `Accepted`, its content is never edited. To change the decision, write a new ADR and set the old one to `Superseded by ADR-NNNN`. The status line is the only part you update.
4. Code, migrations and the denormalization register link to ADRs by number (`ADR-0004`).
5. Add every new ADR to the index below in the same change, with its area and a one-line decision. When an ADR is superseded, update its status in the index too.

## Statuses

| Status | Meaning |
|--------|---------|
| `Proposed` | Written, waiting for the owner's approval. Nothing that depends on it is built yet |
| `Accepted` | Approved. Implementation may rely on it |
| `Rejected` | Considered and declined. Kept for the record |
| `Superseded by ADR-NNNN` | Replaced by a later decision |

## Index

Areas: **Architecture**, **Data**, **Agent**, **Retrieval**, **Controls** (approvals, execution, audit), **Security**.

| ADR | Area | Title | Decision in one line | Status | Date |
|-----|------|-------|----------------------|--------|------|
| [0001](0001-modular-monolith.md) | Architecture | Modular monolith with one schema per bounded context | One deployable; each context is a package with its own PostgreSQL schema, integrated via `api` modules and outbox events | Accepted | 2026-11-09 |
| [0002](0002-money-as-integer-minor-units.md) | Data | Money as integer minor units, single currency in v1 | `BIGINT` minor units + currency code; `Decimal` for intermediates, rounded once with `ROUND_HALF_EVEN` | Accepted | 2026-11-09 |
| [0003](0003-typed-table-per-source-record.md) | Data | One typed table per source record type | Each source record type gets its own constrained table; raw payload kept separately as a snapshot | Accepted | 2026-11-09 |
| [0004](0004-separate-orm-models-and-mappers.md) | Architecture | Separate ORM models and mappers | SQLAlchemy models live in adapters; mappers translate to plain-Python domain aggregates | Accepted | 2026-11-09 |
| [0005](0005-llm-provider-behind-port.md) | Agent | LLM provider behind a port | `HypothesisGenerator` port returns domain objects; Claude proposed as default, scripted fake in tests | Accepted | 2026-11-09 |
| [0006](0006-embeddings-and-reranker.md) | Retrieval | Local embedding model and reranker | Local open models behind ports; concrete models and `VECTOR(N)` chosen in Phase 3 by retrieval eval | Accepted | 2026-11-09 |
| [0007](0007-approval-policy.md) | Controls | Approval policy: four-eyes above a threshold | One approver up to a configurable threshold, two distinct approvers above it; proposer never approves | Accepted | 2026-11-09 |
| [0008](0008-action-execution-model.md) | Controls | Action execution through an adjustment ledger and outbox | Execution writes an adjustment entry + outbox event in one transaction; relay calls a fake gateway, at most once | Accepted | 2026-11-09 |
| [0009](0009-frontend-authentication.md) | Security | Seeded development users with roles for frontend auth | Seeded users with roles and a signed session; backend refuses dev auth outside `local`/`test` | Accepted | 2026-11-09 |
| [0010](0010-architecture-standards.md) | Architecture | Architecture and data modeling standards | 3NF + denormalization register, pragmatic DDD, hexagonal with justified ports, SOLID without generic repositories | Accepted | 2026-11-09 |
| [0011](0011-settlement-batch-source.md) | Data | Settlement batches as a domain concept with the gateway report as their source | Three independent views of a batch: gateway report (seventh source record), movements and bank credit | Accepted | 2026-11-09 |
| [0012](0012-order-payment-invariant-and-duplicate-detection.md) | Data | Order-payment invariant I1 and duplicate payment detection | I1 keeps its literal wording; new I10 "every order has exactly one payment" (split payments out of scope in v1) catches duplicates | Accepted | 2026-11-09 |
| [0013](0013-anomaly-invariant-traceability.md) | Data | Anomaly-to-invariant traceability matrix | Which invariants each anomaly breaks and why, multi-violation cases, and the extra violations prevented on purpose | Accepted | 2026-11-09 |
| [0014](0014-business-days-and-csv-serialization.md) | Data | Business-day calendar and CSV serialization | Mon-Fri minus a fictional configurable holiday calendar; CSV dialect written down; approved money serialization unchanged | Accepted | 2026-11-09 |
| [0015](0015-anomaly-rate-denominators.md) | Data | Denominators for anomaly rates, prevalence and the affected share | Each type's own population; "affected" = orders directly affected along the chain; prevalence reported apart from model metrics | Accepted | 2026-11-09 |
| [0016](0016-reconciliation-run-scope.md) | Data | A run reports what belongs to its period, anchored on the settlement batch date | Rules see every record; a discrepancy belongs to the period of its latest batch date; live runs of a ruleset never overlap; fingerprints unique per run; missing reference data fails the run | Accepted | 2026-11-10 |
| [0017](0017-period-closing-cutoff.md) | Data | A period is reconciled only once its last payouts are in the bank data | A run starts only when imported bank data reaches the period end plus the settlement lag; run replacement moves to 2c | Superseded by ADR-0020 | 2026-11-10 |
| [0018](0018-event-actor-without-authentication.md) | Security | Every domain event names its actor before authentication exists | Units of work stamp the caller's `Actor` on each outbox row; commands and handlers are `system`, `PATCH /cases/{id}` takes a claimed `user` from `X-Actor-Id` | Accepted | 2026-11-10 |
| [0019](0019-crashed-run-recovery-by-liveness-lock.md) | Data | A run left running by a crash is recovered through a liveness lock | The running process holds a session advisory lock on its run; the next reconcile of the ruleset fails every `running` run whose lock is free; a finished run is saved only while still `running` | Accepted | 2026-11-11 |
| [0020](0020-period-closing-by-statement-coverage.md) | Data | A period is reconciled only once its bank statements cover it without a gap | Each imported bank batch is a statement covering its first to last value date; the reach from the period start stops at the first uncovered business day; the due date rule of ADR-0017 stays | Accepted | 2026-11-11 |
| [0021](0021-run-replacement.md) | Data | A completed run is replaced only on request, and its cases follow their discrepancies | `--replace` / `"replace": true` runs beside the completed run (running and completed runs excluded separately) and swaps them in one transaction; each old discrepancy links its successor by fingerprint; cases move or resolve as `superseded` in any event order | Accepted | 2026-11-12 |
| [0022](0022-audit-trail-hash-chain.md) | Controls | The audit trail is an append-only hash chain guarded by a trigger | Each entry's SHA-256 covers its content and the previous hash; appends serialized by an advisory lock; a trigger rejects `UPDATE`/`DELETE` for every role; tamper-evident, not tamper-proof | Accepted | 2026-11-15 |
| [0023](0023-retrieval-models-and-chunk-size.md) | Retrieval | Retrieval models and chunk size chosen by the labeled evaluation | 400-character chunks, `BAAI/bge-small-en-v1.5` (`VECTOR(384)`) and `Xenova/ms-marco-MiniLM-L-6-v2` over the top 10, picked by the D3 rule on 26 labeled queries | Accepted | 2026-11-25 |
| [0024](0024-mutation-testing-at-phase-closure.md) | Process | Mutation testing runs once at each phase closure, outside the quality gate | `mutmut` on the phase's domain and application code with its unit tests, in a scratch copy; every survivor gets a test or a reason; never in `scripts/check.sh` | Accepted | 2026-12-07 |
| [0025](0025-llm-provider-and-model.md) | Agent | The investigation agent's LLM provider | Gemini API free tier with structured outputs (synthetic data only); exact model ID and rate limits recorded in T9; OpenAI with the owner's key is the fallback | Accepted | 2026-12-09 |
