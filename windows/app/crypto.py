# -*- coding: utf-8 -*-
"""
Application-layer AES-256-GCM encryption for HarmonyRelay LAN transport.
Supports:
- JSON payload encryption/decryption (OTP, SuperHub text, Hub sync listings)
- Streaming chunked binary file encryption/decryption (HRENC1 framing, 1 MB chunks, zero full-file RAM)
Mirrored 1:1 on HarmonyOS via @kit.CryptoArchitectureKit (AES256|GCM|NoPadding).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ENC_HEADER_NAME = "X-Relay-Enc"
ENC_ALG_VALUE = "aes-256-gcm"
KEY_MODE_HEADER = "X-Relay-Key-Mode"  # "e2ee" (QR 256-bit key) | "token" (derived fallback)

STREAM_MAGIC = b"HRENC1"
STREAM_HEADER_LEN = 6 + 12 + 4  # magic (6) + base_iv (12) + chunk_size (4)
DEFAULT_FILE_CHUNK_SIZE = 1024 * 1024  # 1 MB
GCM_TAG_LEN = 16


class CryptoError(ValueError):
    """Raised when decryption, authentication tag verification, or framing fails."""


def generate_e2ee_key() -> str:
    """Generate a 256-bit random key encoded as padding-free base64url (43 chars)."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode("ascii").rstrip("=")


def decode_e2ee_key(encoded: str) -> bytes:
    """Decode base64/base64url encoded 256-bit key."""
    clean = (encoded or "").strip()
    if not clean:
        raise CryptoError("Empty E2EE key")
    pad = "=" * ((4 - len(clean) % 4) % 4)
    try:
        raw = base64.urlsafe_b64decode(clean + pad)
    except Exception as e:
        raise CryptoError(f"Invalid E2EE key encoding: {e}") from e
    if len(raw) != 32:
        raise CryptoError(f"Expected 32-byte key, got {len(raw)} bytes")
    return raw


def derive_token_key(token: str) -> bytes:
    """Derive a deterministic 256-bit AES key from the relay token for manual-pairing fallback."""
    clean = (token or "").strip()
    if not clean:
        raise CryptoError("Empty token for key derivation")
    return hashlib.sha256(f"hr-e2ee-v1:{clean}".encode("utf-8")).digest()


