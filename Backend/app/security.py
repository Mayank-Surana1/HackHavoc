import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from jose import JWTError, jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from .config import settings

password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    type=Type.ID,
)
ALGORITHM = "HS256"
DUMMY_PASSWORD_HASH = password_hasher.hash("not-a-real-account-password")


def hash_password(password: str) -> str:
    if len(password) < 12 or len(password) > 128:
        raise ValueError("Password must be between 12 and 128 characters")
    return password_hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hasher.verify(hashed, password)
    except VerificationError:
        return False


def create_token(user_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": user_id,
        "role": role,
        "iss": settings.jwt_issuer,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[ALGORITHM],
        issuer=settings.jwt_issuer,
        options={"require_sub": True, "require_exp": True, "require_iat": True},
    )


def _master_key() -> bytes:
    value = settings.app_encryption_key
    key = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if len(key) != 32:
        raise ValueError("APP_ENCRYPTION_KEY must decode to exactly 32 bytes")
    return key


def _distribution_key() -> bytes:
    value = settings.distribution_encryption_key
    key = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    if len(key) != 32:
        raise ValueError("DISTRIBUTION_ENCRYPTION_KEY must decode to exactly 32 bytes")

    return key


def encrypt_distribution_payload(payload: dict[str, object]) -> str:
    nonce = os.urandom(12)

    plaintext = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    encrypted = AESGCM(_distribution_key()).encrypt(
        nonce,
        plaintext,
        b"ghost-paper-distribution-v1",
    )

    return "v1:" + base64.urlsafe_b64encode(
        nonce + encrypted
    ).decode("ascii")


def decrypt_distribution_payload(stored: str) -> dict[str, object]:
    if not stored.startswith("v1:"):
        raise ValueError("Unsupported distribution payload version")

    packed = base64.urlsafe_b64decode(stored[3:])

    plaintext = AESGCM(_distribution_key()).decrypt(
        packed[:12],
        packed[12:],
        b"ghost-paper-distribution-v1",
    )

    payload = json.loads(plaintext.decode("utf-8"))

    if not isinstance(payload, dict):
        raise ValueError("Invalid distribution payload")

    return payload


def encrypt_mfa_secret(secret: str) -> str:
    nonce = os.urandom(12)
    encrypted = AESGCM(_master_key()).encrypt(
        nonce,
        secret.encode("utf-8"),
        b"ghost-paper-totp-v1",
    )
    return "v1:" + base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def decrypt_mfa_secret(stored: str) -> str:
    # Read legacy plaintext values from earlier local prototypes; new values are encrypted.
    if not stored.startswith("v1:"):
        return stored
    packed = base64.urlsafe_b64decode(stored[3:])
    secret = AESGCM(_master_key()).decrypt(
        packed[:12],
        packed[12:],
        b"ghost-paper-totp-v1",
    )
    return secret.decode("utf-8")


def encrypt_paper(content: str) -> tuple[str, str, str]:
    dek = AESGCM.generate_key(bit_length=256)
    nonce, wrap_nonce = os.urandom(12), os.urandom(12)
    ciphertext = AESGCM(dek).encrypt(nonce, content.encode(), None)
    wrapped = AESGCM(_master_key()).encrypt(wrap_nonce, dek, b"ghost-paper-dek-v1")
    return (base64.urlsafe_b64encode(nonce + ciphertext).decode(),
            base64.urlsafe_b64encode(wrap_nonce + wrapped).decode(),
            hashlib.sha256(content.encode()).hexdigest())


def decrypt_paper(ciphertext: str, wrapped_dek: str) -> str:
    packed = base64.urlsafe_b64decode(wrapped_dek)
    dek = AESGCM(_master_key()).decrypt(packed[:12], packed[12:], b"ghost-paper-dek-v1")
    data = base64.urlsafe_b64decode(ciphertext)
    return AESGCM(dek).decrypt(data[:12], data[12:], None).decode()
