# P4 LangGraph investigation agent

Objective: the investigation agent: a LangGraph graph (inbound adapter of Investigation) that investigates an existing case with read-only tools, deterministic calculations and an LLM behind the `HypothesisGenerator` port (ADR-0005), persists evidence and findings in `investigation.*`, pauses for a human review of the investigation and resumes from the stored decision. Spec: `docs/roadmap/phase-4-langgraph-investigation-agent.md` (with its amendments).
Branch: `feat/p4-langgraph-investigation-agent`. Delivery: same as Phase 3 (`AGENTS.md` quality-gate rules 4-6, chained-pr strategy `feature-branch-chain`): one PR per task from `feat/p4-tX-<name>` into the phase branch; one final PR into `main` after the phase review and the owner report. Forecast: well over 400 authored lines in total, about 400 per task. Test runner: `pytest` through `uv run --locked`; integration tests on PostgreSQL (`pgvector/pgvector:pg18` from `compose.yaml`); graph tests use a scripted LLM fake, never a real provider. Migrations 0001-0006 are on `main`: every schema change is a new revision.

## Specs

Quoted verbatim from the phase file. The phase file has no acceptance criteria: the checkboxes below are derived by the agent (A1) and the owner may amend them.

- **S1** "Implement the AI investigation agent using LangGraph." "The agent must investigate existing reconciliation cases." "Implement these nodes:" "classify_discrepancy" "plan_investigation" "retrieve_transactions" "retrieve_evidence" "retrieve_policies" "analyze_case" "calculate_impact" "verify_findings" "human_review" "finalize_investigation"
  - [ ] The compiled graph has exactly these ten nodes, and a test asserts the node set
  - [ ] A run starts from an existing case ID; an unknown case is rejected and no agent run is recorded
  - [ ] Nodes hold no business rules: each calls an Investigation use case or a tool (import contract and review)
- **S2** "Implement tools for:" "1. Searching transactions." "2. Searching refunds." "3. Retrieving internal authorization records." "4. Searching financial policies." "5. Calculating financial impact." "6. Retrieving case evidence." Amendment 2026-11-09: "It runs after Hybrid RAG (Phase 3), whose `knowledge.api.retrieve` backs the `retrieve_policies` node and the policy-search tool."
  - [ ] Each of the six tools exists, is read-only and wraps a use case or another context's `api` query
  - [ ] The policy-search tool returns the chunks of `knowledge.api.retrieve` with key, version and ordinal
  - [ ] A tool result that finds nothing is an explicit empty result, never an invented record
- **S3** "Typed graph state." "Conditional routing." "Bounded investigation loops." "Tool execution validation." "Structured outputs."
  - [ ] The graph state is a typed structure holding IDs and validated DTOs, checked by `mypy`
  - [ ] A test per conditional edge proves the route taken for each branch
  - [ ] A run that keeps asking for more evidence stops at the configured maximum and ends as inconclusive, not in an endless loop
  - [ ] A tool call with invalid arguments, or naming an unknown tool, is rejected before execution and the run continues or ends in a recorded state
  - [ ] LLM output that does not match its schema is rejected and never persisted
- **S4** "Persistent checkpoints." "Human-in-the-loop using LangGraph interrupts." "Resume execution after human approval." Amendment 2026-11-09: "in this phase `human_review` is a review of the **investigation** (accept, reject or send back the findings), not approval of a financial action. The decision is stored in `investigation.*` as a domain record with its actor, and the graph resumes by reading it. The LangGraph checkpoint is never the record of the decision. Approval of consequential actions arrives in Phase 5."
  - [ ] Checkpoints are stored in PostgreSQL (`agent_runtime.*`); a run interrupted at `human_review` resumes in a new process from the stored checkpoint
  - [ ] The run stops at `human_review` with a LangGraph interrupt and writes nothing final before the decision
  - [ ] The review decision (accept, reject, send back) is a row in `investigation.*` with its actor; the graph resumes by reading it
  - [ ] Accept finalizes the investigation, reject ends it without accepted findings, send back returns to the investigation within the loop bound
  - [ ] Resuming twice with the same decision has one effect (principle 7)
