# Running the Secure CDMA Blockchain Network dashboard

Built 2026-09-02 09:06 UTC with Python 3.12.

## 1. Install

With network access:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```



## 2. Start the dashboard

```bash
streamlit run dashboard_app.py
```

It opens on http://localhost:8501.

## 3. Regenerate the experiment data (optional)

The archive ships the experiment output already. To rebuild it:

```bash
python -m secure_cdma_blockchain_network.main --users 5 10 20 50
```

That rewrites `data/experiment_results.json`, `data/node_*_chain.json` and the
PNGs in `plots/`. The dashboard does not read these files: every number it shows
comes from the run started with its "Run simulation" button.

Live mining sessions started from the dashboard write to `data/live_session/`
and never modify the shipped ledgers.
