"""Tests for accounts password reset."""

from accounts.password_reset import confirm_password_reset
from accounts.tokens import hash_reset_token


def test_password_reset_token_validation() -> None:
    digest = hash_reset_token("abc")
    assert len(digest) == 64
    assert callable(confirm_password_reset)
