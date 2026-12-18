"""The rules of the investigation tools that need no database: argument validation and the
deterministic impact. The tools themselves run against PostgreSQL (test_tools_postgres.py)."""

import pytest

from recon.investigation.application.tools import (
    MAX_REFS,
    InvalidToolArguments,
    PolicySearch,
    RecordSearch,
)
from recon.investigation.domain.impact import discrepancy_impact
from recon.knowledge.api import RERANK_DEPTH
from recon.shared_kernel.money import Money


def test_the_impact_is_actual_minus_expected_in_minor_units_and_repeats_exactly() -> None:
    expected, actual = Money(48323, "USD"), Money(48000, "USD")

    assert discrepancy_impact(expected, actual) == Money(-323, "USD")
    assert discrepancy_impact(expected, actual) == discrepancy_impact(expected, actual)
    assert discrepancy_impact(actual, expected) == Money(323, "USD")


def test_the_impact_of_amounts_in_two_currencies_is_refused() -> None:
    with pytest.raises(ValueError, match="currencies"):
        discrepancy_impact(Money(100, "USD"), Money(100, "EUR"))


@pytest.mark.parametrize(
    "refs",
    [
        frozenset(),
        frozenset({"PAY-000001", " "}),
        frozenset({f"PAY-{n:06}" for n in range(MAX_REFS + 1)}),
        frozenset({1}),
        ["PAY-000001"],
    ],
    ids=["none", "blank", "too many", "not text", "not a set"],
)
def test_a_record_search_with_invalid_references_is_rejected(refs: object) -> None:
    with pytest.raises(InvalidToolArguments):
        RecordSearch(refs)  # type: ignore[arg-type]


def test_a_record_search_keeps_its_references_trimmed() -> None:
    assert RecordSearch(frozenset({" PAY-000001 "})).refs == frozenset({"PAY-000001"})


@pytest.mark.parametrize(
    ("query", "limit"),
    [("", 5), ("   ", 5), ("refund window", 0), ("refund window", RERANK_DEPTH + 1), (3, 5)],
    ids=["empty", "blank", "zero", "above the rerank depth", "not text"],
)
def test_a_policy_search_with_invalid_arguments_is_rejected(query: object, limit: int) -> None:
    with pytest.raises(InvalidToolArguments):
        PolicySearch(query, limit)  # type: ignore[arg-type]