def compute_key_fingerprint(encoded_key: str) -> str:
    """One-way 12-hex SHA-256 fingerprint of e2ee_key for mismatch detection in /api/ping (never leaks key)."""
    clean = (encoded_key or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(f"hr-kfp:{clean}".encode("utf-8")).hexdigest()[:12]


def _b64_encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _b64_decode(text: str) -> bytes:
    clean = (text or "").strip()
    pad = "=" * ((4 - len(clean) % 4) % 4)
    return base64.b64decode(clean + pad)


def encrypt_json(obj: Any, key: bytes) -> dict:
    """Encrypt any JSON-serializable object into a v1 AES-256-GCM envelope."""
    iv = os.urandom(12)
    plaintext = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(key).encrypt(iv, plaintext, b"HRJSON1")
    return {
        "v": 1,
        "alg": "AES-256-GCM",
        "iv": _b64_encode(iv),
        "ct": _b64_encode(ct),
    }


def decrypt_json(envelope: dict, key: bytes) -> Any:
    """Decrypt and authenticate a v1 AES-256-GCM JSON envelope."""
    if not isinstance(envelope, dict) or envelope.get("v") != 1:
        raise CryptoError("Unsupported encrypted envelope version")
    try:
        iv = _b64_decode(str(envelope.get("iv") or ""))
        ct = _b64_decode(str(envelope.get("ct") or ""))
        if len(iv) != 12 or len(ct) < GCM_TAG_LEN:
            raise CryptoError("Invalid IV or ciphertext length")
        plaintext = AESGCM(key).decrypt(iv, ct, b"HRJSON1")
        return json.loads(plaintext.decode("utf-8"))
    except InvalidTag as e:
        raise CryptoError("AES-GCM authentication failed (wrong key or tampered payload)") from e
    except CryptoError:
        raise
    except Exception as e:
        raise CryptoError(f"Failed to decrypt JSON payload: {e}") from e


def chunk_nonce(base_iv: bytes, chunk_index: int) -> bytes:
    """Derive unique 12-byte nonce for chunk_index by XORing last 4 bytes of base_iv."""
    tail = int.from_bytes(base_iv[8:12], "big") ^ (chunk_index & 0xFFFFFFFF)
    return base_iv[:8] + tail.to_bytes(4, "big")


def chunk_aad(chunk_index: int) -> bytes:
    return STREAM_MAGIC + struct.pack(">I", chunk_index)


def encrypt_file_chunks(file_path: Path, key: bytes, chunk_size: int = DEFAULT_FILE_CHUNK_SIZE) -> Iterator[bytes]:
    """Stream-encrypt a file on disk into HRENC1 framed AES-256-GCM chunks."""
    base_iv = os.urandom(12)
    aes = AESGCM(key)
    yield STREAM_MAGIC + base_iv + struct.pack(">I", chunk_size)

    idx = 0
    with file_path.open("rb") as f:
        while True:
            plain = f.read(chunk_size)
            if not plain:
                break
            ct = aes.encrypt(chunk_nonce(base_iv, idx), plain, chunk_aad(idx))
            yield struct.pack(">I", len(ct)) + ct
            idx += 1

    # Zero-length EOF sentinel frame prevents silent truncation attacks
    yield struct.pack(">I", 0)


async def decrypt_upload_stream_to_file(
    read_chunk_coro,
    dest_path: Path,
    key: bytes,
    max_plain_bytes: int,
) -> int:
    """
    Incrementally decrypt an HRENC1 framed upload stream directly to dest_path on disk.
    Returns total plaintext bytes written. Raises CryptoError on tamper/truncation,
    or ValueError("FILE_TOO_LARGE") if plaintext exceeds max_plain_bytes.
    """
    buf = bytearray()
    eof_reached = False

    async def fill_to(n: int) -> bool:
        nonlocal eof_reached
        while len(buf) < n and not eof_reached:
            piece = await read_chunk_coro(DEFAULT_FILE_CHUNK_SIZE)
            if not piece:
                eof_reached = True
                break
            buf.extend(piece)
        return len(buf) >= n

    if not await fill_to(STREAM_HEADER_LEN):
        raise CryptoError("Truncated encrypted file header")
    header = bytes(buf[:STREAM_HEADER_LEN])
    del buf[:STREAM_HEADER_LEN]

    if header[:6] != STREAM_MAGIC:
        raise CryptoError("Invalid encrypted stream magic")
    base_iv = header[6:18]
    declared_chunk = struct.unpack(">I", header[18:22])[0]
    if declared_chunk == 0 or declared_chunk > 8 * 1024 * 1024:
        raise CryptoError(f"Unsupported chunk size: {declared_chunk}")

    aes = AESGCM(key)
    idx = 0
    total_plain = 0

    with dest_path.open("wb") as out:
        while True:
            if not await fill_to(4):
                raise CryptoError("Truncated encrypted frame length (missing EOF sentinel)")
            frame_len = struct.unpack(">I", buf[:4])[0]
            del buf[:4]
            if frame_len == 0:
                break
            if frame_len < GCM_TAG_LEN or frame_len > declared_chunk + GCM_TAG_LEN:
                raise CryptoError(f"Invalid encrypted frame length: {frame_len}")
            if not await fill_to(frame_len):
                raise CryptoError("Truncated encrypted frame body")
            ct = bytes(buf[:frame_len])
            del buf[:frame_len]
            try:
                plain = aes.decrypt(chunk_nonce(base_iv, idx), ct, chunk_aad(idx))
            except InvalidTag as e:
                raise CryptoError(f"Encrypted chunk #{idx} authentication failed") from e
            total_plain += len(plain)
            if total_plain > max_plain_bytes:
                raise ValueError("FILE_TOO_LARGE")
            out.write(plain)
            idx += 1

    return total_plain
