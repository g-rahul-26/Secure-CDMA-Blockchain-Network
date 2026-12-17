"""Interference estimation and cancellation algorithms for CDMA."""

from __future__ import annotations

import numpy as np


class InterferenceEstimator:
    """Implements MAI detection, MMSE estimation, and iterative cancellation."""

    def __init__(self, codes: np.ndarray, noise_power: float):
        self.codes = codes
        self.noise_power = noise_power
        self.users = codes.shape[0]
        self._mmse_matrix = np.linalg.inv(codes @ codes.T + noise_power * np.eye(self.users)) @ codes

    def estimate_interference_power(self, chip_matrix: np.ndarray, symbol_estimates: np.ndarray) -> float:
        """Estimate average interference power from residual reconstruction error."""
        reconstructed = (symbol_estimates.T @ self.codes)
        residual = chip_matrix - reconstructed
        return float(np.mean(residual**2))

    def mmse_detect(self, chip_matrix: np.ndarray) -> np.ndarray:
        """MMSE symbol estimation.

        Args:
            chip_matrix: shape (bits, chips)

        Returns:
            estimated symbols (users, bits)
        """
        est = (self._mmse_matrix @ chip_matrix.T)
        return est

    def iterative_parallel_interference_cancellation(
        self,
        chip_matrix: np.ndarray,
        iterations: int = 3,
    ) -> np.ndarray:
        """Perform iterative PIC using MMSE initialization."""
        estimates = np.sign(self.mmse_detect(chip_matrix))
        estimates[estimates == 0] = 1

        for _ in range(iterations):
            for u in range(self.users):
                interference = np.zeros(chip_matrix.shape)
                for k in range(self.users):
                    if k == u:
                        continue
                    interference += estimates[k][:, None] * self.codes[k][None, :]
                user_clean = chip_matrix - interference
                user_projection = user_clean @ self.codes[u]
                estimates[u] = np.sign(user_projection)
                estimates[u][estimates[u] == 0] = 1
        return estimates

    def adaptive_lms_refinement(self, chip_matrix: np.ndarray, initial_estimates: np.ndarray, mu: float = 0.05) -> np.ndarray:
        """Decision-directed lightweight LMS refinement over code coefficients.

        Two fixes versus the first version (same structure, same mu values):

        * The step is normalised by the input energy (NLMS, ``mu / ||x||^2``).
          The un-normalised update grows with the number of users and diverged
          once users * mu got large (BER ~0.5 at full load).
        * The decision now keeps the PIC result: each user is re-decided after
          subtracting the *other* users' reconstructed chips with the adapted
          signatures. The old ``sign(y @ weights.T)`` was a plain matched filter,
          so it threw away all the interference PIC had just cancelled.
        """
        weights = self.codes.copy()
        num_bits = chip_matrix.shape[0]
        refined = initial_estimates.copy().astype(float)

        for b in range(num_bits):
            y = chip_matrix[b]
            x = refined[:, b]
            pred = x @ weights
            err = y - pred
            weights += (mu / max(float(x @ x), 1e-12)) * np.outer(x, err)
            residual = y - x @ weights
            soft = x + (residual @ weights.T) / np.sum(weights * weights, axis=1)
            refined[:, b] = np.sign(soft)
            refined[:, b][refined[:, b] == 0] = 1

        return refined

    def loading_score(self, probe_interference_power: float) -> float:
        """Combine two measured quantities into one explainable loading score.

        score = (probe interference power / noise power) + (active users / spreading factor)

        Both terms are dimensionless and both grow with worsening conditions:
        the first rises as the residual left behind by a quick MMSE decision
        grows relative to the channel noise floor; the second rises as the code
        set fills up (and can exceed 1 once the system is overloaded, i.e. more
        users than chips). Adding them keeps the controller to one measured,
        reproducible number instead of an arbitrary weighting scheme.
        """
        chips = self.codes.shape[1]
        load_ratio = self.users / chips
        interference_ratio = probe_interference_power / max(self.noise_power, 1e-12)
        return interference_ratio + load_ratio

    def classify_condition(
        self,
        loading_score: float,
        low_threshold: float,
        high_threshold: float,
    ) -> str:
        """Classify the channel into LOW / MEDIUM / HIGH interference.

        A direct comparison of the measured :meth:`loading_score` against two
        thresholds -- no lookup table, no randomness.
        """
        if loading_score < low_threshold:
            return "LOW"
        if loading_score < high_threshold:
            return "MEDIUM"
        return "HIGH"

    def adaptive_pic_lms(
        self,
        chip_matrix: np.ndarray,
        low_threshold: float = 1.5,
        high_threshold: float = 2.5,
    ) -> tuple[np.ndarray, str, int, float, float]:
        """Adaptive PIC-LMS: pick PIC iterations and LMS step size from measured conditions.

        This does not alter :meth:`iterative_parallel_interference_cancellation`
        or :meth:`adaptive_lms_refinement` -- it is a controller that decides how
        to call them, built entirely from those two existing functions.

        Mechanism:

        1. Take one cheap MMSE-based decision (already computed by
           :meth:`mmse_detect`) and measure the residual interference power it
           leaves behind with :meth:`estimate_interference_power`. This probe
           costs a single pass, not a full PIC run.
        2. Combine that probe with the current user count via
           :meth:`loading_score`, then classify the result against
           ``low_threshold`` / ``high_threshold`` via :meth:`classify_condition`.
        3. Under LOW interference, run fewer PIC iterations and a smaller LMS
           step; under HIGH interference, run more of both. MEDIUM sits between
           the two and matches the existing fixed configuration exactly
           (3 PIC iterations, mu=0.05), so "fixed" is a special case of
           "adaptive tuned for average conditions" rather than an unrelated
           baseline.

        Args:
            chip_matrix: shape (bits, chips), the received (noisy) signal.
            low_threshold: LOW/MEDIUM boundary on the loading score.
            high_threshold: MEDIUM/HIGH boundary on the loading score.

        Returns:
            ``(refined_estimates, condition, iterations_used, mu_used, probe_interference_power)``.
        """
        probe_estimates = np.sign(self.mmse_detect(chip_matrix))
        probe_estimates[probe_estimates == 0] = 1
        probe_interference = self.estimate_interference_power(chip_matrix, probe_estimates)

        score = self.loading_score(probe_interference)
        condition = self.classify_condition(score, low_threshold, high_threshold)

        iterations_by_condition = {"LOW": 1, "MEDIUM": 3, "HIGH": 5}
        mu_by_condition = {"LOW": 0.02, "MEDIUM": 0.05, "HIGH": 0.08}
        iterations = iterations_by_condition[condition]
        mu = mu_by_condition[condition]

        pic_estimates = self.iterative_parallel_interference_cancellation(chip_matrix, iterations=iterations)
        refined = self.adaptive_lms_refinement(chip_matrix, pic_estimates, mu=mu)

        return refined, condition, iterations, mu, probe_interference
