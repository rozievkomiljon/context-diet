"""Account models for benchmark Django fixture."""

from django.db import models


class UserAccount(models.Model):
    """Registered user account."""

    email = models.EmailField(unique=True)
    password_hash = models.CharField(max_length=256)
    is_active = models.BooleanField(default=True)
    reset_token_digest = models.CharField(max_length=128, blank=True)

    def mark_password_updated(self, new_hash: str) -> None:
        """Persist updated password hash and clear reset token."""
        self.password_hash = new_hash
        self.reset_token_digest = ""
        self.save()
