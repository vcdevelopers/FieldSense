"""Centralized password hashing, verification, fingerprinting, and legacy migration helpers."""

from __future__ import annotations

import hashlib
import hmac

from django.conf import settings
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.utils.crypto import constant_time_compare

# Prefixes that indicate an encoded password format; if identify_hasher rejects them,
# they are malformed hashes and must NEVER be treated as valid plaintext.
_ENCODED_HASH_PREFIXES = (
    "pbkdf2_sha256$",
    "pbkdf2_sha1$",
    "argon2$",
    "bcrypt$",
    "bcrypt_sha256$",
    "scrypt$",
    "sha1$",
    "md5$",
)


def is_unusable_password(stored_password: str | None) -> bool:
    """Return True if stored_password is a Django unusable-password marker ('!' prefix)."""
    return bool(stored_password and isinstance(stored_password, str) and stored_password.startswith("!"))


def is_password_hashed(stored_password: str | None) -> bool:
    """Return True if stored_password is a valid, decodable Django-encoded password hash."""
    if not stored_password or not isinstance(stored_password, str):
        return False
    if is_unusable_password(stored_password):
        return False
    try:
        hasher = identify_hasher(stored_password)
        hasher.decode(stored_password)
        return True
    except (ValueError, TypeError):
        return False


def is_malformed_encoded_password(stored_password: str | None) -> bool:
    """Return True if stored_password looks like a corrupted/malformed hash."""
    if not stored_password or not isinstance(stored_password, str):
        return False
    if is_unusable_password(stored_password) or is_password_hashed(stored_password):
        return False
    lowered = stored_password.lower()
    if lowered.startswith(_ENCODED_HASH_PREFIXES):
        return True
    parts = stored_password.split("$")
    if len(parts) >= 3 and parts[0].isalpha():
        return True
    return False


def hash_raw_password(raw_password: str) -> str:
    """Unconditionally hash a raw user-supplied password.

    Public creation/update endpoints must always use this so raw strings that
    resemble hash prefixes are never trusted or stored verbatim.
    """
    if not raw_password or not isinstance(raw_password, str):
        raise ValueError("Password must be a non-empty string.")
    return make_password(raw_password)


def ensure_password_hashed(stored_or_raw: str) -> str:
    """Idempotently hash a credential for internal sync or legacy migration only."""
    if not stored_or_raw or not isinstance(stored_or_raw, str):
        raise ValueError("Password must be a non-empty string.")
    if is_password_hashed(stored_or_raw):
        return stored_or_raw
    return make_password(stored_or_raw)


def hash_password(raw_password: str) -> str:
    """Backward-compatible alias for hash_raw_password."""
    return hash_raw_password(raw_password)


def compute_password_fingerprint(stored_password: str | None) -> str:
    """Compute a non-reversible HMAC digest of the stored credential for session revocation."""
    secret = (getattr(settings, "SECRET_KEY", "") or "fieldsense").encode("utf-8")
    msg = (stored_password or "").encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()[:24]


def verify_password(raw_password: str | None, stored_password: str | None) -> tuple[bool, bool]:
    """Verify raw_password against stored_password.

    Returns (is_valid, needs_upgrade).
    - Unusable ('!') and malformed encoded passwords always return (False, False).
    - Valid Django hash: uses check_password.
    - Legacy plaintext: uses constant_time_compare and sets needs_upgrade=True.
    """
    if not raw_password or not stored_password:
        return False, False
    if not isinstance(raw_password, str) or not isinstance(stored_password, str):
        return False, False

    if is_unusable_password(stored_password):
        return False, False

    if is_password_hashed(stored_password):
        try:
            return check_password(raw_password, stored_password), False
        except (ValueError, TypeError):
            return False, False

    if is_malformed_encoded_password(stored_password):
        return False, False

    if constant_time_compare(raw_password, stored_password):
        return True, True

    return False, False
