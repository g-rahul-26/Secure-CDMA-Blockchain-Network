"""Secure CDMA Blockchain Network - dashboard.

Run with::

    streamlit run dashboard_app.py

Every number on screen comes from the run triggered by the "Run simulation"
button (``dashboard_core.pipeline.run_pipeline``). Nothing is loaded from old
result files and nothing is generated for display only.
"""

from __future__ import annotations

import os
import sys
from dataclasses import asdict

import pandas as pd
import streamlit as st

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dashboard_core import figures, ledger  # noqa: E402
from dashboard_core.live_chain import LiveSession  # noqa: E402
from dashboard_core.pipeline import (  # noqa: E402
    AFTER,
    BEFORE,
    RECEIVERS,
    PipelineConfig,
    RunResult,
    sweep_ebn0,
    sweep_users,
    run_pipeline,
)
from dashboard_core.theme import PALETTE  # noqa: E402

CODE_OPTIONS = {"Random codes": "Random bipolar", "Walsh codes (orthogonal)": "Walsh-Hadamard (orthogonal)"}
SESSION_DIR = os.path.join(PROJECT_ROOT, "data", "live_session")

st.set_page_config(page_title="Secure CDMA Blockchain Network", layout="wide")

st.markdown(
    f"""
    <style>
      div[data-testid="stMetric"] {{
          background: {PALETTE['panel']}; border: 1px solid {PALETTE['rule']};
          border-radius: 6px; padding: 12px 14px;
      }}
      .side {{ border-radius: 8px; padding: 14px 16px 4px 16px; margin-bottom: 8px;
               background: {PALETTE['panel']}; }}
      .before {{ border-top: 4px solid {PALETTE['tx']}; }}
      .after  {{ border-top: 4px solid {PALETTE['rx']}; }}
      .side h4 {{ margin: 0 0 2px 0; }}
      .side p  {{ color: {PALETTE['muted']}; font-size: 0.88rem; margin: 0 0 8px 0; }}
    </style>
    """,
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------- helpers --


def fmt_ms(ms: float) -> str:
    return f"{ms:.1f} ms" if ms >= 1 else f"{ms * 1000:.0f} µs"


def fmt_ber(ber: float, errors: int, bits: int) -> str:
    if errors == 0:
        return f"< {3 / bits:.1e}"
    return f"{ber:.2e}" if ber < 0.001 else f"{ber:.4f}"


def fmt_sir(sir_db: float) -> str:
    return "∞ (orthogonal)" if sir_db > 100 else f"{sir_db:.1f} dB"


# ----------------------------------------------------------------- sidebar --


def sidebar() -> tuple[PipelineConfig, bool]:
    st.sidebar.header("Simulation settings")
    users = st.sidebar.slider("Active users", 1, 32, 12)
    ebn0 = st.sidebar.slider(
        "Channel quality, Eb/N0 (dB)", 0.0, 12.0, 8.0, step=0.5,
        help="Energy per bit over noise density. Higher means a cleaner channel. "
             "This is the standard x-axis for BER curves.",
    )
    code_label = st.sidebar.radio(
        "Spreading codes", list(CODE_OPTIONS),
        help="Random codes overlap, so users interfere with each other (the case adaptive "
             "cancellation is for). Walsh codes are perfectly orthogonal, so there is no "
             "interference to cancel.",
    )
    with st.sidebar.expander("More settings"):
        sf = st.select_slider("Spreading factor (chips per bit)", [16, 32, 64], value=32)
        packet = st.select_slider("Message size per user (bytes)", [16, 32, 64], value=32)
        seed = st.number_input("Random seed", 0, 9999, 7)

    config = PipelineConfig(
        num_users=int(users), spreading_factor=int(sf), code_family=CODE_OPTIONS[code_label],
        ebn0_db=float(ebn0), packet_bytes=int(packet), seed=int(seed),
    )
    valid = not (config.code_family.startswith("Walsh") and users > sf)
    if not valid:
        st.sidebar.error(f"Walsh codes of length {sf} support at most {sf} users.")
    clicked = st.sidebar.button("Run simulation", type="primary", width="stretch", disabled=not valid)
    return config, clicked


# ------------------------------------------------------------- results tab --


def side_panel(run: RunResult, name: str) -> None:
    rr = run.receivers[name]
    dl = run.delivery[name]
    k = run.config.num_users
    first_ok = sum(rr.delivered_first.values())
    if name == BEFORE:
        css, title, sub = "before", "Before: fixed PIC-LMS", "Always 3 PIC iterations, LMS step 0.05"
    else:
        css, title = "after", "After: adaptive PIC-LMS"
        sub = (f"Measured {run.adaptive_condition} interference, so it used "
               f"{run.adaptive_iterations} PIC iteration{'s' if run.adaptive_iterations != 1 else ''}, "
               f"LMS step {run.adaptive_mu}")
    st.markdown(f'<div class="side {css}"><h4>{title}</h4><p>{sub}</p></div>', unsafe_allow_html=True)

    a, b = st.columns(2)
    a.metric("Bit error rate", fmt_ber(rr.ber, rr.bit_errors, rr.bits_total),
             help=f"{rr.bit_errors} wrong bits out of {rr.bits_total} sent")
    b.metric("Delivered on 1st try", f"{first_ok} / {k}",
             help="A packet counts as delivered only if it decrypts: the AES-GCM tag fails on any bit error.")
    a, b = st.columns(2)
    a.metric("Receiver processing", fmt_ms(run.rx_time_ms[name]),
             help="Median of several timed runs on the same received signal (first transmission).")
    total = fmt_ms(dl.total_ms) if not dl.failed_users else f"{fmt_ms(dl.total_ms)}*"
    b.metric("Total time to send all data", total,
             help=f"{len(dl.rounds)} round(s), {dl.transmissions} packet transmissions. "
                  "Air time + receiver processing, summed over every retransmission round.")


def render_results(run: RunResult) -> None:
    c = run.config
    top = st.columns(4)
    top[0].metric("Active users", c.num_users)
    top[1].metric("Eb/N0", f"{c.ebn0_db:.1f} dB", help=f"Per-chip SNR reported by the simulator: {run.chip_snr_db:.1f} dB")
    top[2].metric("Interference detected", run.adaptive_condition,
                  help=f"Adaptive controller's probe measured {run.adaptive_probe:.4f} residual power "
                       f"against noise power {run.noise_power:.4f}.")
    top[3].metric("Signal-to-interference", fmt_sir(run.sir_db))

    st.subheader("Before vs after adaptive interference cancellation")
    st.caption("Same users, same encrypted packets, same received signal. Only the receiver changes.")
    left, right = st.columns(2)
    with left:
        side_panel(run, BEFORE)
    with right:
        side_panel(run, AFTER)

    b, a = run.delivery[BEFORE], run.delivery[AFTER]
    rb, ra = run.receivers[BEFORE], run.receivers[AFTER]
    diff_total = a.total_ms - b.total_ms
    diff_rx = run.rx_time_ms[AFTER] - run.rx_time_ms[BEFORE]
    pct = 100 * diff_total / b.total_ms if b.total_ms else 0.0

    st.markdown("##### Difference")
    d = st.columns(3)
    d[0].metric("Time to send all data", fmt_ms(a.total_ms), delta=f"{diff_total:+.1f} ms ({pct:+.0f}%)",
                delta_color="inverse")
    d[1].metric("Receiver processing (1st try)", fmt_ms(run.rx_time_ms[AFTER]), delta=f"{diff_rx:+.1f} ms",
                delta_color="inverse")
    err_diff = ra.bit_errors - rb.bit_errors
    d[2].metric("Bit errors", ra.bit_errors,
                delta=f"{err_diff:+d}" if err_diff else "no change",
                delta_color="inverse" if err_diff else "off")

    if a.failed_users or b.failed_users:
        st.warning(
            f"* Some packets were still not delivered after {c.max_rounds} rounds "
            f"(before: {len(b.failed_users)}, after: {len(a.failed_users)}). The channel is too noisy "
            "for this load; try a higher Eb/N0 or fewer users."
        )

    st.plotly_chart(figures.time_breakdown(run), config={"displayModeBar": False})

    with st.expander("Retransmission rounds"):
        rows = []
        for label, dl in (("Before", b), ("After", a)):
            for r in dl.rounds:
                rows.append({"receiver": label, "round": r.round, "packets sent": r.users_sent,
                             "delivered": r.delivered, "air time (ms)": round(r.air_ms, 2),
                             "processing (ms)": round(r.rx_ms, 2)})
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption(
            f"Air time per round = {run.bits_per_user} bits × {c.spreading_factor} chips ÷ "
            f"{c.chip_rate_mcps} Mchip/s (WCDMA chip rate). All users transmit at the same time, "
            "so a round costs the same air time however many users are in it. Retransmissions use "
            "a fresh noise realisation."
        )

    st.subheader("Sanity check")
    rows = [{"receiver": "Theoretical limit (1 user, no interference)", "bit errors": "",
             "BER": f"{run.theory_ber:.2e}", "delivered on 1st try": ""}]
    for name in RECEIVERS:
        rr = run.receivers[name]
        rows.append({"receiver": name, "bit errors": f"{rr.bit_errors} / {rr.bits_total}",
                     "BER": fmt_ber(rr.ber, rr.bit_errors, rr.bits_total),
                     "delivered on 1st try": f"{sum(rr.delivered_first.values())} / {c.num_users}"})
    st.dataframe(pd.DataFrame(rows), hide_index=True)

    if run.warnings:
        for w in run.warnings:
            st.error(w)
    else:
        st.success(
            "No receiver beats the single-user theoretical limit, and the measured noise variance "
            f"({run.measured_noise_var:.4f}) matches the requested value ({run.noise_power:.4f})."
        )
    if any(rr.bit_errors == 0 for rr in run.receivers.values()):
        st.caption(
            "Zero errors is shown as '< 3/N', the 95% upper bound, because a finite run can only show "
            "that the BER is below that level, not that it is zero."
        )


# -------------------------------------------------------------- sweeps tab --


def render_sweeps(config: PipelineConfig) -> None:
    st.caption("Sweeps re-run the full simulation at each point with the settings in the sidebar.")
    if st.button("Run sweeps", type="primary"):
        with st.spinner("Sweeping Eb/N0 and user count. This takes up to a minute..."):
            st.session_state["sweep"] = {
                "config": asdict(config),
                "ebn0": sweep_ebn0(config, [0, 2, 4, 6, 8, 10]),
                "users": sweep_users(
                    config,
                    [k for k in (2, 4, 8, 12, 16, 20, 24, 28, 32)
                     if not (config.code_family.startswith("Walsh") and k > config.spreading_factor)],
                ),
            }
    sweep = st.session_state.get("sweep")
    if not sweep:
        st.info("Press Run sweeps to generate the curves.")
        return
    if sweep["config"] != asdict(config):
        st.info("These curves are from earlier settings. Press Run sweeps to refresh.")

    st.plotly_chart(figures.ber_vs_ebn0(sweep["ebn0"]))
    st.caption(
        f"{sweep['ebn0']['bits']} bits per point at "
        f"{sweep['config']['num_users']} users. The dashed line is the best any receiver can do. "
        "Points with zero errors are left out rather than drawn at a made-up value."
    )

    u = sweep["users"]
    left, right = st.columns(2)
    with left:
        st.plotly_chart(figures.before_after_vs_users(u, "total_ms", "Time to send all data", "ms"))
    with right:
        st.plotly_chart(figures.before_after_vs_users(u, "ber", "Bit error rate", "BER (log)", log=True))
    table = pd.DataFrame({
        "users": u["users"], "interference": u["condition"], "adaptive iterations": u["iterations"],
        "BER before": [f"{v:.2e}" for v in u["before_ber"]], "BER after": [f"{v:.2e}" for v in u["after_ber"]],
        "processing before (ms)": [round(v, 1) for v in u["before_ms"]],
        "processing after (ms)": [round(v, 1) for v in u["after_ms"]],
        "total time before (ms)": [round(v, 1) for v in u["before_total_ms"]],
        "total time after (ms)": [round(v, 1) for v in u["after_total_ms"]],
    })
    st.dataframe(table, hide_index=True)


# ---------------------------------------------------------- blockchain tab --


def render_blockchain(run: RunResult) -> None:
    st.caption(
        "Each user's packet becomes a transaction: SHA-256 of the encrypted packet, marked "
        "integrity OK only if the adaptive receiver delivered it (AES-GCM tag verified). "
        "Blocks are mined with proof-of-work and accepted by majority vote across 5 nodes."
    )
    a, b = st.columns([1, 1])
    record = a.button("Record this run on the blockchain", type="primary", width="stretch")
    if b.button("Reset blockchain", width="stretch"):
        st.session_state.pop("live", None)

    if record:
        live = st.session_state.get("live") or LiveSession(num_nodes=5, difficulty=3, storage_dir=SESSION_DIR)
        delivered = set(run.delivery[AFTER].delivered_users)
        payloads = run.payloads
        with st.spinner("Mining..."):
            live.submit_from_payloads(
                payloads, integrity_ok=False, sign=False,
                integrity_by_user={u: (u in delivered) for u in payloads},
            )
            live.mine_all(max_txs_per_block=6)
        st.session_state["live"] = live

    live: LiveSession | None = st.session_state.get("live")
    if live is None or not live.rounds:
        st.info("Press Record to put the current run on the chain.")
        return

    chains = live.chains_as_dicts()
    sync = ledger.network_sync(chains, live.difficulty)
    audits = ledger.audit_chain(chains[0], live.difficulty)
    all_valid = all(not v for v in sync.invalid_blocks.values())
    lat = pd.DataFrame(live.latency_table())

    m = st.columns(4)
    m[0].metric("Blocks (incl. genesis)", len(chains[0]))
    m[1].metric("Nodes in sync", "Yes" if sync.in_sync else "No")
    m[2].metric("All blocks valid", "Yes" if all_valid else "No")
    m[3].metric("Avg mining + consensus", fmt_ms(float(lat["round_latency_ms"].mean())))

    rows = [{"block": au.index, "transactions": au.tx_count, "hash": au.stored_hash[:20] + "…",
             "previous hash": au.previous_hash[:20] + "…", "valid": au.valid} for au in audits]
    st.dataframe(pd.DataFrame(rows[::-1]), hide_index=True)
    with st.expander("Transactions"):
        st.dataframe(pd.DataFrame(ledger.flatten_transactions(chains[0])), hide_index=True)


# ------------------------------------------------------------------- notes --


def render_notes() -> None:
    st.markdown(
        """
**What each number is**

- **Bit error rate**: wrong bits ÷ bits sent, counted from the actual run.
- **Delivered**: the recovered bytes are decrypted with AES-GCM. One wrong bit breaks the tag, so this is a real integrity check.
- **Receiver processing**: wall-clock time of the fixed or adaptive receiver on the same received signal, median of several runs, checked to give the same bits as the simulator.
- **Time to send all data**: failed packets are re-sent until they decrypt. Total = air time + processing, over all rounds.
- AES keys and nonces are generated fresh on every run, exactly as in the project, so the exact error counts move a little between runs with the same settings. That is real variation, not display noise.
- **Theoretical limit**: single-user BPSK in noise, Q(√(2·Eb/N0)). A multi-user receiver can match it but never beat it.

**Why the old numbers looked too good, and what was fixed**

1. *The SNR slider was per-chip SNR.* With 32 chips per bit, "6 dB" was really about 21 dB Eb/N0, a very clean channel, so every detector showed BER 0. The slider is now Eb/N0, and the theoretical limit is shown next to the results.
2. *The default codes were orthogonal Walsh codes.* They cause no interference at all, so there was nothing to cancel and SIR showed 120 dB (a divide-by-zero floor). The default is now random codes (the project's own generator); SIR shows ∞ for Walsh.
3. *LMS refinement undid PIC* (`interference_estimator.adaptive_lms_refinement`). Its final decision was a plain matched filter, so PIC + LMS ended up near matched-filter BER, and the un-normalised step diverged at high load (BER ~0.4–0.57). The step is now normalised and the decision keeps the PIC cancellation. Same function, same μ values.
4. *MAI estimate in the thousands* (`cdma_simulator.py`). `2 * rx_bits - 1` on uint8 turned 0 into 255. Now cast to signed first.
5. *SIR ignored the number of users*: it averaged |correlation| per pair instead of summing interference power over all interferers.
6. *"Throughput" was bits ÷ Python run time*, which measures CPU speed, not the link. It is replaced by time to send, which uses air time plus measured processing.
7. *Delivery used a batch rule "BER < 0.2 means OK"*, so packets with 19% wrong bits were marked valid on the blockchain. Each packet is now checked with its own AES-GCM tag.
        """
    )


# -------------------------------------------------------------------- main --


def main() -> None:
    config, clicked = sidebar()
    st.title("Secure CDMA Blockchain Network")

    if clicked or "run" not in st.session_state:
        with st.spinner("Running transmission, decryption and retransmissions..."):
            st.session_state["run"] = run_pipeline(config)
    run: RunResult = st.session_state["run"]

    if asdict(run.config) != asdict(config):
        st.info("Settings changed. Press **Run simulation** in the sidebar to update. "
                "Results below are from the previous run.")

    tabs = st.tabs(["Results", "Sweeps", "Blockchain", "About the numbers"])
    with tabs[0]:
        render_results(run)
    with tabs[1]:
        render_sweeps(config)
    with tabs[2]:
        render_blockchain(run)
    with tabs[3]:
        render_notes()


main()
