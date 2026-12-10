
import json
import os
import struct

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .stego_key import derive_stego_key


MAGIC = b"GHOSTPAPER_STEGO_V1"
SALT_SIZE = 16
NONCE_SIZE = 12
HEADER_SIZE = len(MAGIC) + SALT_SIZE + NONCE_SIZE
MAX_PAYLOAD_SIZE = 10 * 1024 * 1024


def embed_payload(
    pdf_bytes: bytes,
    payload: dict,
    stego_key: str,
) -> bytes:
    """
    Encrypt and embed a JSON payload into trailing PDF data.
    """

    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file")

    if not pdf_bytes.rstrip().endswith(b"%%EOF"):
        raise ValueError("PDF does not have a valid EOF marker")

    if MAGIC in pdf_bytes:
        raise ValueError("PDF already contains a GHOST PAPER payload")

    payload_bytes = json.dumps(
        payload,
        separators=(",", ":"),
    ).encode("utf-8")

    if len(payload_bytes) > MAX_PAYLOAD_SIZE:
        raise ValueError("Payload exceeds maximum allowed size")

    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)

    encryption_key = derive_stego_key(stego_key, salt)

    encrypted_payload = AESGCM(encryption_key).encrypt(
        nonce,
        payload_bytes,
        MAGIC,
    )

    container = (
        MAGIC
        + salt
        + nonce
        + struct.pack(">I", len(encrypted_payload))
        + encrypted_payload
    )

    return pdf_bytes + b"\n" + container


def extract_payload(
    pdf_bytes: bytes,
    stego_key: str,
) -> dict:
    """
    Locate, decrypt and recover the hidden JSON payload.
    """

    position = pdf_bytes.rfind(MAGIC)

    if position == -1:
        raise ValueError("No GHOST PAPER payload found")

    header_end = position + HEADER_SIZE

    if len(pdf_bytes) < header_end + 4:
        raise ValueError("Incomplete hidden payload")

    salt = pdf_bytes[position + len(MAGIC):position + len(MAGIC) + SALT_SIZE]

    nonce_start = position + len(MAGIC) + SALT_SIZE
    nonce = pdf_bytes[nonce_start:nonce_start + NONCE_SIZE]

    length_start = header_end
    payload_length = struct.unpack(
        ">I",
        pdf_bytes[length_start:length_start + 4],
    )[0]

    if payload_length > MAX_PAYLOAD_SIZE + 16:
        raise ValueError("Invalid hidden payload size")

    payload_start = length_start + 4
    payload_end = payload_start + payload_length

    if len(pdf_bytes) < payload_end:
        raise ValueError("Truncated hidden payload")

    encrypted_payload = pdf_bytes[payload_start:payload_end]

    encryption_key = derive_stego_key(stego_key, salt)

    try:
        decrypted = AESGCM(encryption_key).decrypt(
            nonce,
            encrypted_payload,
            MAGIC,
        )
    except Exception as exc:
        raise ValueError(
            "Incorrect Stego Key or modified hidden payload"
        ) from exc

    try:
        return json.loads(decrypted.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid hidden payload format") from exc