- **S5** "Handle missing and contradictory evidence." "Never invent financial records." "Every conclusion must reference evidence IDs."
  - [ ] A finding without at least one evidence ID cannot be persisted (domain invariant and database constraint)
  - [ ] An evidence ID or record ID the tools did not return in this run is rejected by `verify_findings`
  - [ ] Missing evidence produces an explicit `unknown` or inconclusive result, not a conclusion
  - [ ] Contradictory evidence is reported as a contradiction naming both evidence IDs, and the run goes to human review without a single asserted conclusion
- **S6** "Use deterministic Python functions for calculations." "The LLM must investigate and explain, not independently modify financial records."
  - [ ] Financial impact is computed by a pure function over integer minor units and currency (ADR-0002); the same inputs give the same result
  - [ ] An amount in a finding equals a stored calculation; an amount stated by the LLM that matches none is rejected
  - [ ] The agent's database role or use cases write only to `investigation.*`; no tool mutates a financial record
- **S7** "Implement tests for routing, tool selection, evidence grounding and interrupted execution."
  - [ ] Tests exist for each of the four, through the graph's public interface with the scripted LLM fake
- **S8** "Show the graph structure and explain each node."
  - [ ] A committed document shows the graph (Mermaid generated from the compiled graph) and explains each node; a test fails when the diagram no longer matches the graph
- **S9** Amendment 2026-11-09: "Langfuse tracing arrives in this phase, as Phase 0 planned: every agent run has a trace ID stored on `investigation.agent_runs` (principle 9)."
  - [ ] Every agent run row has model, prompt version, graph version and a trace ID; a run ends exactly once
  - [ ] Tracing is behind a seam: tests and a run without Langfuse configured still work and still record a trace ID
- **S10** Amendment 2026-11-09: "The LLM provider and exact model ID are chosen and verified against current documentation in this phase (ADR-0005)."
  - [ ] An ADR records the provider and exact model ID with the documentation checked and its date; the owner accepts it before the provider adapter is built
  - [ ] The provider SDK appears only in `investigation/adapters/outbound/llm/` (import contract)
- **S11** Amendment 2026-11-30: "**Mutation-testing pilot** (a measurement, not a feature): once the evidence verification of the first task (Phase 3 follow-up M1) is hardened, a mutation-testing tool (`mutmut`, or `unclebob/mutator` if `mutmut` does not run on Python 3.14) is run once on that code and on the reconciliation engine's domain, with unit tests only. The report (mutants killed and the surviving ones) is recorded in the ODD document, and each surviving mutant gets a test or a reason. It is not added to `scripts/check.sh`; whether to keep it is decided after the pilot."
  - [x] The report (tool, version, mutants killed and surviving) is in this document's log (T2, L5)
  - [x] Each surviving mutant has a test or a written reason (T2, L5)
  - [x] `scripts/check.sh` is unchanged by the pilot (T2, L5)
- **S12** Phase 3 follow-up M1, accepted by the owner as the first task of Phase 4 (P3 L23: "M1 first (the verifier proves provenance, not support: decide before the agent produces claims)"). P3 L21: "`evidence_holds` is true for a statement its quote contradicts (the verifier proves provenance, not support; rename to `citations_verified`?, minimum quote length?)".
  - [x] The name of the verifier's result states what it proves, per the owner's decision D1 (T1, L3)
  - [x] A verified citation of a version that is no longer current says so (D3: M2; T1, L3)
  - [ ] The agent's `verify_findings` does not treat verified citations as proof that the claim is supported

### Agent assumptions (to confirm with the owner)

- **A1** The acceptance criteria above are derived from S1-S12; the phase file gives none.
- **A2** The six tools read through the `api` module of each context (Ingestion, Reconciliation, Knowledge) and Investigation's own queries. "Internal authorization records" are the refund authorizations Ingestion already stores.
- **A3** "Tool selection" (S7) is tested with the scripted fake: given a plan, the graph calls the tools the plan names and no others. Which tools a real model picks is measured in Phase 6, not here.
- **A4** The tables `agent_runs`, `calculations`, `calculation_inputs`, `evidence`, `findings` and `finding_evidence` follow the DDL already in `docs/architecture/data-model.md`; the review decision is a new table recorded there in the same change.
- **A5** No test in the gate calls a real LLM or Langfuse. The real provider adapter is exercised by one manual run recorded in the log.

