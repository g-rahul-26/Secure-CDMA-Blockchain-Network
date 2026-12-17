"""Reading and re-verifying the on-disk ledgers.

Every integrity check in this module calls the project's own
``consensus_mechanism.block_hash`` and reconstructs blocks through the project's
own ``Block`` dataclass. Nothing re-implements the hashing, so a change to the
consensus code changes what this module reports.

One field is *derived* rather than read: the Merkle root. ``Block`` has no
``merkle_root`` attribute - it commits to its transactions by including the full
transaction list in the hashed payload, which is a valid commitment but not a
Merkle commitment. :func:`merkle_root` computes the root the block *would* have
under a standard binary SHA-256 tree, so the UI can show it as an inspection
aid. It is labelled as derived wherever it appears, and it is not part of any
stored or validated hash.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass

from secure_cdma_blockchain_network.blockchain_node import Block
from secure_cdma_blockchain_network.consensus_mechanism import block_hash

_CHAIN_FILE = re.compile(r"^node_(\d+)_chain\.json$")

#: Fields the stored JSON must supply to rebuild a Block.
BLOCK_FIELDS: tuple[str, ...] = (
    "index",
    "timestamp",
    "transactions",
    "user_id",
    "encrypted_data_hash",
    "previous_hash",
    "nonce",
    "hash",
)


def chain_paths(data_dir: str) -> dict[int, str]:
    """Map node id -> chain file path for every ledger found in ``data_dir``."""
    if not os.path.isdir(data_dir):
        return {}
    found: dict[int, str] = {}
    for name in sorted(os.listdir(data_dir)):
        match = _CHAIN_FILE.match(name)
        if match:
            found[int(match.group(1))] = os.path.join(data_dir, name)
    return found


def load_chains(data_dir: str) -> dict[int, list[dict]]:
    """Load every ``node_*_chain.json`` under ``data_dir``.

    Args:
        data_dir: Directory holding the ledger files.

    Returns:
        Mapping of node id to the list of block dicts, in chain order. Files
        that fail to parse are skipped rather than aborting the load, so one
        corrupt ledger does not hide the healthy ones.
    """
    chains: dict[int, list[dict]] = {}
    for node_id, path in chain_paths(data_dir).items():
        try:
            with open(path, "r", encoding="utf-8") as handle:
                chains[node_id] = json.load(handle)
        except (json.JSONDecodeError, OSError):
            continue
    return chains


def to_block(raw: dict) -> Block:
    """Rebuild a :class:`Block` from stored JSON, ignoring unknown keys."""
    return Block(**{key: raw[key] for key in BLOCK_FIELDS if key in raw})


def recompute_hash(raw: dict) -> str:
    """Recompute a block's hash the way the miner did.

    ``mine_pow`` hashes the block while its ``hash`` field is still empty, so the
    stored digest is reproduced by blanking that field before hashing.
    """
    return block_hash(to_block({**raw, "hash": ""}))


def merkle_root(transactions: list[dict]) -> str:
    """Derived Merkle root over a block's transaction list.

    Leaves are SHA-256 over the canonical JSON of each transaction; odd levels
    duplicate the final node, which is the common Bitcoin-style convention. An
    empty transaction list (the genesis block) yields the all-zero root.

    Args:
        transactions: The block's ``transactions`` list.

    Returns:
        64-character hex digest.
    """
    if not transactions:
        return "0" * 64
    level = [
        hashlib.sha256(json.dumps(tx, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        for tx in transactions
    ]
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        level = [
            hashlib.sha256(bytes.fromhex(level[i] + level[i + 1])).hexdigest()
            for i in range(0, len(level), 2)
        ]
    return level[0]


@dataclass
class BlockAudit:
    """Result of verifying one block."""

    index: int
    stored_hash: str
    recomputed_hash: str
    previous_hash: str
    expected_previous_hash: str | None
    nonce: int
    timestamp: float
    tx_count: int
    size_bytes: int
    merkle_root: str
    hash_matches: bool
    link_ok: bool
    pow_ok: bool
    integrity_flags_ok: bool

    @property
    def valid(self) -> bool:
        """True when every structural check on this block passed."""
        return self.hash_matches and self.link_ok and self.pow_ok


def audit_block(raw: dict, previous: dict | None, difficulty: int) -> BlockAudit:
    """Verify a single block against its predecessor.

    Three independent checks are run, mirroring ``BlockchainNode._validate_chain``:
    the stored digest reproduces from the block contents, the ``previous_hash``
    matches the predecessor's digest, and the digest meets the proof-of-work
    difficulty prefix.

    Args:
        raw: Stored block dict.
        previous: The preceding block dict, or None for the genesis block.
        difficulty: Number of leading zeros the PoW target requires.

    Returns:
        A :class:`BlockAudit`.
    """
    recomputed = recompute_hash(raw)
    expected_prev = previous["hash"] if previous else None
    transactions = raw.get("transactions", []) or []
    return BlockAudit(
        index=int(raw.get("index", -1)),
        stored_hash=raw.get("hash", ""),
        recomputed_hash=recomputed,
        previous_hash=raw.get("previous_hash", ""),
        expected_previous_hash=expected_prev,
        nonce=int(raw.get("nonce", 0)),
        timestamp=float(raw.get("timestamp", 0.0)),
        tx_count=len(transactions),
        size_bytes=len(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()),
        merkle_root=merkle_root(transactions),
        hash_matches=recomputed == raw.get("hash", ""),
        link_ok=(expected_prev is None) or (raw.get("previous_hash") == expected_prev),
        pow_ok=raw.get("hash", "").startswith("0" * difficulty),
        integrity_flags_ok=all(bool(tx.get("integrity_ok", False)) for tx in transactions) if transactions else True,
    )


def audit_chain(chain: list[dict], difficulty: int) -> list[BlockAudit]:
    """Audit an entire chain, block by block.

    The genesis block is checked for hash consistency but exempted from the
    proof-of-work prefix test, since ``BlockchainNode._genesis_block`` assigns its
    hash directly without mining.
    """
    audits: list[BlockAudit] = []
    for position, raw in enumerate(chain):
        previous = chain[position - 1] if position > 0 else None
        audit = audit_block(raw, previous, difficulty)
        if position == 0:
            audit.pow_ok = True
            audit.link_ok = True
        audits.append(audit)
    return audits


def infer_difficulty(chains: dict[int, list[dict]]) -> int:
    """Infer the PoW difficulty from the mined blocks on disk.

    Reads the shortest leading-zero run across all non-genesis blocks. Falls back
    to 3, the default used by ``BlockchainNetwork``, when there is nothing to
    measure.
    """
    runs: list[int] = []
    for chain in chains.values():
        for raw in chain[1:]:
            digest = raw.get("hash", "")
            zeros = len(digest) - len(digest.lstrip("0"))
            runs.append(zeros)
    return min(runs) if runs else 3


@dataclass
class SyncState:
    """Cross-node agreement summary for the whole network."""

    node_lengths: dict[int, int]
    tip_hashes: dict[int, str]
    in_sync: bool
    canonical_tip: str
    first_divergence: dict[int, int | None]
    invalid_blocks: dict[int, list[int]]


def network_sync(chains: dict[int, list[dict]], difficulty: int) -> SyncState:
    """Compare every node's ledger against the longest chain.

    The reference is the longest chain, matching
    ``BlockchainNetwork.resolve_conflicts``. For each node this records where its
    ledger first diverges from that reference and which of its blocks fail their
    own structural audit.

    Args:
        chains: Node id -> block list.
        difficulty: PoW difficulty used for the per-block audit.

    Returns:
        A :class:`SyncState`.
    """
    if not chains:
        return SyncState({}, {}, True, "", {}, {})

    lengths = {node_id: len(chain) for node_id, chain in chains.items()}
    tips = {node_id: (chain[-1]["hash"] if chain else "") for node_id, chain in chains.items()}
    reference_node = max(chains, key=lambda n: len(chains[n]))
    reference = chains[reference_node]
    canonical_tip = tips[reference_node]

    divergence: dict[int, int | None] = {}
    invalid: dict[int, list[int]] = {}
    for node_id, chain in chains.items():
        point: int | None = None
        for position in range(min(len(chain), len(reference))):
            if chain[position].get("hash") != reference[position].get("hash"):
                point = position
                break
        if point is None and len(chain) != len(reference):
            point = min(len(chain), len(reference))
        divergence[node_id] = point
        invalid[node_id] = [a.index for a in audit_chain(chain, difficulty) if not a.valid]

    in_sync = len(set(tips.values())) == 1 and len(set(lengths.values())) == 1
    return SyncState(
        node_lengths=lengths,
        tip_hashes=tips,
        in_sync=in_sync,
        canonical_tip=canonical_tip,
        first_divergence=divergence,
        invalid_blocks=invalid,
    )


def flatten_transactions(chain: list[dict]) -> list[dict]:
    """Return every transaction in a chain, annotated with its block index."""
    rows: list[dict] = []
    for raw in chain:
        for tx in raw.get("transactions", []) or []:
            rows.append({**tx, "block_index": raw.get("index")})
    return rows


def block_to_dict(block: Block) -> dict:
    """Serialise a live :class:`Block` into the same shape as the stored JSON."""
    return asdict(block)
