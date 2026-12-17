"""Entry point for secure CDMA + blockchain communication research prototype."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from dataclasses import asdict

import numpy as np

from .blockchain_network import BlockchainNetwork
from .cdma_simulator import CDMASimulator
from .encryption_module import AESEncryptor
from .performance_metrics import summarize_metric, throughput_bps
from .transaction_pool import Transaction
from .visualization import (
    plot_ber_vs_snr,
    plot_blockchain_growth,
    plot_blockchain_latency,
    plot_cdma_mixing,
    plot_interference_vs_users,
    plot_throughput_vs_network_size,
)


def run_snr_sweep(num_users: int = 10, packet_bytes: int = 32,
                   noise_levels: list[float] | None = None) -> tuple[list[float], list[float]]:
    """Sweep noise power at a fixed user count to produce a genuine BER-vs-SNR curve.

    The main user-count experiment holds noise_power fixed, so it was never a
    valid source for a BER-vs-SNR plot -- SNR needs its own independent sweep,
    with everything else (user count, codes) held constant.
    """
    if noise_levels is None:
        noise_levels = [1.0, 0.5, 0.25, 0.1, 0.05, 0.02]
    rng = np.random.default_rng(123)
    payloads = {uid: rng.integers(0, 256, size=packet_bytes, dtype=np.uint8).tobytes() for uid in range(num_users)}

    snrs, bers = [], []
    for noise_power in noise_levels:
        sim = CDMASimulator(num_users=num_users, spreading_factor=64, noise_power=noise_power, seed=7)
        result = sim.run(payloads)
        snrs.append(result.snr_db)
        bers.append(result.ber_pic)
    return snrs, bers


def run_experiment(user_counts: list[int], packet_bytes: int = 32, storage_dir: str = "data") -> dict:
    rng = np.random.default_rng(42)
    encryptor = AESEncryptor()
    network = BlockchainNetwork(num_nodes=5, storage_dir=storage_dir, difficulty=3)

    snr_list, ber_list = [], []
    interference_list, throughput_list, latency_list = [], [], []
    results = []

    for num_users in user_counts:
        payloads = {}
        tx_records = []
        for uid in range(num_users):
            plain = rng.integers(0, 256, size=packet_bytes, dtype=np.uint8).tobytes()
            packet = encryptor.encrypt(uid, plain)
            recovered = encryptor.decrypt(packet)
            assert recovered == plain, "AES verification failed"
            combined = packet.nonce + packet.ciphertext
            payloads[uid] = combined
            tx_records.append((uid, packet))

        sim = CDMASimulator(num_users=num_users, spreading_factor=64, noise_power=0.2, seed=7)
        start = time.perf_counter()
        sim_result = sim.run(payloads)
        comm_elapsed = time.perf_counter() - start

        integrity_status = (sim_result.ber_pic < 0.2)
        for uid, packet in tx_records:
            h = hashlib.sha256(packet.ciphertext).hexdigest()
            tx = Transaction(
                user_id=uid,
                encrypted_data_hash=h,
                timestamp=time.time(),
                integrity_ok=integrity_status,
            )
            network.broadcast_transaction(tx)

        mined = 0
        mining_latencies = []
        while len(network.pool) > 0:
            block, latency = network.mine_and_sync(max_txs_per_block=6)
            if block is not None:
                mined += 1
                mining_latencies.append(latency)

        total_bits = sim_result.tx_bits.size

        snr_list.append(sim_result.snr_db)
        ber_list.append(sim_result.ber_pic)
        interference_list.append(sim_result.interference_power_est)
        throughput_list.append(throughput_bps(total_bits, comm_elapsed))
        latency_list.append(float(np.mean(mining_latencies) if mining_latencies else 0.0))

        results.append(
            {
                "users": num_users,
                "snr_db": sim_result.snr_db,
                "sir_db": sim_result.sir_db,
                "ber_mf": sim_result.ber_mf,
                "ber_mmse": sim_result.ber_mmse,
                "ber_pic": sim_result.ber_pic,
                "interference_power_est": sim_result.interference_power_est,
                "throughput_bps": throughput_list[-1],
                "avg_blockchain_latency_sec": latency_list[-1],
                "blocks_mined": mined,
            }
        )

        if num_users == user_counts[0]:
            plot_cdma_mixing(sim_result.mixed_signal, sim_result.noisy_signal, "plots/cdma_signal_mixing.png")

    chain_lengths = network.chain_lengths()
    snr_sweep, ber_sweep = run_snr_sweep(packet_bytes=packet_bytes)
    plot_ber_vs_snr(snr_sweep, ber_sweep, "plots/ber_vs_snr.png")
    plot_interference_vs_users(user_counts, interference_list, "plots/interference_vs_users.png")
    plot_throughput_vs_network_size(user_counts, throughput_list, "plots/throughput_vs_users.png")
    plot_blockchain_latency(user_counts, latency_list, "plots/blockchain_latency.png")
    plot_blockchain_growth(chain_lengths, "plots/blockchain_growth.png")

    output = {
        "runs": results,
        "summary": {
            "ber_pic": summarize_metric(ber_list),
            "throughput_bps": summarize_metric(throughput_list),
            "latency_sec": summarize_metric(latency_list),
        },
    }

    os.makedirs(storage_dir, exist_ok=True)
    with open(os.path.join(storage_dir, "experiment_results.json"), "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    return output


def create_dashboard(storage_dir: str = "data"):
    from flask import Flask, jsonify

    app = Flask(__name__)

    @app.route("/")
    def index():
        return (
            "<h2>Secure CDMA Blockchain Dashboard</h2>"
            "<ul>"
            "<li><a href='/stats'>/stats</a></li>"
            "<li><a href='/chains'>/chains</a></li>"
            "</ul>"
        )

    @app.route("/stats")
    def stats():
        path = os.path.join(storage_dir, "experiment_results.json")
        if not os.path.exists(path):
            return jsonify({"error": "Run simulation first"}), 404
        with open(path, "r", encoding="utf-8") as f:
            return jsonify(json.load(f))

    @app.route("/chains")
    def chains():
        ledgers = {}
        for name in os.listdir(storage_dir):
            if name.startswith("node_") and name.endswith("_chain.json"):
                with open(os.path.join(storage_dir, name), "r", encoding="utf-8") as f:
                    ledgers[name] = json.load(f)[-5:]
        return jsonify(ledgers)

    return app


def main():
    parser = argparse.ArgumentParser(description="Secure CDMA + Blockchain research prototype")
    parser.add_argument("--users", nargs="+", type=int, default=[5, 10, 20, 50])
    parser.add_argument("--packet-bytes", type=int, default=32)
    parser.add_argument("--storage-dir", type=str, default="data")
    parser.add_argument("--dashboard", action="store_true", help="Run Flask dashboard after simulation")
    args = parser.parse_args()

    results = run_experiment(args.users, packet_bytes=args.packet_bytes, storage_dir=args.storage_dir)
    print(json.dumps(results, indent=2))

    if args.dashboard:
        app = create_dashboard(args.storage_dir)
        app.run(host="0.0.0.0", port=8000, debug=False)


if __name__ == "__main__":
    main()
