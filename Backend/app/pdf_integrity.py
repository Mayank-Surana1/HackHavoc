
import hashlib
import hmac
from pathlib import Path


def calculate_sha256(pdf_bytes: bytes) -> str:
    """
    Generate SHA-256 fingerprint of PDF bytes.
    """
    if not isinstance(pdf_bytes, bytes):
        raise TypeError("PDF content must be bytes")

    return hashlib.sha256(pdf_bytes).hexdigest()


def verify_pdf_integrity(
    pdf_bytes: bytes,
    expected_hash: str,
) -> bool:
    """
    Verify whether PDF bytes match the original SHA-256 fingerprint.
    """

    if not expected_hash:
        raise ValueError("Expected SHA-256 hash is required")

    actual_hash = calculate_sha256(pdf_bytes)

    return hmac.compare_digest(
        actual_hash.lower(),
        expected_hash.lower(),
    )


def save_integrity_hash(
    pdf_bytes: bytes,
    hash_file: str,
) -> str:
    """
    Save the original PDF fingerprint separately.
    """

    fingerprint = calculate_sha256(pdf_bytes)

    Path(hash_file).write_text(
        fingerprint,
        encoding="utf-8",
    )

    return fingerprint


def verify_saved_integrity(
    pdf_bytes: bytes,
    hash_file: str,
) -> bool:
    """
    Verify PDF against a previously saved fingerprint.
    """

    path = Path(hash_file)

    if not path.exists():
        raise FileNotFoundError("Integrity hash file not found")

    expected_hash = path.read_text(
        encoding="utf-8"
    ).strip()

    return verify_pdf_integrity(
        pdf_bytes,
        expected_hash,
    )
