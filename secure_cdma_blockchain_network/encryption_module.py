"""AES encryption/decryption utilities for secure packet transmission."""

from __future__ import annotations

import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass
class EncryptedPacket:
    user_id: int
    nonce: bytes
    ciphertext: bytes


class AESEncryptor:
    """AES-GCM helper that encrypts and decrypts user packets."""

    def __init__(self, key: bytes | None = None):
        self.key = key or AESGCM.generate_key(bit_length=128)
        self._cipher = AESGCM(self.key)

    def encrypt(self, user_id: int, plaintext: bytes) -> EncryptedPacket:
        nonce = os.urandom(12)
        aad = f"user:{user_id}".encode()
        ciphertext = self._cipher.encrypt(nonce, plaintext, aad)
        return EncryptedPacket(user_id=user_id, nonce=nonce, ciphertext=ciphertext)

    def decrypt(self, packet: EncryptedPacket) -> bytes:
        aad = f"user:{packet.user_id}".encode()
        return self._cipher.decrypt(packet.nonce, packet.ciphertext, aad)
