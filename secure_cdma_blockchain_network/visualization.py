"""Visualization routines for CDMA + blockchain research prototype."""

from __future__ import annotations

import os
from typing import Sequence

import matplotlib.pyplot as plt
import numpy as np


def _save(fig, path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def plot_cdma_mixing(clean_signal: np.ndarray, noisy_signal: np.ndarray, out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(clean_signal[:200, 0], label="Mixed (chip0)", alpha=0.8)
    ax.plot(noisy_signal[:200, 0], label="Noisy (chip0)", alpha=0.7)
    ax.set_title("CDMA Signal Mixing (single chip projection)")
    ax.set_xlabel("Bit index")
    ax.set_ylabel("Amplitude")
    ax.legend()
    _save(fig, out_path)


def plot_ber_vs_snr(snrs: Sequence[float], bers: Sequence[float], out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(snrs, bers, marker="o")
    ax.set_title("BER vs SNR")
    ax.set_xlabel("SNR (dB)")
    ax.set_ylabel("BER")
    ax.grid(True, alpha=0.3)
    _save(fig, out_path)


def plot_interference_vs_users(users: Sequence[int], interference: Sequence[float], out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(users, interference, marker="s", color="tab:red")
    ax.set_title("Estimated Interference vs Number of Users")
    ax.set_xlabel("Users")
    ax.set_ylabel("Interference Power")
    ax.grid(True, alpha=0.3)
    _save(fig, out_path)


def plot_throughput_vs_network_size(users: Sequence[int], throughput: Sequence[float], out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(users, throughput, marker="^", color="tab:green")
    ax.set_title("Throughput vs Network Size")
    ax.set_xlabel("Users")
    ax.set_ylabel("Throughput (bits/s)")
    ax.grid(True, alpha=0.3)
    _save(fig, out_path)


def plot_blockchain_latency(users: Sequence[int], latencies: Sequence[float], out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar([str(u) for u in users], latencies, color="tab:purple")
    ax.set_title("Blockchain Latency by Network Load")
    ax.set_xlabel("Users")
    ax.set_ylabel("Latency (s)")
    _save(fig, out_path)


def plot_blockchain_growth(chain_lengths: Sequence[int], out_path: str) -> None:
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(np.arange(len(chain_lengths)), chain_lengths, color="tab:blue")
    ax.set_title("Blockchain Growth Across Nodes")
    ax.set_xlabel("Node ID")
    ax.set_ylabel("Chain Length")
    _save(fig, out_path)
