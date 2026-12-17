"""Transaction signing and verification - a dashboard-layer addition.

Read this before trusting the "signature" column anywhere in the UI.

The research package does **not** sign transactions. ``Transaction`` in
``transaction_pool.py`` carries ``user_id``, ``encrypted_data_hash``,
``timestamp`` and ``integrity_ok`` and nothing else; the only cryptography in the
original codebase is AES-GCM confidentiality plus its authentication tag, and
SHA-256 for the transaction and block digests. There is no public-key signing,
no key registry, and no signature field on the wire.

So the signing here is genuinely performed by this module: real ECDSA (NIST
P-256) or RSA-2048 PSS keys, real signatures over the canonical transaction
bytes, real verification that fails when the payload is altered. It sits
*around* the core ``Transaction`` rather than inside it, and the UI labels it as
an added layer. It is a working demonstration of where signing would attach, not
a claim that the underlying prototype already does this.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils as asym_utils

from secure_cdma_blockchain_network.transaction_pool import Transaction

#: Signature schemes offered in the UI.
SCHEMES: tuple[str, ...] = ("ECDSA P-256", "RSA-2048 PSS")


def canonical_bytes(tx: Transaction) -> bytes:
    """Deterministic byte encoding of a transaction, used as the signing input.

    Keys are sorted so that the same transaction always produces the same bytes
    regardless of dict ordering.
    """
    return json.dumps(tx.to_dict(), sort_keys=True, separators=(",", ":")).encode()


@dataclass
class SignedTransaction:
    """A core :class:`Transaction` plus the signature material added here."""

    tx: Transaction
    scheme: str
    signature: bytes
    public_key_pem: bytes
    #: Set when the signed bytes were deliberately altered, for the tamper demo.
    tampered: bool = False

    @property
    def key_fingerprint(self) -> str:
        """Short SHA-256 fingerprint of the DER public key, for display."""
        digest = hashes.Hash(hashes.SHA256())
        digest.update(self.public_key_pem)
        return digest.finalize().hex()[:16]


class KeyRegistry:
    """Per-user key pairs, generated once and cached.

    RSA key generation is expensive, so keys are created lazily and only for the
    users actually asked about. Callers should hold a single registry for the
    lifetime of a session.
    """

    def __init__(self, scheme: str = "ECDSA P-256") -> None:
        if scheme not in SCHEMES:
            raise ValueError(f"Unknown signature scheme: {scheme!r}")
        self.scheme = scheme
        self._private: dict[int, object] = {}

    def private_key(self, user_id: int):
        """Return (creating if needed) the private key for ``user_id``."""
        if user_id not in self._private:
            if self.scheme == "ECDSA P-256":
                self._private[user_id] = ec.generate_private_key(ec.SECP256R1())
            else:
                self._private[user_id] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return self._private[user_id]

    def public_pem(self, user_id: int) -> bytes:
        """PEM-encoded public key for ``user_id``."""
        return self.private_key(user_id).public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )

    def sign(self, tx: Transaction) -> SignedTransaction:
        """Sign a transaction with its sender's key.

        Args:
            tx: The transaction to sign. ``tx.user_id`` selects the key.

        Returns:
            A :class:`SignedTransaction` carrying the signature and public key.
        """
        key = self.private_key(tx.user_id)
        message = canonical_bytes(tx)
        if self.scheme == "ECDSA P-256":
            signature = key.sign(message, ec.ECDSA(hashes.SHA256()))
        else:
            signature = key.sign(
                message,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH),
                hashes.SHA256(),
            )
        return SignedTransaction(
            tx=tx,
            scheme=self.scheme,
            signature=signature,
            public_key_pem=self.public_pem(tx.user_id),
        )


def verify(signed: SignedTransaction) -> bool:
    """Check a signature against the transaction's current contents.

    Loads the public key from the PEM stored on the record - so if the
    transaction body was mutated after signing, this returns False.

    Args:
        signed: The record to verify.

    Returns:
        True when the signature is valid for the current transaction bytes.
    """
    public_key = serialization.load_pem_public_key(signed.public_key_pem)
    message = canonical_bytes(signed.tx)
    try:
        if signed.scheme == "ECDSA P-256":
            public_key.verify(signed.signature, message, ec.ECDSA(hashes.SHA256()))
        else:
            public_key.verify(
                signed.signature,
                message,
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH),
                hashes.SHA256(),
            )
        return True
    except InvalidSignature:
        return False


def tamper(signed: SignedTransaction) -> SignedTransaction:
    """Flip one field of a signed transaction without re-signing it.

    Used by the UI to show verification failing on a modified record. The
    signature bytes are left untouched, which is precisely why the check breaks.
    """
    altered = Transaction(
        user_id=signed.tx.user_id,
        encrypted_data_hash=signed.tx.encrypted_data_hash[:-1] + ("0" if signed.tx.encrypted_data_hash[-1] != "0" else "1"),
        timestamp=signed.tx.timestamp,
        integrity_ok=signed.tx.integrity_ok,
    )
    return SignedTransaction(
        tx=altered,
        scheme=signed.scheme,
        signature=signed.signature,
        public_key_pem=signed.public_key_pem,
        tampered=True,
    )


def signature_preview(signed: SignedTransaction, width: int = 24) -> str:
    """Truncated hex rendering of a signature, for table cells."""
    hex_sig = signed.signature.hex()
    return hex_sig[:width] + "..." if len(hex_sig) > width else hex_sig


# ``asym_utils`` is imported for callers that want to decode DER-encoded ECDSA
# signatures into (r, s) integers when inspecting a record in detail.
def decode_ecdsa_signature(signature: bytes) -> tuple[int, int]:
    """Split a DER ECDSA signature into its ``(r, s)`` components."""
    return asym_utils.decode_dss_signature(signature)
