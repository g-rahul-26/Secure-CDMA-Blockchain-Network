"""Signal processing utilities for CDMA simulations."""

from __future__ import annotations

import numpy as np


def bits_to_bpsk(bits: np.ndarray) -> np.ndarray:
    """Map bits {0,1} to BPSK symbols {-1,+1}."""
    return np.where(bits > 0, 1.0, -1.0)


def bpsk_to_bits(symbols: np.ndarray) -> np.ndarray:
    """Map BPSK symbols back to bits using sign detection."""
    return (symbols >= 0).astype(np.uint8)


def bytes_to_bits(payload: bytes) -> np.ndarray:
    """Convert bytes to a numpy bit array."""
    return np.unpackbits(np.frombuffer(payload, dtype=np.uint8))


def bits_to_bytes(bits: np.ndarray) -> bytes:
    """Convert a numpy bit array to bytes, padding to 8-bit boundaries."""
    if len(bits) % 8 != 0:
        pad = 8 - (len(bits) % 8)
        bits = np.concatenate([bits, np.zeros(pad, dtype=np.uint8)])
    return np.packbits(bits.astype(np.uint8)).tobytes()


def random_spreading_codes(num_users: int, spreading_factor: int, seed: int | None = None) -> np.ndarray:
    """Generate normalized bipolar spreading codes for each user."""
    rng = np.random.default_rng(seed)
    codes = rng.choice([-1.0, 1.0], size=(num_users, spreading_factor))
    return codes / np.sqrt(spreading_factor)


def spread_symbols(user_symbols: np.ndarray, codes: np.ndarray) -> np.ndarray:
    """Spread user symbols with codes.

    Args:
        user_symbols: shape (users, bits)
        codes: shape (users, chips)

    Returns:
        chips matrix, shape (bits, chips)
    """
    users, num_bits = user_symbols.shape
    _, chips = codes.shape
    spread = np.zeros((num_bits, chips), dtype=float)
    for u in range(users):
        spread += user_symbols[u][:, None] * codes[u][None, :]
    return spread


def despread(chip_matrix: np.ndarray, codes: np.ndarray) -> np.ndarray:
    """Matched-filter despreading for all users.

    Args:
        chip_matrix: shape (bits, chips)
        codes: shape (users, chips)

    Returns:
        detected symbols shape (users, bits)
    """
    return (chip_matrix @ codes.T).T


def add_awgn(signal: np.ndarray, noise_power: float, seed: int | None = None) -> np.ndarray:
    """Add AWGN noise to signal."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, np.sqrt(noise_power), size=signal.shape)
    return signal + noise
