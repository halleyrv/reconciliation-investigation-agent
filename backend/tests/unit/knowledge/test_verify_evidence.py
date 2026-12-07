import uuid
from datetime import date

from recon.knowledge.adapters.outbound.in_memory import InMemoryDocumentRepository
from recon.knowledge.api import (
    Citation,
    CitationOutcome,
    Claim,
    ClaimKind,
    VerifyEvidence,
)
from recon.knowledge.domain.document import Document, DocumentKind

V1 = (
    "# Refund Limits\n\nRefund window: 5 calendar days.\n\n"
    "## Repeats\n\nA second refund of the same payment is not allowed.\n"
)
V2 = V1.replace("5 calendar days", "10 calendar days")


def _verifier() -> VerifyEvidence:
    repository = InMemoryDocumentRepository()
    v1 = Document.first(
        id=uuid.uuid4(),
        key="refund_limits",
        kind=DocumentKind.POLICY,
        content=V1,
        effective_from=date(2026, 10, 1),
    )
    v2 = v1.revise(id=uuid.uuid4(), content=V2, effective_from=date(2026, 11, 1))
    assert v2 is not None and [c.section for c in v1.chunks] == ["Refund Limits", "Repeats"]
    repository.add(v1, "hash", [(1.0,)] * len(v1.chunks))
    repository.add(v2, "hash", [(1.0,)] * len(v2.chunks))
    return VerifyEvidence(repository)


def _fact(*citations: Citation) -> Claim:
    return Claim(ClaimKind.RETRIEVED_FACT, "The refund window is 5 days.", citations)


def _cite(quote: str, version: int = 1, ordinal: int = 0, key: str = "refund_limits") -> Citation:
    return Citation(document_key=key, version=version, ordinal=ordinal, quote=quote)


def test_a_quote_found_in_the_cited_chunk_of_the_cited_version_is_verified() -> None:
    citation = _cite("Refund window: 5 calendar days.")

    [result] = _verifier().verify([_fact(citation)])

    assert result.claim == _fact(citation)
    assert [(c.citation, c.outcome) for c in result.checks] == [
        (citation, CitationOutcome.VERIFIED)
    ]
    assert result.citations_verified


def test_each_failed_citation_names_why_and_the_claim_does_not_hold() -> None:
    citations = (
        _cite("5 calendar days", key="dispute_handling"),  # no such document
        _cite("5 calendar days", version=3),  # no such version
        _cite("5 calendar days", ordinal=7),  # no such chunk
        _cite("5 calendar days", ordinal=2),  # one past the last chunk
        _cite("not allowed", ordinal=0),  # the text is in chunk 1, not the cited chunk 0
        _cite("5 calendar days", version=2),  # version 2 says 10 days
        _cite("refund window: 5 calendar days."),  # exact text only: the case differs
    )

    [result] = _verifier().verify([_fact(*citations)])

    assert [c.outcome for c in result.checks] == [
        CitationOutcome.DOCUMENT_VERSION_NOT_FOUND,
        CitationOutcome.DOCUMENT_VERSION_NOT_FOUND,
        CitationOutcome.CHUNK_NOT_FOUND,
        CitationOutcome.CHUNK_NOT_FOUND,
        CitationOutcome.QUOTE_NOT_IN_CHUNK,
        CitationOutcome.QUOTE_NOT_IN_CHUNK,
        CitationOutcome.QUOTE_NOT_IN_CHUNK,
    ]
    assert [c.citation for c in result.checks] == list(citations)
    assert not result.citations_verified


def test_one_failed_citation_is_enough_to_reject_the_evidence() -> None:
    [result] = _verifier().verify([_fact(_cite("5 calendar days"), _cite("30 days"))])

    assert [c.outcome for c in result.checks] == [
        CitationOutcome.VERIFIED,
        CitationOutcome.QUOTE_NOT_IN_CHUNK,
    ]
    assert not result.citations_verified


def test_claims_without_sources_are_returned_in_order_with_nothing_to_check() -> None:
    hypothesis = Claim(ClaimKind.HYPOTHESIS, "The gateway retried the refund.", ())
    unknown = Claim(ClaimKind.UNKNOWN, "Whether the customer was notified.", ())
    fact = _fact(_cite("10 calendar days", version=2))

    results = _verifier().verify([hypothesis, fact, unknown])

    assert [r.claim for r in results] == [hypothesis, fact, unknown]
    assert [r.checks for r in results][::2] == [(), ()]
    assert all(r.citations_verified for r in results)


def test_a_verified_citation_of_a_replaced_version_says_it_is_superseded() -> None:
    old = _cite("5 calendar days", version=1)
    current = _cite("10 calendar days", version=2)
    missing = _cite("5 calendar days", version=3)

    [result] = _verifier().verify([_fact(old, current, missing)])

    assert [(c.outcome, c.superseded) for c in result.checks] == [
        (CitationOutcome.VERIFIED, True),  # the quote is there, in a version that is not current
        (CitationOutcome.VERIFIED, False),
        (CitationOutcome.DOCUMENT_VERSION_NOT_FOUND, False),
    ]


def test_a_superseded_citation_still_counts_as_verified_provenance() -> None:
    [result] = _verifier().verify([_fact(_cite("5 calendar days", version=1))])

    assert result.citations_verified
