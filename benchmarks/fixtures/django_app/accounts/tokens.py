"""Cryptographic token helpers for benchmark Django fixture."""

import hashlib
import hmac


def hash_reset_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a password reset token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_reset_token(stored_digest: str, candidate: str) -> bool:
    """Constant-time comparison for password reset token validation."""
    if not stored_digest:
        return False
    return hmac.compare_digest(stored_digest, hash_reset_token(candidate))
