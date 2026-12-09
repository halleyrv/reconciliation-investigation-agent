"""SQLAlchemy ORM models of the ``investigation`` schema (ADR-0004). Constraints live in
migrations 0003 and 0007; these classes only name the columns the adapter reads and writes."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy import DateTime, MetaData
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(schema="investigation")
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, object]: JSONB,
        datetime: DateTime(timezone=True),
    }


class CaseRow(Base):
    __tablename__ = "cases"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    discrepancy_id: Mapped[uuid.UUID]
    status: Mapped[str]
    priority: Mapped[str]
    assignee_id: Mapped[str | None]
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    close_reason: Mapped[str | None]
    version: Mapped[int]


class OutboxRow(Base):
    __tablename__ = "outbox"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str]
    event_version: Mapped[int]
    payload: Mapped[dict[str, object]]
    created_at: Mapped[datetime]
    published_at: Mapped[datetime | None]
    actor_type: Mapped[str]
    actor_id: Mapped[str]
    aggregate_type: Mapped[str | None]
    aggregate_id: Mapped[uuid.UUID | None]


class AgentRunRow(Base):
    __tablename__ = "agent_runs"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID]
    thread_id: Mapped[str]
    graph_version: Mapped[str]
    model: Mapped[str]
    prompt_version: Mapped[str]
    trace_id: Mapped[str]
    status: Mapped[str]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class CalculationRow(Base):
    __tablename__ = "calculations"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID]
    formula_code: Mapped[str]
    result_minor: Mapped[int]
    currency: Mapped[str]
    computed_at: Mapped[datetime]


class CalculationInputRow(Base):
    __tablename__ = "calculation_inputs"
    calculation_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[uuid.UUID | None]
    payment_id: Mapped[uuid.UUID | None]
    refund_id: Mapped[uuid.UUID | None]
    fee_id: Mapped[uuid.UUID | None]
    settlement_id: Mapped[uuid.UUID | None]
    bank_transaction_id: Mapped[uuid.UUID | None]


class EvidenceRow(Base):
    __tablename__ = "evidence"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID]
    agent_run_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID | None]
    payment_id: Mapped[uuid.UUID | None]
    refund_id: Mapped[uuid.UUID | None]
    fee_id: Mapped[uuid.UUID | None]
    settlement_id: Mapped[uuid.UUID | None]
    bank_transaction_id: Mapped[uuid.UUID | None]
    authorization_id: Mapped[uuid.UUID | None]
    document_chunk_id: Mapped[uuid.UUID | None]
    calculation_id: Mapped[uuid.UUID | None]
    snapshot: Mapped[dict[str, object]]
    snapshot_sha256: Mapped[str]
    captured_at: Mapped[datetime]


class FindingRow(Base):
    __tablename__ = "findings"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID]
    agent_run_id: Mapped[uuid.UUID]
    hypothesis: Mapped[str]
    conclusion: Mapped[str]
    confidence: Mapped[Decimal]
    recorded_at: Mapped[datetime]


class FindingEvidenceRow(Base):
    __tablename__ = "finding_evidence"
    finding_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    agent_run_id: Mapped[uuid.UUID]
    evidence_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
