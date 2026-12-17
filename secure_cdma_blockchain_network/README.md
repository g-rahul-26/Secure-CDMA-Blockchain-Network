# Secure Big Data Transmission Using CDMA Interference Estimation in Blockchain Communication Networks

This research prototype simulates secure wireless multi-user communication using CDMA and decentralized blockchain verification.

## Implemented modules

- `cdma_simulator.py`: multi-user CDMA spread-spectrum transmission, noise injection, despreading, BER/SNR/SIR.
- `interference_estimator.py`: MMSE detection, iterative parallel interference cancellation (PIC), adaptive LMS refinement.
- `signal_processing.py`: bit/symbol conversion, spreading code generation, AWGN.
- `encryption_module.py`: AES-GCM packet encryption/decryption.
- `transaction_pool.py`: transaction queue.
- `consensus_mechanism.py`: SHA-256 hashing and PoW mining.
- `blockchain_node.py`: node-local ledger, block validation/storage.
- `blockchain_network.py`: decentralized mining, broadcast, conflict resolution.
- `performance_metrics.py`: throughput and aggregate summary metrics.
- `visualization.py`: BER/SNR, interference, throughput, latency, blockchain growth plots.
- `main.py`: full experiment pipeline and optional Flask dashboard.

## Run

```bash
python -m secure_cdma_blockchain_network.main --users 5 10 20 50
```

Outputs:

- `data/experiment_results.json`
- `data/node_*_chain.json`
- `plots/*.png`

Optional dashboard:

```bash
python -m secure_cdma_blockchain_network.main --dashboard
```

Dashboard routes:

- `/stats`
- `/chains`
