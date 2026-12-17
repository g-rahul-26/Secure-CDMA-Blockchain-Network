"""Blockchain node implementation for decentralized verification."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field

from .consensus_mechanism import block_hash, mine_pow
from .transaction_pool import Transaction


@dataclass
class Block:
    index: int
    timestamp: float
    transactions: list[dict]
    user_id: int
    encrypted_data_hash: str
    previous_hash: str
    nonce: int = 0
    hash: str = field(default="")


class BlockchainNode:
    def __init__(self, node_id: int, storage_dir: str = "data", difficulty: int = 3):
        self.node_id = node_id
        self.storage_dir = storage_dir
        self.difficulty = difficulty
        self.chain: list[Block] = [self._genesis_block()]
        self.peers: list["BlockchainNode"] = []
        os.makedirs(storage_dir, exist_ok=True)

    def _genesis_block(self) -> Block:
        g = Block(
            index=0,
            timestamp=0.0,  # fixed so every node derives an identical genesis hash
            transactions=[],
            user_id=-1,
            encrypted_data_hash="GENESIS",
            previous_hash="0" * 64,
        )
        g.hash = block_hash(g)
        return g

    def latest_block(self) -> Block:
        return self.chain[-1]

    def create_candidate_block(self, txs: list[Transaction]) -> Block:
        primary = txs[0]
        return Block(
            index=len(self.chain),
            timestamp=time.time(),
            transactions=[t.to_dict() for t in txs],
            user_id=primary.user_id,
            encrypted_data_hash=primary.encrypted_data_hash,
            previous_hash=self.latest_block().hash,
        )

    def mine_block(self, txs: list[Transaction]) -> Block:
        candidate = self.create_candidate_block(txs)
        nonce, h = mine_pow(candidate, difficulty=self.difficulty)
        candidate.nonce = nonce
        candidate.hash = h
        return candidate

    def validate_block(self, block: Block) -> bool:
        if block.previous_hash != self.latest_block().hash:
            return False
        if not block.hash.startswith("0" * self.difficulty):
            return False
        recalculated = block_hash(Block(**{**asdict(block), "hash": ""}))
        return recalculated == block.hash

    def add_block(self, block: Block) -> bool:
        if self.validate_block(block):
            self.chain.append(block)
            self.save_chain()
            return True
        return False

    def add_peer(self, peer: "BlockchainNode") -> None:
        if peer.node_id != self.node_id:
            self.peers.append(peer)

    def receive_block(self, block: Block) -> bool:
        return self.add_block(block)

    def replace_chain(self, blocks: list[Block]) -> bool:
        if len(blocks) <= len(self.chain):
            return False
        if not self._validate_chain(blocks):
            return False
        self.chain = blocks
        self.save_chain()
        return True

    def _validate_chain(self, chain: list[Block]) -> bool:
        for idx in range(1, len(chain)):
            prev = chain[idx - 1]
            cur = chain[idx]
            if cur.previous_hash != prev.hash:
                return False
            recalculated = block_hash(Block(**{**asdict(cur), "hash": ""}))
            if recalculated != cur.hash:
                return False
            if not cur.hash.startswith("0" * self.difficulty):
                return False
        return True

    def save_chain(self) -> None:
        path = os.path.join(self.storage_dir, f"node_{self.node_id}_chain.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump([asdict(b) for b in self.chain], f, indent=2)
