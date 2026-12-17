# Deliverables checklist

Each item from the brief, and where it lives. Nothing below is a placeholder;
every file listed executes and was tested.

## 1. Interactive CDMA packet transmission simulation

| Requested | Where | Notes |
| --- | --- | --- |
| Number of Active Nodes (N) | `dashboard_app.sidebar_controls` | Slider, 1..64 (capped at the spreading factor for Walsh) |
| SNR (dB) | `dashboard_app.sidebar_controls`, `dashboard_core/codes.noise_power_for_snr` | Inverts the simulator's own SNR definition, so the reported SNR always equals the requested value |
| Walsh Code Length | `dashboard_app.sidebar_controls` | Same control as spreading factor — see "Deviations" below |
| Spreading Factor | `dashboard_app.sidebar_controls` | 8 / 16 / 32 / 64 / 128 / 256 |
| Channel Noise / Interference | `dashboard_app.sidebar_controls` | Radio switch: drive the channel by SNR or by raw noise power |
| Stage 1 — data bit generation | `render_transmission`, stage "Data bits" | Bit table per user + payload digests |
| Stage 2 — Walsh code spreading | stage "Code spreading" | Per-user chip waveforms + code correlation heatmap |
| Stage 3 — composite mixing | stage "Composite mixing" | Per-user chips over the summed composite |
| Stage 4 — channel noise | stage "Channel noise" | Clean vs noisy overlay, measured variance vs requested power |
| Stage 5 — despread & recover | stage "Despread & recover" | Correlator bars with decision threshold, per-user BER, bit-error map |
| Animated flow representation | `figures.pipeline_flow`, `figures.animated_transmission` | Stage strip highlights the active stage; the waveform figure has play/pause and a frame slider over symbol periods |
| Individual user chips | `figures.user_chip_waveforms` | |
| Composite transmitted signal | `figures.composite_waveform` | |
| Despread output signals | `figures.despread_output` | Soft correlator values before the sign decision |

## 2. Blockchain ledger & network explorer

| Requested | Where | Notes |
| --- | --- | --- |
| Block cards across node_0..node_4 | `render_ledger` | Paginated, newest-first toggle, from disk or a live session |
| Block Index | `ledger.BlockAudit.index` | |
| Timestamp | `ledger.BlockAudit.timestamp` | Genesis shown as "fixed t=0" — it is 0.0 by design |
| Nonce | `ledger.BlockAudit.nonce` | |
| Previous Hash | `ledger.BlockAudit.previous_hash` | |
| Current Hash | `ledger.BlockAudit.stored_hash` | Shown alongside the independently recomputed digest |
| Merkle Root | `ledger.merkle_root` | **Derived by the dashboard** — labelled as such in the UI |
| Pending transaction pool | `render_consensus` | Live pool count + per-round transaction tables |
| Signature verification (RSA/ECC) | `dashboard_core/signing.py` | Real ECDSA P-256 and RSA-2048 PSS, with a tamper button that flips verification to False. **Dashboard-layer addition** |
| Consensus rounds | `live_chain.mine_round`, `figures.consensus_rounds` | PoW + majority accept round with per-node votes charted against the quorum line |
| Chain integrity inspector | `ledger.audit_chain`, `figures.integrity_matrix` | Three checks per block: digest reproduces, links to parent, meets PoW target |
| Node synchronisation status | `ledger.network_sync`, `figures.network_topology` | Height, tip hash, first divergence point, invalid-block count per node |

## 3. Performance metrics & analytics suite

| Requested | Where | Source |
| --- | --- | --- |
| Loads `data/experiment_results.json` | `analytics.load_results`, `analytics.runs_frame` | Cached, with a sidebar reload button |
| BER vs SNR (dB) | `figures.ber_vs_snr` | Two sources: `main.run_snr_sweep`, or a live dashboard sweep covering all three detectors |
| Throughput vs number of users | `figures.throughput_vs_users` | kbps / Mbps toggle |
| MAI vs user count | `figures.interference_vs_users`, `figures.mai_sweep` | Stored records plus a live sweep showing reported and corrected estimates |
| Blockchain latency vs block size / tx volume | `figures.latency_vs_users`, `figures.latency_vs_block_size` | Stored records plus latency measured live during mining |
| Cumulative block generation & ledger growth | `figures.ledger_growth`, `figures.node_heights`, `figures.block_size_profile` | Built from the node chain files |

All charts are interactive Plotly figures, not the static PNGs in `plots/`.

## 4. Code structure & deliverables

| Requested | Where |
| --- | --- |
| Clean, modular, documented, zero pseudo-code | `dashboard_core/` — 8 modules, every public function has an Args/Returns docstring |
| `dashboard_app.py` importing directly from the research package | Yes — `cdma_simulator`, `signal_processing`, `interference_estimator`, `encryption_module`, `transaction_pool`, `consensus_mechanism`, `blockchain_node`, `blockchain_network`, `performance_metrics`, `main` |
| Updated `requirements.txt` | Root `requirements.txt` — streamlit, plotly, networkx, matplotlib, numpy, pandas, scipy, cryptography, flask |
| Zip packaging script | `package_dashboard.py` — `--with-wheels`, `--skip-data`, `--output`, `--compresslevel` |

## Deviations from the brief, and why

Three requested items describe things the codebase does not contain. Rather than
fake them, the dashboard implements what is real and labels the gap in its Notes
tab.

1. **Walsh Code Length and Spreading Factor as separate controls.** In this
   codebase they are one quantity: each symbol is carried by exactly one
   full-length code, so `len(code) == chips per symbol`. Two sliders would mean
   one of them did nothing. One control sets both, and a length-N Walsh set holds
   N codes, so the user count caps at the spreading factor.

2. **Merkle Root as a block field.** `Block` has no `merkle_root`. It commits to
   its transactions by hashing the full transaction list into the block digest —
   a valid commitment, but not a Merkle one. The root shown is computed by the
   dashboard for inspection and no stored hash depends on it.

3. **PBFT / Proof-of-Trust.** Neither exists in the codebase: there is no
   pre-prepare/prepare/commit exchange, no view change, no Byzantine threshold,
   and no reputation or stake weighting. What runs is proof-of-work followed by a
   simple-majority accept round, which is what the dashboard reports.

Transaction signing is the one place the dashboard adds real functionality the
package lacks. `Transaction` has no signature field and the package does no
public-key signing, so `dashboard_core/signing.py` genuinely generates keys,
signs and verifies — but it wraps the prototype rather than being part of it, and
the UI says so wherever signatures appear.

## Bug found in the existing code

`cdma_simulator.py` passes `2 * rx_bits_pic - 1` to the interference estimator.
`rx_bits_pic` is `uint8`, so `2 * 0 - 1` wraps to 255 instead of -1, inflating
every MAI figure by roughly five orders of magnitude. Details and the one-line
fix are in `README_DASHBOARD.md` and in the dashboard's Notes tab. The research
module is left unmodified so it stays consistent with the stored results.

## Test evidence

- SNR inversion exact to 1e-9 across both code families, four spreading factors, four levels.
- Reconstructed composite and matched-filter decisions asserted equal to the simulator's arrays on every run.
- All 17 blocks across all 5 shipped nodes audit clean; a one-byte nonce change is detected.
- ECDSA and RSA signatures verify and fail after tampering.
- All 22 Plotly figures render, including empty-data paths.
- Zero exceptions loading the app and driving every interactive path under `streamlit.testing.v1.AppTest`, both in-tree and from a clean extraction of the archive.
