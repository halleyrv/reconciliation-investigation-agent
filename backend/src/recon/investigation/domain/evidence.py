"""What an investigation rests on: the evidence the agent saw, the deterministic calculations
it used, and the findings it reached. All three are insert-only records (data-model.md)."""

import hashlib
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from recon.investigation.domain.hypothesis import FindingDraft
from recon.shared_kernel.money import Money


class RecordKind(StrEnum):
    """What a piece of evidence points to: a source record, a policy chunk or a calculation."""

    ORDER = "order"
    PAYMENT = "payment"
    REFUND = "refund"
    FEE = "fee"
    SETTLEMENT = "settlement"
    BANK_TRANSACTION = "bank_transaction"
    AUTHORIZATION = "authorization"
    DOCUMENT_CHUNK = "document_chunk"
    CALCULATION = "calculation"


# the source records that carry an amount, so a calculation may take them as input
AMOUNT_KINDS = frozenset(
    {
        RecordKind.ORDER,
        RecordKind.PAYMENT,
        RecordKind.REFUND,
        RecordKind.FEE,
        RecordKind.SETTLEMENT,
        RecordKind.BANK_TRANSACTION,
    }
)


@dataclass(frozen=True, slots=True)
class Reference:
    kind: RecordKind
    id: uuid.UUID


def snapshot_sha256(snapshot: Mapping[str, object]) -> str:
    """SHA-256 of the snapshot's canonical JSON: sorted keys, no spaces, UTF-8."""
    try:
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except TypeError as error:
        raise ValueError(f"an evidence snapshot must be plain JSON: {error}") from error
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Evidence:
    id: uuid.UUID
    case_id: uuid.UUID
    agent_run_id: uuid.UUID
    target: Reference
    snapshot: Mapping[str, object]  # the target exactly as the agent saw it (register R5)
    captured_at: datetime
    snapshot_sha256: str = field(init=False)

    def __post_init__(self) -> None:
        if not self.snapshot:
            raise ValueError("an evidence snapshot must not be empty")
        object.__setattr__(self, "snapshot_sha256", snapshot_sha256(self.snapshot))


@dataclass(frozen=True, slots=True)
class Calculation:
    """A deterministic result over source records (S6). The LLM never produces one."""

    id: uuid.UUID
    case_id: uuid.UUID
    formula_code: str
    result: Money
    inputs: tuple[Reference, ...]  # in the order the formula reads them
    computed_at: datetime

    def __post_init__(self) -> None:
        if not self.formula_code.strip():
            raise ValueError("a calculation's formula_code must not be blank")
        if not self.inputs:
            raise ValueError("a calculation has at least one input record")
        if any(i.kind not in AMOUNT_KINDS for i in self.inputs):
            raise ValueError("a calculation's input must be a source record with an amount")


@dataclass(frozen=True, slots=True)
class Finding:
    """A verified finding draft, recorded for its run. The draft holds its invariants: text,
    confidence and at least one cited evidence ID (S5)."""

    id: uuid.UUID
    case_id: uuid.UUID
    agent_run_id: uuid.UUID
    draft: FindingDraft
    recorded_at: datetime
