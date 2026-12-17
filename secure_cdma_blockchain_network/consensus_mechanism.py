"""Proof-of-Work consensus helpers."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict


def block_hash(block) -> str:
    payload = json.dumps(asdict(block), sort_keys=True, default=str).encode()
    return hashlib.sha256(payload).hexdigest()


def mine_pow(block, difficulty: int = 3) -> tuple[int, str]:
    prefix = "0" * difficulty
    nonce = 0
    while True:
        block.nonce = nonce
        h = block_hash(block)
        if h.startswith(prefix):
            return nonce, h
        nonce += 1
