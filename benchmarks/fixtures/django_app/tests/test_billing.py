"""Tests for billing ledger."""

from billing.ledger import calculate_monthly_revenue


def test_revenue() -> None:
    assert calculate_monthly_revenue([]) == 0
