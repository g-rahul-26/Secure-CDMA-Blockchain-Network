"""Spreading-code families and the SNR <-> noise-power conversion.

Two things live here.

**Code families.** ``secure_cdma_blockchain_network.signal_processing`` ships one
generator, ``random_spreading_codes`` (bipolar Bernoulli chips, normalised by
sqrt(spreading factor)). The dashboard adds Walsh-Hadamard codes so the operator
can compare an orthogonal code set against a random one. Both families are
produced with the same normalisation, so either can be assigned straight onto
``CDMASimulator.codes`` and every downstream calculation in the research package
stays valid.

**SNR control.** ``CDMASimulator`` has no SNR argument. It takes ``noise_power``
and *reports* an SNR computed, in ``cdma_simulator.py``, as::

    single_user_signal = symbols[0][:, None] * codes[0][None, :]
    signal_power       = mean(single_user_signal ** 2)
    snr_db             = 10 * log10(signal_power / noise_power)

Because BPSK symbols are +/-1, ``single_user_signal ** 2`` reduces to
``codes[0] ** 2``, so the signal power is a property of the code row alone. That
makes the relation exactly invertible, which is what
:func:`noise_power_for_snr` does. Driving the SNR slider therefore sets a noise
power that the simulator will read back as precisely the requested SNR - the
control and the reported metric cannot drift apart.
"""

from __future__ import annotations

import numpy as np

from secure_cdma_blockchain_network.signal_processing import random_spreading_codes

#: Code families offered in the UI, in menu order.
CODE_FAMILIES: tuple[str, ...] = ("Walsh-Hadamard (orthogonal)", "Random bipolar")


def hadamard_matrix(order: int) -> np.ndarray:
    """Build an ``order x order`` Hadamard matrix by Sylvester construction.

    Args:
        order: Matrix order. Must be a power of two and at least 1.

    Returns:
        A ``(order, order)`` array of +/-1 with mutually orthogonal rows.

    Raises:
        ValueError: If ``order`` is not a positive power of two.
    """
    if order < 1 or (order & (order - 1)) != 0:
        raise ValueError(f"Hadamard order must be a power of two, got {order}")
    matrix = np.ones((1, 1), dtype=float)
    seed = np.array([[1.0, 1.0], [1.0, -1.0]])
    while matrix.shape[0] < order:
        matrix = np.kron(matrix, seed)
    return matrix


def walsh_codes(num_users: int, spreading_factor: int) -> np.ndarray:
    """Return ``num_users`` normalised Walsh codes of length ``spreading_factor``.

    Rows are taken from the Hadamard matrix in natural (Sylvester) order and
    divided by ``sqrt(spreading_factor)``, matching the normalisation used by
    ``random_spreading_codes`` so that per-user signal power is identical across
    families.

    Args:
        num_users: Number of distinct codes required.
        spreading_factor: Chips per symbol; must be a power of two and at least
            ``num_users`` (a length-N Walsh set contains exactly N codes).

    Returns:
        A ``(num_users, spreading_factor)`` float array.

    Raises:
        ValueError: If more codes are requested than the Walsh set contains.
    """
    if num_users > spreading_factor:
        raise ValueError(
            f"A length-{spreading_factor} Walsh set holds {spreading_factor} orthogonal "
            f"codes; {num_users} users were requested."
        )
    return hadamard_matrix(spreading_factor)[:num_users] / np.sqrt(spreading_factor)


def build_codes(family: str, num_users: int, spreading_factor: int, seed: int | None = None) -> np.ndarray:
    """Dispatch to the requested code family.

    Args:
        family: One of :data:`CODE_FAMILIES`.
        num_users: Number of active users.
        spreading_factor: Chips per symbol.
        seed: RNG seed, used only by the random family.

    Returns:
        A ``(num_users, spreading_factor)`` code matrix.

    Raises:
        ValueError: If the family name is unknown, or the Walsh constraints fail.
    """
    if family.startswith("Walsh"):
        return walsh_codes(num_users, spreading_factor)
    if family.startswith("Random"):
        return random_spreading_codes(num_users, spreading_factor, seed=seed)
    raise ValueError(f"Unknown code family: {family!r}")


def signal_power(codes: np.ndarray) -> float:
    """Per-user signal power as the simulator measures it.

    Mirrors the reference user's power term in ``CDMASimulator.run`` exactly:
    the mean square of the first code row (BPSK symbols contribute unit power).
    """
    return float(np.mean(codes[0] ** 2))


def noise_power_for_snr(codes: np.ndarray, snr_db: float) -> float:
    """Invert the simulator's SNR definition to get a ``noise_power``.

    Args:
        codes: Code matrix that will be installed on the simulator.
        snr_db: Desired per-user SNR in dB.

    Returns:
        The ``noise_power`` value which makes ``CDMASimulator`` report ``snr_db``.
    """
    return signal_power(codes) / (10.0 ** (snr_db / 10.0))


def snr_db_for_noise(codes: np.ndarray, noise_power: float) -> float:
    """Forward direction of :func:`noise_power_for_snr`, for display."""
    return float(10.0 * np.log10(signal_power(codes) / max(noise_power, 1e-15)))


def correlation_matrix(codes: np.ndarray) -> np.ndarray:
    """Normalised cross-correlation matrix ``R = C @ C.T`` scaled to unit diagonal.

    The diagonal of ``C @ C.T`` equals the per-user signal power, so dividing it
    out gives correlation coefficients in ``[-1, 1]`` that are comparable across
    code families and spreading factors.
    """
    gram = codes @ codes.T
    diag = np.sqrt(np.clip(np.diag(gram), 1e-15, None))
    return gram / np.outer(diag, diag)


def max_cross_correlation(codes: np.ndarray) -> float:
    """Largest off-diagonal magnitude of the normalised correlation matrix.

    Zero for a Walsh set (perfectly orthogonal in a chip-synchronous channel);
    strictly positive for random codes, which is the direct cause of the
    multiple-access interference the estimator later has to cancel.
    """
    corr = np.abs(correlation_matrix(codes))
    np.fill_diagonal(corr, 0.0)
    return float(corr.max()) if corr.size else 0.0
