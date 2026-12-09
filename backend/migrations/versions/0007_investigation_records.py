"""investigation schema: agent runs, evidence, calculations and findings (Phase 4).

Revision ID: 0007
Revises: 0006
"""

from alembic import op

revision = "0007"
down_revision = "0006"

# One nullable FK per target, exactly one set: an exclusive arc (data-model.md).
SOURCE_COLUMNS = {
    "order_id": "ingestion.orders",
    "payment_id": "ingestion.payments",
    "refund_id": "ingestion.refunds",
    "fee_id": "ingestion.fees",
    "settlement_id": "ingestion.settlements",
    "bank_transaction_id": "ingestion.bank_transactions",
}
EVIDENCE_COLUMNS = {
    **SOURCE_COLUMNS,
    "authorization_id": "ingestion.authorizations",
    "document_chunk_id": "knowledge.document_chunks",
    "calculation_id": "investigation.calculations",
}


def _one_of(columns: dict[str, str]) -> str:
    fks = ",\n    ".join(f"{c} UUID REFERENCES {t}" for c, t in columns.items())
    return f"{fks},\n    CHECK (num_nonnulls({', '.join(columns)}) = 1)"


UPGRADE = f"""
CREATE TABLE investigation.agent_runs (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES investigation.cases,
    thread_id TEXT NOT NULL UNIQUE CHECK (thread_id <> ''),
    graph_version TEXT NOT NULL CHECK (graph_version <> ''),
    model TEXT NOT NULL CHECK (model <> ''),
    prompt_version TEXT NOT NULL CHECK (prompt_version <> ''),
    trace_id TEXT NOT NULL CHECK (trace_id <> ''),
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'inconclusive', 'failed')),
    input_tokens INT CHECK (input_tokens >= 0),
    output_tokens INT CHECK (output_tokens >= 0),
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ CHECK (finished_at >= started_at),
    CHECK ((status = 'running') = (finished_at IS NULL)),
    UNIQUE (id, case_id)                -- target for evidence and findings (register R20)
);

CREATE TABLE investigation.calculations (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES investigation.cases,
    formula_code TEXT NOT NULL CHECK (formula_code <> ''),
    result_minor BIGINT NOT NULL,
    currency CHAR(3) NOT NULL REFERENCES ref.currencies,
    computed_at TIMESTAMPTZ NOT NULL,
    UNIQUE (id, case_id)                -- target for evidence (register R20)
);

CREATE TABLE investigation.calculation_inputs (
    calculation_id UUID NOT NULL REFERENCES investigation.calculations,
    ordinal INT NOT NULL CHECK (ordinal >= 0),
    {_one_of(SOURCE_COLUMNS)},
    PRIMARY KEY (calculation_id, ordinal)
);

CREATE TABLE investigation.evidence (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL,
    agent_run_id UUID NOT NULL,
    {_one_of(EVIDENCE_COLUMNS)},
    snapshot JSONB NOT NULL,
    snapshot_sha256 CHAR(64) NOT NULL CHECK (snapshot_sha256 ~ '^[0-9a-f]{{64}}$'),
    captured_at TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (agent_run_id, case_id) REFERENCES investigation.agent_runs (id, case_id),
    -- a calculation of another case cannot be evidence here; skipped when calculation_id is NULL
    FOREIGN KEY (calculation_id, case_id) REFERENCES investigation.calculations (id, case_id),
    UNIQUE (id, agent_run_id)           -- target for finding_evidence (register R20)
);

CREATE TABLE investigation.findings (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL,
    agent_run_id UUID NOT NULL,
    hypothesis TEXT NOT NULL CHECK (btrim(hypothesis) <> ''),
    conclusion TEXT NOT NULL CHECK (btrim(conclusion) <> ''),
    confidence NUMERIC(3, 2) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    recorded_at TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (agent_run_id, case_id) REFERENCES investigation.agent_runs (id, case_id),
    UNIQUE (id, agent_run_id)           -- target for finding_evidence (register R20)
);

-- A finding cites evidence of its own run only (S5).
CREATE TABLE investigation.finding_evidence (
    finding_id UUID NOT NULL,
    agent_run_id UUID NOT NULL,
    evidence_id UUID NOT NULL,
    PRIMARY KEY (finding_id, evidence_id),
    FOREIGN KEY (finding_id, agent_run_id) REFERENCES investigation.findings (id, agent_run_id),
    FOREIGN KEY (evidence_id, agent_run_id) REFERENCES investigation.evidence (id, agent_run_id)
);

-- A finding cites at least one piece of evidence (S5), checked at commit so the finding and
-- its citations can be inserted in either order.
CREATE FUNCTION investigation.finding_cites_evidence() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM investigation.finding_evidence WHERE finding_id = NEW.id
    ) THEN
        RAISE EXCEPTION 'finding % cites no evidence', NEW.id USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER finding_cites_evidence
    AFTER INSERT ON investigation.findings
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION investigation.finding_cites_evidence();
"""

DOWNGRADE = """
DROP TABLE investigation.finding_evidence, investigation.findings, investigation.evidence,
    investigation.calculation_inputs, investigation.calculations, investigation.agent_runs;
DROP FUNCTION investigation.finding_cites_evidence();
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
