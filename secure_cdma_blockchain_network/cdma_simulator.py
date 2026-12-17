"""CDMA communication simulator with multi-user interference and recovery."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Dict

import numpy as np

from .interference_estimator import InterferenceEstimator
from .signal_processing import add_awgn, bits_to_bpsk, bpsk_to_bits, bytes_to_bits, despread, random_spreading_codes, spread_symbols


@dataclass
class CDMASimulationResult:
    tx_bits: np.ndarray
    rx_bits_mf: np.ndarray
    rx_bits_mmse: np.ndarray
    rx_bits_pic: np.ndarray
    mixed_signal: np.ndarray
    noisy_signal: np.ndarray
    snr_db: float
    sir_db: float
    ber_mf: float
    ber_mmse: float
    ber_pic: float
    interference_power_est: float
    # --- Adaptive PIC-LMS (additive; the fields above are unchanged) ---
    rx_bits_pic_adaptive: np.ndarray
    ber_pic_adaptive: float
    adaptive_condition: str
    adaptive_iterations: int
    adaptive_mu: float
    adaptive_probe_interference: float
    fixed_pic_time_sec: float
    adaptive_pic_time_sec: float


class CDMASimulator:
    def __init__(self, num_users: int, spreading_factor: int = 64, noise_power: float = 0.25, seed: int | None = None):
        self.num_users = num_users
        self.spreading_factor = spreading_factor
        self.noise_power = noise_power
        self.seed = seed
        self.codes = random_spreading_codes(num_users, spreading_factor, seed=seed)

    @staticmethod
    def _ber(tx_bits: np.ndarray, rx_bits: np.ndarray) -> float:
        return float(np.mean(tx_bits != rx_bits))

    def run(self, user_payloads: Dict[int, bytes]) -> CDMASimulationResult:
        user_ids = sorted(user_payloads.keys())
        tx_bits = np.stack([bytes_to_bits(user_payloads[uid]) for uid in user_ids], axis=0)

        symbols = bits_to_bpsk(tx_bits)
        mixed = spread_symbols(symbols, self.codes)
        noisy = add_awgn(mixed, noise_power=self.noise_power, seed=self.seed)

        mf_symbols = despread(noisy, self.codes)
        rx_bits_mf = bpsk_to_bits(mf_symbols)

        estimator = InterferenceEstimator(self.codes, noise_power=self.noise_power)
        mmse_symbols = estimator.mmse_detect(noisy)
        rx_bits_mmse = bpsk_to_bits(mmse_symbols)

        _fixed_start = time.perf_counter()
        pic_symbols = estimator.iterative_parallel_interference_cancellation(noisy, iterations=3)
        pic_symbols = estimator.adaptive_lms_refinement(noisy, pic_symbols)
        fixed_pic_time_sec = time.perf_counter() - _fixed_start
        rx_bits_pic = bpsk_to_bits(pic_symbols)

        # Adaptive PIC-LMS: a separate, independently-timed call. It does not
        # feed from or feed into the fixed pass above, so the two are directly
        # comparable under identical input (same `noisy`, same estimator/codes).
        _adaptive_start = time.perf_counter()
        (
            adaptive_symbols,
            adaptive_condition,
            adaptive_iterations,
            adaptive_mu,
            adaptive_probe_interference,
        ) = estimator.adaptive_pic_lms(noisy)
        adaptive_pic_time_sec = time.perf_counter() - _adaptive_start
        rx_bits_pic_adaptive = bpsk_to_bits(adaptive_symbols)

        # Root-cause fix: SNR must reflect a single user's own link condition,
        # not the combined multi-user waveform. Using the mixed signal's power
        # made "SNR" grow with the number of active users (more users -> more
        # summed power) even though noise_power never changed -- so the metric
        # was secretly standing in for traffic load, not channel quality.
        single_user_signal = symbols[0][:, None] * self.codes[0][None, :]
        signal_power = float(np.mean(single_user_signal**2))
        snr_db = 10 * np.log10(signal_power / self.noise_power)

        # SIR per user = own power / sum of interferers' cross-correlation power.
        # The old version averaged |rho| over pairs, which does not grow with the
        # number of interferers (so SIR stayed flat as users were added).
        corr_sq = (self.codes @ self.codes.T) ** 2
        mai_power = float(np.sum(corr_sq) - np.trace(corr_sq)) / self.num_users
        sir_db = 10 * np.log10(1.0 / (mai_power + 1e-12))

        # rx_bits_pic is uint8, so `2 * rx_bits_pic - 1` wrapped 0 -> 255.
        # Cast to a signed type first.
        interference_est = estimator.estimate_interference_power(
            noisy, 2 * rx_bits_pic.astype(np.int16) - 1
        )

        return CDMASimulationResult(
            tx_bits=tx_bits,
            rx_bits_mf=rx_bits_mf,
            rx_bits_mmse=rx_bits_mmse,
            rx_bits_pic=rx_bits_pic,
            mixed_signal=mixed,
            noisy_signal=noisy,
            snr_db=float(snr_db),
            sir_db=float(sir_db),
            ber_mf=self._ber(tx_bits, rx_bits_mf),
            ber_mmse=self._ber(tx_bits, rx_bits_mmse),
            ber_pic=self._ber(tx_bits, rx_bits_pic),
            interference_power_est=interference_est,
            rx_bits_pic_adaptive=rx_bits_pic_adaptive,
            ber_pic_adaptive=self._ber(tx_bits, rx_bits_pic_adaptive),
            adaptive_condition=adaptive_condition,
            adaptive_iterations=adaptive_iterations,
            adaptive_mu=adaptive_mu,
            adaptive_probe_interference=adaptive_probe_interference,
            fixed_pic_time_sec=fixed_pic_time_sec,
            adaptive_pic_time_sec=adaptive_pic_time_sec,
        )
