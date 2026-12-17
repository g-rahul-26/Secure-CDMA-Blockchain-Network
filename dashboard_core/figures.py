"""Plotly figures. Pure rendering: every function takes numbers produced by
``pipeline.run_pipeline`` / the sweeps and draws them."""

from __future__ import annotations

import plotly.graph_objects as go

from .pipeline import AFTER, BEFORE, RECEIVERS, RunResult
from .theme import PALETTE, PLOTLY_LAYOUT

COLOURS = {
    "Matched filter": PALETTE["mai"],
    "MMSE": "#C79BF2",
    BEFORE: PALETTE["tx"],
    AFTER: PALETTE["rx"],
    "Theory (1 user, no interference)": PALETTE["muted"],
}
BEFORE_LABEL = "Before (fixed PIC-LMS)"
AFTER_LABEL = "After (adaptive PIC-LMS)"


def _fig(title: str, x: str = "", y: str = "", height: int = 380) -> go.Figure:
    f = go.Figure()
    f.update_layout(**PLOTLY_LAYOUT, title=title, height=height)
    f.update_xaxes(title_text=x)
    f.update_yaxes(title_text=y)
    return f


def time_breakdown(run: RunResult) -> go.Figure:
    """Stacked bars: air time + receiver processing, summed over all ARQ rounds."""
    f = _fig("Time to send all packets", "Milliseconds", "", height=260)
    labels = [BEFORE_LABEL, AFTER_LABEL]
    d = [run.delivery[BEFORE], run.delivery[AFTER]]
    f.add_trace(go.Bar(y=labels, x=[x.air_ms for x in d], name="Air time", orientation="h",
                       marker_color=PALETTE["idle"], hovertemplate="%{x:.2f} ms<extra>Air time</extra>"))
    f.add_trace(go.Bar(y=labels, x=[x.rx_ms for x in d], name="Receiver processing", orientation="h",
                       marker_color=[PALETTE["tx"], PALETTE["rx"]],
                       hovertemplate="%{x:.2f} ms<extra>Receiver processing</extra>"))
    f.update_layout(barmode="stack", legend={"orientation": "h", "y": -0.35})
    f.update_yaxes(autorange="reversed")
    return f


def ber_vs_ebn0(sweep: dict) -> go.Figure:
    f = _fig("Bit error rate vs Eb/N0", "Eb/N0 (dB)", "Bit error rate (log)", height=420)
    theory = "Theory (1 user, no interference)"
    f.add_trace(go.Scatter(x=sweep["ebn0_db"], y=sweep[theory], name="Theoretical limit (1 user)",
                           mode="lines", line={"color": COLOURS[theory], "dash": "dash", "width": 2}))
    for name in RECEIVERS:
        # Zero-error points cannot be drawn on a log axis; leave them as gaps
        # rather than pretending BER hit some tiny value.
        ys = [v if v > 0 else None for v in sweep[name]]
        wide = name == BEFORE  # drawn wider so it stays visible when Adaptive overlaps it
        f.add_trace(go.Scatter(x=sweep["ebn0_db"], y=ys, name=name, mode="lines+markers",
                               line={"color": COLOURS[name], "width": 6 if wide else 2.2,
                                     "dash": "dot" if name == AFTER else None},
                               marker={"size": 11 if wide else 7}, opacity=0.8 if wide else 1,
                               customdata=sweep[name + " errors"],
                               hovertemplate="Eb/N0 %{x} dB<br>BER %{y:.2e}<br>%{customdata} bit errors<extra>"
                               + name + "</extra>"))
    f.update_yaxes(type="log", exponentformat="power")
    return f


def before_after_vs_users(sweep: dict, key: str, title: str, y: str, log: bool = False) -> go.Figure:
    f = _fig(title, "Active users", y, height=340)
    for label, prefix, colour, dash in ((BEFORE_LABEL, "before", PALETTE["tx"], None),
                                        (AFTER_LABEL, "after", PALETTE["rx"], "dot")):
        vals = sweep[f"{prefix}_{key}"]
        if log:
            vals = [v if v > 0 else None for v in vals]
        f.add_trace(go.Scatter(x=sweep["users"], y=vals, name=label, mode="lines+markers",
                               line={"color": colour, "width": 2.4, "dash": dash}, marker={"size": 8},
                               text=sweep["condition"],
                               hovertemplate="%{x} users<br>%{y:.4g}<br>Interference: %{text}<extra>"
                               + label + "</extra>"))
    if log:
        f.update_yaxes(type="log", exponentformat="power")
    return f
