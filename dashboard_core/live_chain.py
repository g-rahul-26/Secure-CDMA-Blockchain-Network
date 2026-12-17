"""A live, interactive blockchain session built on the real network classes.

``BlockchainNetwork.mine_and_sync`` returns only ``(block, latency)``. The
dashboard needs to show *who accepted what*, so :meth:`LiveSession.mine_round`
reproduces that method step for step and records the per-node accept/reject
decision on the way through:

============================  ==================================================
``mine_and_sync``             ``LiveSession.mine_round``
============================  ==================================================
drain pool                    drain pool
pick miner by round-robin     pick miner by the same round-robin index
``miner.mine_block(txs)``     ``miner.mine_block(txs)``
``node.receive_block`` loop   same loop, votes recorded
majority test                 same majority test
``resolve_conflicts()``       ``resolve_conflicts()``
============================  ==================================================

The consensus rule being exercised is proof-of-work plus a simple majority
accept round. It is not PBFT: there is no pre-prepare/prepare/commit exchange,
no view change and no Byzantine fault threshold in the codebase, and there is no
reputation or stake weighting, so there is no proof-of-trust either. The UI
reports what actually runs.

Sessions write to their own storage directory by default, because
``BlockchainNode.add_block`` persists to disk on every accepted block and the
shipped ``data/node_*_chain.json`` files are experiment records worth keeping.
"""

from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field

from secure_cdma_blockchain_network.blockchain_network import BlockchainNetwork
from secure_cdma_blockchain_network.blockchain_node import Block
from secure_cdma_blockchain_network.transaction_pool import Transaction

from .ledger import block_to_dict, merkle_root
from .signing import KeyRegistry, SignedTransaction, verify


@dataclass
class ConsensusRound:
    """Everything observable about one mining round."""

    round_index: int
    miner_node: int
    tx_count: int
    block: Block | None
    votes: dict[int, bool]
    accepted: bool
    quorum_needed: int
    latency_sec: float
    mining_latency_sec: float
    block_size_bytes: int
    merkle_root: str

    @property
    def accept_count(self) -> int:
        """Number of nodes that admitted the block to their chain."""
        return sum(1 for ok in self.votes.values() if ok)


