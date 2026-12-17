"""Dashboard support layer for the Secure CDMA Blockchain Network prototype.

This package contains no simulation physics and no consensus logic of its own.
Every number it reports is produced by calling the original research modules in
``secure_cdma_blockchain_network``; the code here only:

* generates alternative spreading-code families and feeds them to the simulator,
* converts between the operator-facing SNR control and the simulator's
  ``noise_power`` parameter,
* re-derives per-stage intermediate arrays so the transmission pipeline can be
  drawn stage by stage,
* reads the on-disk ledgers and re-verifies them with the project's own
  ``block_hash`` implementation,
* adds a transaction-signing layer that the core ``Transaction`` dataclass does
  not have (clearly marked as a dashboard-layer addition wherever it surfaces).
"""

from .theme import PALETTE

__all__ = ["PALETTE"]
