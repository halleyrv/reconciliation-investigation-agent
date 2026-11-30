"""Explicit evidence verification (S7): each citation of a claim is checked against the stored
text of the version it cites. The check is exact and deterministic; no model takes part."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from recon.knowledge.application.ports import DocumentRepository
from recon.knowledge.domain.claim import Citation, Claim


class CitationOutcome(StrEnum):
    VERIFIED = "verified"
    DOCUMENT_VERSION_NOT_FOUND = "document_version_not_found"
    CHUNK_NOT_FOUND = "chunk_not_found"
    QUOTE_NOT_IN_CHUNK = "quote_not_in_chunk"  # exact substring: case and spacing count


@dataclass(frozen=True, slots=True)
class CitationCheck:
    citation: Citation
    outcome: CitationOutcome


@dataclass(frozen=True, slots=True)
class ClaimVerification:
    claim: Claim
    checks: tuple[CitationCheck, ...]  # one per citation, in citation order

    @property
    def evidence_holds(self) -> bool:
        """Every citation is verified; true for a claim that cites nothing."""
        return all(c.outcome is CitationOutcome.VERIFIED for c in self.checks)


class VerifyEvidence:
    def __init__(self, documents: DocumentRepository) -> None:
        self._documents = documents

    def verify(self, claims: Iterable[Claim]) -> list[ClaimVerification]:
        """One result per claim, in the order given."""
        return [
            ClaimVerification(
                claim, tuple(CitationCheck(c, self._check(c)) for c in claim.citations)
            )
            for claim in claims
        ]

    def _check(self, citation: Citation) -> CitationOutcome:
        document = self._documents.get(citation.document_key, citation.version)
        if document is None:
            return CitationOutcome.DOCUMENT_VERSION_NOT_FOUND
        if citation.ordinal >= len(document.chunks):
            return CitationOutcome.CHUNK_NOT_FOUND
        if citation.quote not in document.chunks[citation.ordinal].content:
            return CitationOutcome.QUOTE_NOT_IN_CHUNK
        return CitationOutcome.VERIFIED
