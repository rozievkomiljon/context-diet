"""Billing models for benchmark Django fixture."""

from django.db import models


class Invoice(models.Model):
    """Customer invoice record."""

    account_id = models.IntegerField()
    amount_cents = models.IntegerField()
    status = models.CharField(max_length=32, default="pending")

    def mark_paid(self) -> None:
        """Transition invoice status to paid."""
        self.status = "paid"
        self.save()
