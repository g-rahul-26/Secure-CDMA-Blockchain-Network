"""Visual tokens for the dashboard.

The palette is borrowed from bench oscilloscope channel colouring (CH1 amber,
CH2 cyan, CH3 magenta, CH4 green) because this dashboard is, functionally, a
four-trace instrument: transmitted signal, received signal, error/interference
and ledger state are always on screen together and must stay distinguishable.
"""

from __future__ import annotations

PALETTE: dict[str, str] = {
    # Ground and structure
    "base": "#0F1620",
    "panel": "#16202C",
    "panel_high": "#1D2937",
    "rule": "#2A3846",
    "ink": "#E6EDF3",
    "muted": "#8A9BAE",
    # Signal traces (scope channel convention)
    "tx": "#F2B134",        # CH1 - transmitted / clean composite
    "rx": "#45C2D9",        # CH2 - received / recovered
    "mai": "#E0629B",       # CH3 - interference, error, residual
    "ledger": "#7FBF5F",    # CH4 - blocks, valid state
    # State
    "ok": "#7FBF5F",
    "warn": "#F2B134",
    "fail": "#E5484D",
    "idle": "#5C6E80",
}

#: Ordered trace colours used when plotting one series per user.
USER_CYCLE: list[str] = [
    "#F2B134",
    "#45C2D9",
    "#E0629B",
    "#7FBF5F",
    "#C79BF2",
    "#EF8354",
    "#5BC8AF",
    "#D9D06A",
]


def user_colour(index: int) -> str:
    """Return a stable trace colour for a given user index."""
    return USER_CYCLE[index % len(USER_CYCLE)]


#: Plotly layout defaults shared by every figure in the dashboard.
PLOTLY_LAYOUT: dict = {
    "paper_bgcolor": "rgba(0,0,0,0)",
    "plot_bgcolor": PALETTE["panel"],
    "font": {"color": PALETTE["ink"], "size": 13},
    "margin": {"l": 60, "r": 24, "t": 48, "b": 52},
    "hovermode": "closest",
    "legend": {"bgcolor": "rgba(0,0,0,0)", "orientation": "h", "y": -0.22},
    "xaxis": {"gridcolor": PALETTE["rule"], "zerolinecolor": PALETTE["rule"]},
    "yaxis": {"gridcolor": PALETTE["rule"], "zerolinecolor": PALETTE["rule"]},
}
