"""Transaction definitions and pool management."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import List


@dataclass
class Transaction:
    user_id: int
    encrypted_data_hash: str
    timestamp: float
    integrity_ok: bool

    def to_dict(self) -> dict:
        return asdict(self)


class TransactionPool:
    def __init__(self):
        self._pool: List[Transaction] = []

    def add(self, tx: Transaction) -> None:
        self._pool.append(tx)

    def drain(self, max_items: int | None = None) -> list[Transaction]:
        if max_items is None or max_items >= len(self._pool):
            items = self._pool
            self._pool = []
            return items
        items = self._pool[:max_items]
        self._pool = self._pool[max_items:]
        return items

    def __len__(self) -> int:
        return len(self._pool)
