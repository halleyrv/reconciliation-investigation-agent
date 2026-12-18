"""The financial impact of a discrepancy, computed in Python and never by the LLM (S6)."""

from recon.shared_kernel.money import Money

IMPACT_FORMULA = "discrepancy_delta_v1"


def discrepancy_impact(expected: Money, actual: Money) -> Money:
    """``actual - expected`` in integer minor units: negative when less arrived than expected."""
    if expected.currency != actual.currency:
        raise ValueError(f"amounts in two currencies: {expected.currency}, {actual.currency}")
    return Money(actual.amount_minor - expected.amount_minor, expected.currency)
