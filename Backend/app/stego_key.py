
import base64
import secrets

from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def generate_stego_key() -> str:
    """
    Generate a cryptographically secure 256-bit Stego Key.
    """
    raw_key = secrets.token_bytes(32)
    return base64.urlsafe_b64encode(raw_key).decode("ascii").rstrip("=")


def derive_stego_key(stego_key: str, salt: bytes) -> bytes:
    """
    Derive an AES-256 key from the user's Stego Key.
    """
    try:
        raw_key = base64.urlsafe_b64decode(
            stego_key + "=" * (-len(stego_key) % 4)
        )
    except Exception as exc:
        raise ValueError("Invalid Stego Key format") from exc

    if len(raw_key) != 32:
        raise ValueError("Invalid Stego Key length")

    kdf = Scrypt(
        salt=salt,
        length=32,
        n=2**14,
        r=8,
        p=1,
    )

    return kdf.derive(raw_key)
