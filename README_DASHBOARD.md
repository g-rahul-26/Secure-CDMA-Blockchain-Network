# Secure CDMA Blockchain Network - interactive dashboard

A Streamlit + Plotly front end for the research prototype in
`secure_cdma_blockchain_network/`. It runs the real simulator, the real miner and
the real validators; nothing is mocked and nothing is re-implemented.

## Quick start

```bash
pip install -r requirements.txt
streamlit run dashboard_app.py
```

Opens on http://localhost:8501. If `data/` is empty, generate it first:

```bash
python -m secure_cdma_blockchain_network.main --users 5 10 20 50
```

## Layout

```
dashboard_app.py            Streamlit entry point - controls, tabs, layout
dashboard_core/
  theme.py                  Colour tokens and shared Plotly layout
  codes.py                  Walsh + random code families, SNR <-> noise inversion
  pipeline.py               Runs CDMASimulator, captures every intermediate stage
  signing.py                ECDSA / RSA transaction signing (dashboard-layer)
  ledger.py                 Chain loading, Merkle derivation, integrity audits
  live_chain.py             Live mining sessions with per-node vote capture
  analytics.py              experiment_results.json + ledger growth tables
  figures.py                Every Plotly figure
package_dashboard.py        Builds the deployable zip
requirements.txt            Research package + dashboard dependencies
.streamlit/config.toml      Theme and server defaults
```

## The four workspaces

**Transmission lab.** Sliders for active nodes, spreading factor, code family,
SNR or noise power, payload size and seed. The five pipeline stages are
selectable, each with its own view: bit tables, per-user chip waveforms, the
code correlation heatmap, the composite-versus-received overlay, noise variance
against the requested power, and correlator outputs with the decision threshold
marked. An animated figure steps through symbol periods.

**Ledger explorer.** Paginated block cards for any node, from disk or from a
live session. Each card shows index, timestamp, nonce, previous hash, current
hash, the recomputed hash, a derived Merkle root, and pass/fail badges for the
three structural checks.

**Consensus & integrity.** Start a session, submit the last transmission's
payloads as transactions, mine one block or drain the pool. Per-round accept
votes are charted against the quorum line, signatures are verified in a table
with a tamper button, and chain integrity is shown as a node-by-block validity
grid plus a peer topology graph.

**Analytics.** BER vs SNR (from `main.run_snr_sweep` or a live multi-detector
sweep), throughput vs users, MAI vs user count, blockchain latency vs
transaction volume, live latency vs block size, and cumulative ledger growth.

## Design decisions worth knowing

**SNR is a derived control.** `CDMASimulator` takes a `noise_power`, not an SNR.
It reports SNR as `10*log10(mean(codes[0]**2) / noise_power)` — BPSK symbols are
±1, so the signal power depends only on the code row. The slider inverts that
relation exactly, so the reported SNR always equals the requested value. Verified
across both code families, four spreading factors and four SNR levels.

**Walsh length and spreading factor are one parameter.** Each symbol is carried
by exactly one full-length code, so there is no second independent knob to
expose. A length-N Walsh set holds N codes, so the user slider caps at the
spreading factor when Walsh is selected.

**Merkle roots are derived, not stored.** `Block` has no `merkle_root` field; it
commits to its transactions by hashing the full transaction list into the block
digest. The root shown in the explorer is computed for inspection and is not
part of any validated hash. It is labelled as derived in the UI.

**Signatures are a dashboard-layer addition.** `Transaction` has no signature
field and the package performs no public-key signing — its cryptography is
AES-GCM plus SHA-256. The ECDSA P-256 and RSA-2048 PSS keys, signatures and
verification results are genuinely computed, but they wrap the prototype rather
than being part of it. The UI says so.

**Consensus is PoW plus a majority accept round.** That is what
`BlockchainNetwork.mine_and_sync` implements. There is no PBFT phase exchange,
no view change, no Byzantine threshold, and no reputation or stake weighting, so
neither PBFT nor proof-of-trust is reported. `LiveSession.mine_round` reproduces
`mine_and_sync` step for step and records each node's decision on the way
through.

**Live sessions write elsewhere.** `BlockchainNode.add_block` persists on every
accepted block, so sessions use `data/live_session/` and leave the shipped
experiment ledgers untouched.

## A defect found in the existing code

`cdma_simulator.py` computes the interference estimate as:

```python
interference_est = estimator.estimate_interference_power(noisy, 2 * rx_bits_pic - 1)
```

`rx_bits_pic` comes from `bpsk_to_bits`, which returns `uint8`. Under unsigned
arithmetic `2 * 0 - 1` wraps to 255, not -1. Every bit decided as 0 enters the
reconstruction with 255 times the intended magnitude and the wrong sign, so the
residual measures that artefact rather than interference.

For a representative run the reported value is about `6.2e3`; recomputed with
signed decisions it is `4.8e-3`, which sits on the channel noise power — exactly
what an orthogonal code set should give. This propagates into
`interference_power_est` throughout `data/experiment_results.json` and into
`plots/interference_vs_users.png`.

The fix:

```python
interference_est = estimator.estimate_interference_power(
    noisy, 2 * rx_bits_pic.astype(np.int16) - 1
)
```

The dashboard does not apply this to your module. It shows both readings side by
side, because the stored results were generated with the original expression and
silently changing one would make them disagree. Patch `cdma_simulator.py` and
re-run `main.py` to regenerate consistent data.

## Packaging

```bash
python package_dashboard.py                  # source + data + plots
python package_dashboard.py --with-wheels    # vendored wheels for offline install
python package_dashboard.py --skip-data      # code only
python package_dashboard.py --output dist/submission.zip
```

Writes `dist/secure_cdma_dashboard.zip` with the research package, the dashboard
layer, `requirements.txt`, the Streamlit theme and a generated `RUN.md`.
`__pycache__`, `.git` and `data/live_session/` are excluded. With `--with-wheels`
the archive also carries a `vendor/` folder for
`pip install --no-index --find-links vendor -r requirements.txt`; those wheels
are platform and Python-version specific, so build on a host matching the target.

## Verified

- SNR inversion exact to 1e-9 across code families, spreading factors and levels.
- Reconstructed composite and matched-filter decisions asserted equal to the
  simulator's own arrays on every run.
- All 17 shipped blocks across all 5 nodes audit clean; a one-byte nonce change
  is caught.
- ECDSA and RSA signatures verify, and fail after tampering.
- All 22 figures render, including their empty-data paths.
- App loads and every interactive path runs with zero exceptions under
  `streamlit.testing.v1.AppTest`.
