import pytest

from recon.knowledge.domain.claim import Citation, Claim, ClaimKind, InvalidClaim

CITATION = Citation(document_key="refund_limits", version=1, ordinal=0, quote="5 calendar days")


@pytest.mark.parametrize("kind", [ClaimKind.RETRIEVED_FACT, ClaimKind.POLICY_INTERPRETATION])
def test_a_policy_based_claim_cites_at_least_one_source(kind: ClaimKind) -> None:
    with pytest.raises(InvalidClaim, match="cites at least one source"):
        Claim(kind=kind, statement="Refunds are allowed for 5 days.", citations=())

    claim = Claim(kind=kind, statement="Refunds are allowed for 5 days.", citations=(CITATION,))
    assert claim.citations == (CITATION,)


@pytest.mark.parametrize("kind", [ClaimKind.HYPOTHESIS, ClaimKind.UNKNOWN])
def test_a_hypothesis_or_an_unknown_needs_no_source(kind: ClaimKind) -> None:
    claim = Claim(kind=kind, statement="The refund limit for disputes.", citations=())

    assert claim.citations == ()


def test_a_claim_states_something() -> None:
    with pytest.raises(InvalidClaim, match="statement"):
        Claim(kind=ClaimKind.HYPOTHESIS, statement=" ", citations=())


@pytest.mark.parametrize(
    ("version", "ordinal", "quote", "message"),
    [(0, 0, "x", "version"), (1, -1, "x", "ordinal"), (1, 0, " ", "quote")],
)
def test_a_citation_names_a_version_a_chunk_and_a_quote(
    version: int, ordinal: int, quote: str, message: str
) -> None:
    with pytest.raises(InvalidClaim, match=message):
        Citation(document_key="refund_limits", version=version, ordinal=ordinal, quote=quote)