@dataclass
class LiveSession:
    """An interactive network instance plus its recorded history."""

    num_nodes: int = 5
    difficulty: int = 3
    storage_dir: str = os.path.join("data", "live_session")
    network: BlockchainNetwork = field(init=False)
    rounds: list[ConsensusRound] = field(default_factory=list, init=False)
    signed: list[SignedTransaction] = field(default_factory=list, init=False)
    registry: KeyRegistry = field(init=False)

    def __post_init__(self) -> None:
        os.makedirs(self.storage_dir, exist_ok=True)
        self.network = BlockchainNetwork(
            num_nodes=self.num_nodes, storage_dir=self.storage_dir, difficulty=self.difficulty
        )
        self.registry = KeyRegistry()

    # ---------------------------------------------------------------- pool ---

    def submit_from_payloads(
        self,
        payloads: dict[int, bytes],
        integrity_ok: bool,
        sign: bool = True,
        scheme: str = "ECDSA P-256",
        integrity_by_user: dict[int, bool] | None = None,
    ) -> list[SignedTransaction]:
        """Turn transmitted payloads into transactions and broadcast them.

        Follows ``main.run_experiment``: the transaction hash is SHA-256 over the
        transmitted bytes, and ``integrity_ok`` reflects whether the receiver
        recovered the packet within tolerance.

        Args:
            payloads: User id -> transmitted bytes, as produced by the pipeline.
            integrity_ok: Receiver-side integrity verdict for this batch.
            integrity_by_user: Optional per-user verdict (e.g. AES-GCM tag
                verified); overrides ``integrity_ok`` when given.
            sign: Whether to attach a dashboard-layer signature.
            scheme: Signature scheme to use when ``sign`` is True.

        Returns:
            The signed records created, in submission order.
        """
        if scheme != self.registry.scheme:
            self.registry = KeyRegistry(scheme)

        created: list[SignedTransaction] = []
        for user_id in sorted(payloads):
            tx = Transaction(
                user_id=user_id,
                encrypted_data_hash=hashlib.sha256(payloads[user_id]).hexdigest(),
                timestamp=time.time(),
                integrity_ok=(
                    integrity_by_user[user_id] if integrity_by_user is not None else integrity_ok
                ),
            )
            self.network.broadcast_transaction(tx)
            if sign:
                record = self.registry.sign(tx)
                created.append(record)
                self.signed.append(record)
        return created

    @property
    def pending(self) -> int:
        """Transactions currently waiting in the shared pool."""
        return len(self.network.pool)

    # ----------------------------------------------------------- consensus ---

    def mine_round(self, max_txs_per_block: int = 5) -> ConsensusRound | None:
        """Mine one block and run the accept round, recording every vote.

        Args:
            max_txs_per_block: Transactions drained from the pool for this block.

        Returns:
            The :class:`ConsensusRound`, or None when the pool is empty.
        """
        txs = self.network.pool.drain(max_txs_per_block)
        if not txs:
            return None

        nodes = self.network.nodes
        miner = nodes[self.network._miner_index % len(nodes)]
        self.network._miner_index += 1

        round_start = time.perf_counter()
        mine_start = time.perf_counter()
        block = miner.mine_block(txs)
        mining_latency = time.perf_counter() - mine_start

        votes = {node.node_id: node.receive_block(block) for node in nodes}
        latency = time.perf_counter() - round_start

        quorum_needed = len(nodes) // 2 + 1
        accepted = sum(votes.values()) >= quorum_needed
        if accepted:
            self.network.resolve_conflicts()

        record = ConsensusRound(
            round_index=len(self.rounds),
            miner_node=miner.node_id,
            tx_count=len(txs),
            block=block if accepted else None,
            votes=votes,
            accepted=accepted,
            quorum_needed=quorum_needed,
            latency_sec=latency,
            mining_latency_sec=mining_latency,
            block_size_bytes=len(str(block_to_dict(block)).encode()),
            merkle_root=merkle_root([t.to_dict() for t in txs]),
        )
        self.rounds.append(record)
        return record

    def mine_all(self, max_txs_per_block: int = 5) -> list[ConsensusRound]:
        """Drain the pool completely, one round at a time."""
        produced: list[ConsensusRound] = []
        while self.pending > 0:
            record = self.mine_round(max_txs_per_block)
            if record is None:
                break
            produced.append(record)
        return produced

    # ----------------------------------------------------------------- io ----

    def chains_as_dicts(self) -> dict[int, list[dict]]:
        """Current in-memory ledgers, in the same shape as the stored JSON."""
        return {node.node_id: [block_to_dict(b) for b in node.chain] for node in self.network.nodes}

    def signature_report(self) -> list[dict]:
        """Verification status for every signed transaction in this session."""
        return [
            {
                "user_id": record.tx.user_id,
                "tx_hash": record.tx.encrypted_data_hash,
                "scheme": record.scheme,
                "key_fingerprint": record.key_fingerprint,
                "signature_valid": verify(record),
                "integrity_ok": record.tx.integrity_ok,
                "tampered": record.tampered,
            }
            for record in self.signed
        ]

    def latency_table(self) -> list[dict]:
        """Per-round latency measurements, for the latency-vs-block-size chart."""
        return [
            {
                "round": record.round_index,
                "miner_node": record.miner_node,
                "transactions": record.tx_count,
                "block_size_bytes": record.block_size_bytes,
                "mining_latency_ms": record.mining_latency_sec * 1000.0,
                "round_latency_ms": record.latency_sec * 1000.0,
                "accepted": record.accepted,
                "accept_votes": record.accept_count,
            }
            for record in self.rounds
        ]

    def reset(self) -> None:
        """Discard the session and start a fresh network on the same storage."""
        self.rounds.clear()
        self.signed.clear()
        self.network = BlockchainNetwork(
            num_nodes=self.num_nodes, storage_dir=self.storage_dir, difficulty=self.difficulty
        )
