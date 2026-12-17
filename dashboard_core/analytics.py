"""Loading ``data/experiment_results.json`` and deriving analysis tables.

The stored experiment file is the output of ``main.run_experiment``. It holds one
record per user count under ``runs`` plus aggregate statistics under ``summary``.
This module reshapes it into pandas frames and computes the ledger-growth series
from the node chain files.

One property of the stored data matters for how it is charted. In
``run_experiment`` the noise power is fixed at 0.2 for every user count, and the
simulator derives SNR from noise power and code power alone, so ``snr_db`` is
identical in every run record. That file therefore cannot produce a BER-vs-SNR
curve on its own - plotting its BER against its SNR would collapse to a single
x-value. ``main.run_snr_sweep`` exists precisely to sweep noise independently,
and :func:`snr_sweep` calls it. The dashboard uses the sweep for the SNR curve
and the run records for everything indexed by user count.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from secure_cdma_blockchain_network.main import run_snr_sweep

from .ledger import audit_chain, load_chains

#: Columns expected in each entry of ``runs``.
RUN_COLUMNS: tuple[str, ...] = (
    "users",
    "snr_db",
    "sir_db",
    "ber_mf",
    "ber_mmse",
    "ber_pic",
    "interference_power_est",
    "throughput_bps",
    "avg_blockchain_latency_sec",
    "blocks_mined",
)

#: Human-readable names for the three detectors, keyed by column.
DETECTOR_LABELS: dict[str, str] = {
    "ber_mf": "Matched filter",
    "ber_mmse": "MMSE",
    "ber_pic": "PIC + LMS",
}


def results_path(data_dir: str) -> str:
    """Absolute path of the experiment results file inside ``data_dir``."""
    return os.path.join(data_dir, "experiment_results.json")


def load_results(data_dir: str) -> dict | None:
    """Read ``experiment_results.json``.

    Args:
        data_dir: Directory holding the experiment output.

    Returns:
        The parsed document, or None when the file is missing or unreadable.
    """
    path = results_path(data_dir)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (json.JSONDecodeError, OSError):
        return None


def runs_frame(results: dict | None) -> pd.DataFrame:
    """Reshape the ``runs`` list into a frame with convenience columns.

    Adds ``throughput_kbps``, ``throughput_mbps`` and
    ``avg_blockchain_latency_ms`` so charts can pick their own units without
    recomputing, and sorts by user count.

    Args:
        results: Parsed experiment document, or None.

    Returns:
        A frame with :data:`RUN_COLUMNS` plus the derived columns. Empty when
        there is nothing to read.
    """
    if not results or not results.get("runs"):
        return pd.DataFrame(columns=list(RUN_COLUMNS))

    frame = pd.DataFrame(results["runs"])
    for column in RUN_COLUMNS:
        if column not in frame.columns:
            frame[column] = np.nan

    frame = frame.sort_values("users").reset_index(drop=True)
    frame["throughput_kbps"] = frame["throughput_bps"] / 1_000.0
    frame["throughput_mbps"] = frame["throughput_bps"] / 1_000_000.0
    frame["avg_blockchain_latency_ms"] = frame["avg_blockchain_latency_sec"] * 1_000.0
    return frame


def summary_frame(results: dict | None) -> pd.DataFrame:
    """Flatten the ``summary`` block into a tidy frame.

    Returns:
        Columns ``metric``, ``mean``, ``std``, ``min``, ``max``. Empty when the
        document has no summary.
    """
    if not results or not results.get("summary"):
        return pd.DataFrame(columns=["metric", "mean", "std", "min", "max"])
    rows = [{"metric": name, **stats} for name, stats in results["summary"].items()]
    return pd.DataFrame(rows)


def snr_constant_across_runs(frame: pd.DataFrame) -> bool:
    """True when every run record shares one SNR value.

    When this holds, a BER-vs-SNR chart must come from an independent sweep
    rather than from these records.
    """
    if frame.empty or "snr_db" not in frame:
        return False
    return bool(frame["snr_db"].nunique() <= 1)


def snr_sweep(num_users: int, packet_bytes: int, noise_levels: list[float]) -> pd.DataFrame:
    """Run the project's own BER-vs-SNR sweep.

    Delegates to ``main.run_snr_sweep``, which holds the user count and code set
    constant and varies only the noise power - the condition a BER-vs-SNR curve
    requires.

    Args:
        num_users: Active users held constant across the sweep.
        packet_bytes: Payload size per user.
        noise_levels: Noise powers to evaluate, in descending SNR order.

    Returns:
        Frame with ``snr_db``, ``ber_pic`` and ``noise_power``, sorted by SNR.
    """
    snrs, bers = run_snr_sweep(
        num_users=num_users, packet_bytes=packet_bytes, noise_levels=list(noise_levels)
    )
    frame = pd.DataFrame({"snr_db": snrs, "ber_pic": bers, "noise_power": list(noise_levels)})
    return frame.sort_values("snr_db").reset_index(drop=True)


def ledger_growth_frame(chains: dict[int, list[dict]]) -> pd.DataFrame:
    """Build a cumulative block-production series from a node's ledger.

    Uses the longest chain as the canonical view and reads block timestamps to
    place each block on a wall-clock axis. The genesis block carries a fixed
    timestamp of 0.0 by design (so every node derives the same genesis hash), so
    it is excluded from the time axis and counted only as the starting height.

    Args:
        chains: Node id -> block list.

    Returns:
        Frame with ``index``, ``timestamp``, ``datetime``, ``cumulative_blocks``,
        ``transactions``, ``cumulative_transactions``, ``size_bytes`` and
        ``interval_sec``. Empty when no chain has mined blocks.
    """
    if not chains:
        return pd.DataFrame(
            columns=[
                "index",
                "timestamp",
                "datetime",
                "cumulative_blocks",
                "transactions",
                "cumulative_transactions",
                "size_bytes",
                "interval_sec",
            ]
        )

    canonical = max(chains.values(), key=len)
    mined = [block for block in canonical if int(block.get("index", 0)) > 0]
    if not mined:
        return pd.DataFrame(
            columns=[
                "index",
                "timestamp",
                "datetime",
                "cumulative_blocks",
                "transactions",
                "cumulative_transactions",
                "size_bytes",
                "interval_sec",
            ]
        )

    rows = []
    for position, block in enumerate(mined, start=1):
        transactions = block.get("transactions", []) or []
        rows.append(
            {
                "index": int(block.get("index", position)),
                "timestamp": float(block.get("timestamp", 0.0)),
                "cumulative_blocks": position,
                "transactions": len(transactions),
                "size_bytes": len(json.dumps(block, sort_keys=True, separators=(",", ":")).encode()),
            }
        )

    frame = pd.DataFrame(rows)
    frame["datetime"] = [
        datetime.fromtimestamp(ts, tz=timezone.utc) for ts in frame["timestamp"]
    ]
    frame["cumulative_transactions"] = frame["transactions"].cumsum()
    frame["interval_sec"] = frame["timestamp"].diff().fillna(0.0)
    return frame


def chain_health_frame(chains: dict[int, list[dict]], difficulty: int) -> pd.DataFrame:
    """Per-node ledger health summary.

    Args:
        chains: Node id -> block list.
        difficulty: PoW difficulty for the block audit.

    Returns:
        Frame with ``node``, ``height``, ``tip_hash``, ``transactions``,
        ``invalid_blocks`` and ``all_valid``.
    """
    rows = []
    for node_id in sorted(chains):
        chain = chains[node_id]
        audits = audit_chain(chain, difficulty)
        invalid = [audit.index for audit in audits if not audit.valid]
        rows.append(
            {
                "node": f"node_{node_id}",
                "height": len(chain),
                "tip_hash": chain[-1]["hash"] if chain else "",
                "transactions": sum(len(b.get("transactions", []) or []) for b in chain),
                "invalid_blocks": len(invalid),
                "all_valid": not invalid,
            }
        )
    return pd.DataFrame(rows)


def block_size_frame(chains: dict[int, list[dict]]) -> pd.DataFrame:
    """Per-block size and transaction count from the canonical chain.

    Serialised byte length stands in for block size; it is the same measure the
    node uses when persisting the ledger to JSON.
    """
    if not chains:
        return pd.DataFrame(columns=["index", "transactions", "size_bytes", "nonce"])
    canonical = max(chains.values(), key=len)
    rows = [
        {
            "index": int(block.get("index", 0)),
            "transactions": len(block.get("transactions", []) or []),
            "size_bytes": len(json.dumps(block, sort_keys=True, separators=(",", ":")).encode()),
            "nonce": int(block.get("nonce", 0)),
        }
        for block in canonical
    ]
    return pd.DataFrame(rows)


def load_everything(data_dir: str) -> dict:
    """Convenience loader used by the dashboard on start-up.

    Returns:
        Dict with ``results``, ``runs``, ``summary``, ``chains``, ``difficulty``,
        ``growth``, ``health`` and ``block_sizes``.
    """
    from .ledger import infer_difficulty  # local import keeps module import cheap

    results = load_results(data_dir)
    chains = load_chains(data_dir)
    difficulty = infer_difficulty(chains)
    return {
        "results": results,
        "runs": runs_frame(results),
        "summary": summary_frame(results),
        "chains": chains,
        "difficulty": difficulty,
        "growth": ledger_growth_frame(chains),
        "health": chain_health_frame(chains, difficulty),
        "block_sizes": block_size_frame(chains),
    }