### Open decisions (owner)

- **D1** (decided by the owner on 2026-12-06, L3: rename, no minimum quote length) M1: (a) rename `evidence_holds` to `citations_verified`, or keep the name? (b) a minimum quote length, and which? Agent's proposal: rename, because the check proves the quote exists in the cited version, not that it supports the claim; a minimum of about 20 characters so a one-word quote cannot "verify" a claim. Whether a claim is supported stays a judgment recorded as such (human review now, an evaluation in Phase 6).
- **D2** (open, blocks T3) LLM provider and exact model ID (S10, ADR-0005 proposes Anthropic Claude). The agent checks the current documentation and proposes an ADR; the owner accepts it.
- **D3** (M2 decided by the owner on 2026-12-06, L3: in T1; the rest open) Which Phase 3 follow-ups enter this phase. Agent's proposal: M2 (a citation of a superseded version is `verified` with nothing saying it is outdated) and M4 (no bootstrap factory composes `HybridRetrieval`) enter, because the agent consumes both (T1 and T5). M3 (`effective_from` ignored), M5 (RRF below vector alone on 11 chunks), M6, L1-L7 and the three advisories of P3 L22 stay recorded and are decided at the phase closure. The recall@k re-run with the k the agent passes to the LLM (P3 L20) is in T9.

## Tasks

| ID | Specs | Route | Status | Evidence |
|----|-------|-------|--------|----------|
| T1 | S12, D1, D3 (M2): harden evidence verification in Knowledge: result name, superseded-version signal | inline | done | L3; `299771e` |
| T2 | S11: mutation-testing pilot on the T1 code and the reconciliation engine's domain, unit tests only | inline | done | L5, L6; `31ba913` |
| T3 | S10, S3 (structured outputs), D2: provider ADR; `HypothesisGenerator` port, scripted fake, domain objects for plan, hypothesis and finding draft | inline | pending (D2) | |
| T4 | S5, S6, S9, A4: migration 0007 and Investigation domain: `AgentRun` (ends once), `Evidence` (snapshot + hash), `Calculation`, `Finding` (at least one evidence ID), use cases and repositories | inline | pending | |
| T5 | S2, S6, A2, D3 (M4): the six tools as use cases over the read APIs, deterministic impact calculation, `HybridRetrieval` composed in bootstrap, tool argument validation | inline | pending | |
| T6 | S1, S3, S7 (routing, tool selection): typed state, ten nodes, conditional routing, bounded loops, on the scripted fake and an in-memory checkpointer | inline | pending | |
| T7 | S5, S7 (evidence grounding), S12: `verify_findings`: evidence IDs seen in the run, amounts equal to calculations, missing and contradictory evidence | inline | pending | |
| T8 | S4, S7 (interrupted execution): PostgreSQL checkpoints (`agent_runtime`), `human_review` interrupt, review decision in `investigation.*`, idempotent resume | inline | pending | |
| T9 | S9, S10, S8: Langfuse tracing seam and trace ID, real provider adapter, command to run an investigation, graph document, recall@k re-run (P3 L20) | inline | pending | |
| T10 | Phase closure: `docs/process/phase-review.md`, docs and ADR index, D3 leftovers, owner report | inline + independent reviewer | pending | |

Order: T1 -> T2 -> T3 -> T4 -> T5 -> T6 -> T7 -> T8 -> T9 -> T10. T3 may be split (ADR first) if D2 is still open when T2 closes; T4 does not depend on D2.

## Log

