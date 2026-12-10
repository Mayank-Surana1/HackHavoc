import hashlib
import hmac
import secrets

from app.config import settings


def generate_access_code() -> str:
    """Generate a cryptographically secure 8-digit code."""
    return f"{secrets.randbelow(100_000_000):08d}"


def hash_access_code(code: str, paper_id: str, centre_id: str) -> str:
    """Create a keyed hash bound to a specific paper and centre."""

    message = f"{paper_id}:{centre_id}:{code}"

    return hmac.new(
        settings.access_code_pepper.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_access_code(
    submitted_code: str, stored_hash: str, paper_id: str, centre_id: str
) -> bool:
    """Verify a submitted code using constant-time comparison."""

    calculated_hash = hash_access_code(submitted_code, paper_id, centre_id)

    return hmac.compare_digest(calculated_hash, stored_hash)
