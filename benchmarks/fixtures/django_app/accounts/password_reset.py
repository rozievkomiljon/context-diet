"""Password reset workflow for benchmark Django fixture."""

from .models import UserAccount
from .tokens import verify_reset_token


def request_password_reset(email: str) -> bool:
    """Create a reset token for an active user."""
    user = UserAccount.objects.filter(email=email, is_active=True).first()
    if user is None:
        return False
    return True


def confirm_password_reset(email: str, token: str, new_hash: str) -> bool:
    """Validate reset token and update user password."""
    user = UserAccount.objects.filter(email=email).first()
    if user is None or not verify_reset_token(user.reset_token_digest, token):
        return False
    user.mark_password_updated(new_hash)
    return True