- **L1** (2026-11-30) Owner, asked "¿Arranco creando el documento ODD de la fase 4?" after the list of next steps (1: create the ODD document and split the phase into tasks): "empieza por la 1 , cuando termines me avisas porque cambiare de modelo para que continue las tareas"
- **L2** (2026-11-30) Phase start on `feat/p4-langgraph-investigation-agent` at `a47ea9b` (the branch already existed, cut from `main` after the Phase 3 merge). Baseline `scripts/check.sh`: exit 0, 504 passed, 1 skipped, 262 s. This document created with S1-S12 (acceptance criteria as checkboxes, derived by the agent: A1), ten tasks and three open owner decisions (D1 blocks T1, D2 blocks T3, D3). Roadmap: Phase 4 `in progress`. Exception to TDD: documentation only, checked by `ruff format --check .` in the gate. Present today (grep of `pyproject.toml`): `langgraph`, `langchain_anthropic` and `anthropic` are named in the import contracts only; no dependency is installed yet. Next: the owner decides D1, then T1.
- **L3** (2026-12-06) Owner on D1, after the agent withdrew the 20-character minimum (it guards an unobserved failure with an unmeasured threshold, rejects real short quotes such as "7 business days", and does not close M1: a long quote can still contradict the claim): "que ganamos con un minimo de 20 caracteres por cita?", "que recomiendas y porqeu?", then to "¿Arranco T1 con el renombre a `citations_verified` y la marca de versión reemplazada?": "si arranca". D1: rename, no minimum quote length; a minimum is reconsidered only if the Phase 6 evaluation shows the real model citing empty fragments. D3: M2 enters T1. T1 on `feat/p4-t1-citation-verification` from `5188081`. Baseline `scripts/check.sh`: the first run stopped at `docker compose` (OrbStack was not running); after `orb start`, exit 0, 504 passed, 1 skipped, 247 s. Built: `ClaimVerification.evidence_holds` renamed `citations_verified`, its docstring and the module docstring state that it proves provenance, not support; `CitationCheck.superseded` is true when a later version of the cited document is stored (a superseded citation is still `verified`: the quote exists where it says; whether a finding may rest on it is decided by `verify_findings` in T7). "Later" is the highest stored version, as retrieval uses: `effective_from` is ignored (M3, still open). A citation whose version is not found is never superseded. Docs: `bounded-contexts.md` integration row. RED: `uv run --locked pytest -q backend/tests/unit/knowledge/test_verify_evidence.py` -> 6 failed: `AttributeError: 'ClaimVerification' object has no attribute 'citations_verified'` (5), `AttributeError: 'CitationCheck' object has no attribute 'superseded'` (1). GREEN: `uv run --locked pytest -q backend/tests/unit/knowledge backend/tests/integration/knowledge` -> 85 passed, 1 skipped. No caller outside Knowledge's tests used `evidence_holds` (grep of `backend`, `docs`, READMEs).
- **L4** (2026-12-06) T1 closed: commit `299771e`, gate in the hook: exit 0, 506 passed, 1 skipped (504 + the 2 new tests). Native review gate on the slice `5188081..299771e`: risk `medium`, `review_due` false (`under_budget`); no review. Risk: item 3 considered and not applied: `evidence_holds` is renamed in `knowledge.api`, but nothing outside Knowledge's own tests consumes it yet. Next: PR of T1 into the phase branch on the owner's approval, then T2 (mutation-testing pilot).
- **L5** (2026-12-06) Owner: "continua T2". T2 on `feat/p4-t2-mutation-testing-pilot` from `9bbd625` (the phase branch with T1 merged, PR #30). Baseline `scripts/check.sh`: exit 0, 506 passed, 1 skipped, 326 s.
  - **Tool:** `mutmut` 3.10.0 runs on Python 3.14.8, so `unclebob/mutator` was not needed. It ran in a scratch copy (`git archive HEAD` in a `mktemp`-style scratch directory, `uv add --dev mutmut` there only): the repository, its lockfile and `scripts/check.sh` are unchanged. Two workarounds, both scratch-only: mutmut derives module names from paths and strips only a leading `src.`, so `backend/src/recon` was moved to `src/recon`; the editable install's `recon.pth` was pointed at `mutants/src`, otherwise the tests import the unmutated package and mutmut reports "no test case for any mutant". Config: `source_paths = ["src"]`, `only_mutate` = `src/recon/reconciliation/domain/*` and `src/recon/knowledge/application/verify_evidence.py`, tests `backend/tests/unit/reconciliation` and `backend/tests/unit/knowledge` (unit only), `mutmut run --max-children 8`: 43 s.
  - **First run:** 794 mutants, 719 killed, 75 survived, 0 without tests, 0 timeouts.
  - **Tests added** (they pass on the code as it is; each fails against the mutants it targets, proven by the second run): fee of a large amount (`/ 10_000` vs `/ 10001` was hidden by rounding), a free schedule is valid and a negative rate or fixed fee is not, a schedule applies on its first day, schedules that only touch do not overlap (both directions), a one-day period, the fingerprint's canonical form pinned to an independently computed SHA-256 (stored fingerprints must survive an upgrade), `normalize_reference` output, a refund's role in its batch group, every unauthorized refund is reported after covered and duplicated ones (`continue` -> `break`), a fee mismatch is found after a dangling and an unscheduled fee (`continue` -> `break`), a payment of no order without a fee and its unauthorized refund (`.get` default; `_with_order` with no order), an order placed at the capture instant and a payout on the batch day are in sequence, a payout of a batch with no members is an amount mismatch (`batch_members` defaults), a disputed payout leaves its batch unlinked and the next batch linked, a payment captured after its batch date leaves the batch unlinked, a disputed fee or refund alone removes its order's clean link, a discrepancy with no dated record belongs to no period (`max` default), the run's `started_at` through `ReconcilePeriod`, a citation one past the last chunk and the citation echoed in each failed check.
  - **Second run:** 794 mutants, 764 killed, 30 survived. Per file (mutants / killed / survived): `rules.py` 410/409/1, `engine.py` 179/170/9, `fees.py` 48/45/3, `run.py` 42/34/8, `verify_evidence.py` 37/37/0, `snapshot.py` 33/33/0, `results.py` 30/21/9, `calendar.py` 15/15/0.
  - **Reasons for the 30 survivors:**
    - 22 change only an exception's message text (`None`, `XX...XX`, upper case) in `ReconciliationRun.__post_init__`/`superseded`/`_finish`, `FeeSchedule.__post_init__`/`fee_for`, `Discrepancy.__post_init__`, `MatchGroup.__post_init__` and `MatchingEngine.run`. The exception type is the contract; tests match a key word only where it tells two rules apart. Pinning wording would make every rephrase a test change.
    - `Discrepancy.fingerprint` mutant 8 (`separators=(",", "XX:XX")`): equivalent; the key separator applies to JSON objects and the canonical form holds only lists and strings.
    - `DuplicateRefundRule.detect` mutant 2 (`copies[1]` for `copies[0]`): equivalent; the copies are grouped by payment and amount, the only fields read from `first`.
    - `_batch_day` mutants 4, 5, 8: equivalent; every match group has a settlement member, and every member of a group anchors to its batch date, so any member gives the same day.
    - `_link_batches` mutants 9, 11 (`credits_by_settlement.get` default): unreachable; a settlement without a credit is always disputed by `missing_in_bank`, so the guard returns on `s.ref in disputed` first.
    - `_link_batches` mutant 32 (`continue` -> `break` on an unbalanced batch): unreachable through the catalog; an unbalanced batch is always disputed by `amount_mismatch` first. The guard stays as a defense if a rule is removed.
  - **Observations for the keep-or-drop decision:** 45 of 75 survivors were real gaps, all boundaries or skipped-branch paths (`<` vs `<=`, `continue` vs `break`, `.get` defaults, disputed-record paths) that the example-based tests did not reach; none was a bug in the code. Cost: 43 s per run on 8 workers, plus a scratch-only layout workaround (mutmut 3.10 assumes `src/` or a flat layout). Whether to keep it is the owner's decision (S11).
- **L6** (2026-12-06) T2 closed. GREEN: `uv run --locked pytest -q backend/tests/unit/reconciliation backend/tests/unit/knowledge` -> 155 passed, 1 skipped (141 before). TDD note: these tests pin behavior that already exists, so they pass on the code; their RED is the mutant they kill, shown by the second run (75 -> 30 survivors). No production code changed. Commit `31ba913`, gate in the hook: exit 0, 520 passed, 1 skipped (506 + 14), 252 s. Native review gate on the slice `9bbd625..31ba913`: risk `medium`, `review_due` false (`under_budget`); no review. Risk: none (tests only; no production code, schema or contract changed). Scratch copy removed. Next: PR of T2 into the phase branch on the owner's approval; the owner decides whether mutation testing stays (S11); D2 (provider and model) blocks T3.
