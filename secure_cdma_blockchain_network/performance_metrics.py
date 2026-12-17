"""Performance metric helpers for the integrated simulation."""

from __future__ import annotations

import numpy as np


def throughput_bps(total_bits: int, total_time_sec: float) -> float:
    if total_time_sec <= 0:
        return 0.0
    return float(total_bits / total_time_sec)


def summarize_metric(values: list[float]) -> dict:
    arr = np.array(values, dtype=float)
    return {
        "mean": float(np.mean(arr)) if arr.size else 0.0,
        "std": float(np.std(arr)) if arr.size else 0.0,
        "min": float(np.min(arr)) if arr.size else 0.0,
        "max": float(np.max(arr)) if arr.size else 0.0,
    }
