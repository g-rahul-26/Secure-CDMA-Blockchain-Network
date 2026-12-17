"""Decentralized blockchain network simulator."""

from __future__ import annotations

import time
from typing import Iterable

from .blockchain_node import Block, BlockchainNode
from .transaction_pool import Transaction, TransactionPool


class BlockchainNetwork:
    def __init__(self, num_nodes: int = 5, storage_dir: str = "data", difficulty: int = 3):
        self.nodes = [BlockchainNode(i, storage_dir=storage_dir, difficulty=difficulty) for i in range(num_nodes)]
        self.pool = TransactionPool()
        self._miner_index = 0
        for node in self.nodes:
            for peer in self.nodes:
                node.add_peer(peer)

    def broadcast_transaction(self, tx: Transaction) -> None:
        self.pool.add(tx)

    def mine_and_sync(self, max_txs_per_block: int = 5) -> tuple[Block | None, float]:
        txs = self.pool.drain(max_txs_per_block)
        if not txs:
            return None, 0.0

        miner = self.nodes[self._miner_index % len(self.nodes)]
        self._miner_index += 1

        start = time.perf_counter()
        block = miner.mine_block(txs)
        accepted = []
        for node in self.nodes:
            accepted.append(node.receive_block(block))
        latency = time.perf_counter() - start

        if sum(accepted) <= len(self.nodes) // 2:
            return None, latency

        self.resolve_conflicts()
        return block, latency

    def resolve_conflicts(self) -> None:
        longest = max(self.nodes, key=lambda n: len(n.chain)).chain
        for node in self.nodes:
            node.replace_chain(list(longest))

    def chain_lengths(self) -> list[int]:
        return [len(n.chain) for n in self.nodes]

    def all_blocks(self) -> Iterable[Block]:
        return self.nodes[0].chain
