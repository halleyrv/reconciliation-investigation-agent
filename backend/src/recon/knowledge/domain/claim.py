"""Claim: one statement of an investigation, typed by how it is known (S5).

A retrieved fact or a policy interpretation is policy-based, so it cites the chunks it rests
on. A hypothesis and an unknown rest on no retrieved text and need no source. Retrieval does
not make a claim true (S7): its citations are checked by ``VerifyEvidence``."""

from dataclasses import dataclass
from enum import StrEnum


class InvalidClaim(ValueError):
    pass


class ClaimKind(StrEnum):
    RETRIEVED_FACT = "retrieved_fact"
    POLICY_INTERPRETATION = "policy_interpretation"
    HYPOTHESIS = "hypothesis"
    UNKNOWN = "unknown"


POLICY_BASED = frozenset({ClaimKind.RETRIEVED_FACT, ClaimKind.POLICY_INTERPRETATION})


@dataclass(frozen=True, slots=True)
class Citation:
    """A source reference: the exact text quoted from one chunk of one document version."""

    document_key: str
    version: int
    ordinal: int
    quote: str

    def __post_init__(self) -> None:
        if not self.document_key.strip():
            raise InvalidClaim("a citation names a document key")
        if self.version < 1:
            raise InvalidClaim("a cited version starts at 1")
        if self.ordinal < 0:
            raise InvalidClaim("a cited chunk ordinal is not negative")
        if not self.quote.strip():
            raise InvalidClaim("a citation quotes some text")


@dataclass(frozen=True, slots=True)
class Claim:
    kind: ClaimKind
    statement: str
    citations: tuple[Citation, ...]

    def __post_init__(self) -> None:
        if not self.statement.strip():
            raise InvalidClaim("a claim has a statement")
        if self.kind in POLICY_BASED and not self.citations:
            raise InvalidClaim(f"a {self.kind} cites at least one source")
