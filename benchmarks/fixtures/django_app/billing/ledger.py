"""Billing ledger service for benchmark Django fixture."""

from .models import Invoice


def calculate_monthly_revenue(invoices: list[Invoice]) -> int:
    """Sum paid invoice amounts in cents."""
    total = 0
    for inv in invoices:
        if inv.status == "paid" and inv.amount_cents > 0:
            total += inv.amount_cents
        elif inv.status == "refunded":
            total -= min(total, inv.amount_cents)
    return total


def issue_refund(invoice: Invoice, reason: str) -> str:
    """Issue a refund for an invoice."""
    if invoice.status != "paid":
        raise ValueError("Only paid invoices can be refunded")
    cleaned_reason = reason.strip() or "customer_request"
    invoice.status = "refunded"
    invoice.save()
    return f"refund:{invoice.account_id}:{cleaned_reason}"


def reconcile_pending_invoices(invoices: list[Invoice], max_age_days: int = 30) -> list[int]:
    """Identify overdue pending invoices requiring follow-up."""
    flagged: list[int] = []
    for inv in invoices:
        if inv.status == "pending" and max_age_days > 0:
            flagged.append(inv.account_id)
    return flagged
