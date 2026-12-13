"""Dark "quant dashboard" chart theme for ALFRED's tennis reports.

Colors were checked with the dataviz palette validator on the #0B0E11 background:
- SERIES (blue, amber, magenta) passes every check, all pairs, for up to 3 lines on one chart.
  More than 3 series -> small multiples (one panel each), never a 4th color.
- GREEN/RED (profit/loss) are hard to tell apart for some color-blind readers (deutan dE 7.9),
  so every P&L value also carries a +/- sign and sits above/below a zero line.
Text always uses the text colors (never the series color).
"""
from __future__ import annotations

import math

import matplotlib
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

BG = "#0B0E11"       # page / plot background
PANEL = "#12161C"    # stat tiles
GRID = "#1E2329"
AXIS = "#2B3139"
TEXT = "#EAECEF"
MUTED = "#848E9C"
GREEN = "#0ECB81"    # profit
RED = "#F6465D"      # loss
SERIES = ["#338CED", "#D28E05", "#E24D8B"]  # identity colors for up to 3 lines

MONO = ["Menlo", "SF Mono", "Monaco", "DejaVu Sans Mono", "monospace"]


def apply_theme() -> None:
    matplotlib.rcParams.update({
        "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG,
        "axes.edgecolor": AXIS, "axes.labelcolor": MUTED, "axes.titlecolor": TEXT,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "grid.linestyle": "-",
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "xtick.color": MUTED, "ytick.color": MUTED, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5,
        "xtick.major.size": 0, "ytick.major.size": 0,
        "text.color": TEXT, "font.family": "monospace", "font.monospace": MONO, "font.size": 9.5,
        "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
        "legend.frameon": False, "legend.fontsize": 8.5, "legend.labelcolor": TEXT,
        "axes.prop_cycle": matplotlib.cycler(color=SERIES),
        "lines.linewidth": 2, "lines.solid_capstyle": "round",
        "text.parse_math": False,   # "$1,000" is money, not LaTeX math
        "axes.axisbelow": True,     # gridlines behind bars
    })


apply_theme()


# ── Small helpers ─────────────────────────────────────────────────────────────

def signed(x: float) -> str:
    return f"+${x:,.2f}" if x >= 0 else f"-${abs(x):,.2f}"


def pnl_color(x: float) -> str:
    return GREEN if x >= 0 else RED


_money_fmt = FuncFormatter(lambda v, _: f"-${abs(v):,.0f}" if v < 0 else f"${v:,.0f}")


def style_ax(ax, money_y: bool = True, dates_x: bool = False) -> None:
    """Dashboard styling for any axis (also usable from custom analysis scripts)."""
    ax.set_facecolor(BG)
    ax.grid(True, axis="y", color=GRID)
    ax.grid(False, axis="x")
    ax.spines["bottom"].set_color(AXIS)
    if money_y:
        ax.yaxis.set_major_formatter(_money_fmt)
    if dates_x:
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))


def header(fig, title: str, subtitle: str, stats: list[tuple[str, str, float | None]] | None = None) -> float:
    """Title + muted subtitle (+ optional stat tiles: (label, value, sign-or-None)), laid out in inches so it never
    collides with the plot. Returns the figure-fraction y where the plot area should end (its top)."""
    H = fig.get_figheight()
    y = lambda inches: 1 - inches / H
    fig.text(0.012, y(0.16), title, fontsize=13, fontweight="bold", color=TEXT, va="top")
    fig.text(0.012, y(0.46), subtitle, fontsize=8.5, color=MUTED, va="top")
    if not stats:
        return y(0.95)
    n = len(stats)
    w = 0.976 / n
    top, bottom = y(0.72), y(1.40)
    for i, (label, value, sign) in enumerate(stats):
        x = 0.012 + i * w
        fig.patches.append(matplotlib.patches.FancyBboxPatch(
            (x, bottom), w - 0.008, top - bottom, boxstyle="round,pad=0,rounding_size=0.006",
            transform=fig.transFigure, facecolor=PANEL, edgecolor=GRID, linewidth=0.8))
        fig.text(x + 0.01, y(0.84), label.upper(), fontsize=7.5, color=MUTED, va="top")
        # a small colored marker carries polarity; the number itself stays in the text color
        if sign is not None:
            fig.text(x + 0.01, y(1.17), "▲" if sign >= 0 else "▼", fontsize=10, color=pnl_color(sign), va="center")
            fig.text(x + 0.028, y(1.17), value, fontsize=12.5, fontweight="bold", color=TEXT, va="center")
        else:
            fig.text(x + 0.01, y(1.17), value, fontsize=12.5, fontweight="bold", color=TEXT, va="center")
    return y(1.65)


def _pnl_line(ax, x, y, color: str | None = None, label: str | None = None) -> None:
    """Cumulative P&L line. One series: green above 0 / red below with soft fills. Several: identity color."""
    import numpy as np
    y = np.concatenate([[0.0], np.asarray(y, dtype=float)])
    x = np.asarray(x)
    x = np.concatenate([[x[0] - np.timedelta64(3, "h")], x])
    if color is None:
        ax.fill_between(x, 0, y, where=y >= 0, color=GREEN, alpha=0.14, interpolate=True, linewidth=0)
        ax.fill_between(x, 0, y, where=y < 0, color=RED, alpha=0.14, interpolate=True, linewidth=0)
        # line: green while above $0, red while below (split exactly where it crosses zero)
        xs = x.astype("datetime64[ns]").astype("int64").astype(float)
        px, py = [xs[0]], [y[0]]
        for i in range(1, len(y)):
            if (y[i - 1] < 0) != (y[i] < 0) and y[i] != y[i - 1]:
                f = -y[i - 1] / (y[i] - y[i - 1])
                px.append(xs[i - 1] + f * (xs[i] - xs[i - 1])); py.append(0.0)
            px.append(xs[i]); py.append(y[i])
        px = np.array(px).astype("int64").astype("datetime64[ns]"); py = np.array(py)
        ax.plot(px, np.where(py >= 0, py, np.nan), color=GREEN, linewidth=2, label=label)
        ax.plot(px, np.where(py <= 0, py, np.nan), color=RED, linewidth=2)
        ax.plot(x[-1:], y[-1:], "o", color=GREEN if y[-1] >= 0 else RED, markersize=8,
                markeredgecolor=BG, markeredgewidth=2)
    else:
        ax.plot(x, y, color=color, linewidth=2, label=label)
        ax.plot(x[-1:], y[-1:], "o", color=color, markersize=8, markeredgecolor=BG, markeredgewidth=2)
    ax.annotate(signed(y[-1]), (x[-1], y[-1]), xytext=(8, 0), textcoords="offset points",
                color=TEXT, fontsize=9, fontweight="bold", va="center")
    ax.axhline(0, color=MUTED, linewidth=0.9, linestyle=(0, (3, 3)))


# ── Report charts ─────────────────────────────────────────────────────────────

def strategy_chart(df, rng: str, scenario: str, stats_by_id: dict) -> plt.Figure:
    """df: replay rows (start, net_pnl, strategy_id). One strategy: equity curve + per-match bars.
    2-3 strategies: overlaid curves. 4+: small multiples."""
    ids = list(dict.fromkeys(df.sort_values("start")["strategy_id"]))
    if len(ids) == 1:
        sid = ids[0]
        g = df.sort_values(["start", "session_id"])
        st = stats_by_id[sid]
        fig = plt.figure(figsize=(11, 6.4))
        top = header(fig, sid, f"Cumulative net P&L · {rng} · {scenario} · hypothetical backtest, $1,000 per match",
               [("Net P&L", signed(st["net"]).lstrip("+"), st["net"]),
                ("Hit rate", st["hit"], None), ("Return", st["ret"], None),
                ("Max drawdown", signed(-st["dd"]).lstrip("+"), -st["dd"] if st["dd"] else None),
                ("Matches", st["matches"], None)])
        gs = fig.add_gridspec(2, 1, height_ratios=[3, 1.15], hspace=0.08, left=0.07, right=0.93, top=top, bottom=0.08)
        ax = fig.add_subplot(gs[0])
        axb = fig.add_subplot(gs[1], sharex=ax)
        _pnl_line(ax, g["start"].values, g["net_pnl"].cumsum().values)
        style_ax(ax, dates_x=True)
        ax.tick_params(labelbottom=False)
        traded = g[g["entries"] > 0]
        width = _bar_width(g["start"])
        axb.bar(traded["start"], traded["net_pnl"], width=width, color=[pnl_color(v) for v in traded["net_pnl"]],
                edgecolor=BG, linewidth=1)
        axb.axhline(0, color=MUTED, linewidth=0.9)
        style_ax(axb, dates_x=True)
        axb.set_ylabel("per match", color=MUTED, fontsize=8)
        return fig

    if len(ids) <= 3:
        fig = plt.figure(figsize=(11, 6.6))
        top = header(fig, "Strategy comparison", f"Cumulative net P&L · {rng} · {scenario} · hypothetical backtests",
                     [(sid[:24], f"{signed(stats_by_id[sid]['net']).lstrip('+')}  ·  hit {stats_by_id[sid]['hit']}",
                       stats_by_id[sid]["net"]) for sid in ids])
        ax = fig.add_axes([0.07, 0.08, 0.80, top - 0.08])
        for sid, color in zip(ids, SERIES):
            g = df[df["strategy_id"] == sid].sort_values(["start", "session_id"])
            _pnl_line(ax, g["start"].values, g["net_pnl"].cumsum().values, color=color, label=sid)
        style_ax(ax, dates_x=True)
        ax.legend(loc="upper left")
        return fig

    return _multiples(
        [(sid, df[df["strategy_id"] == sid].sort_values(["start", "session_id"])) for sid in ids],
        lambda g: (g["start"].values, g["net_pnl"].cumsum().values, 0.0),
        "Strategies", f"Cumulative net P&L · {rng} · {scenario} · hypothetical backtests")


def compare_chart(out, by: str, rng: str, scenario: str) -> plt.Figure:
    is_money = by in ("net_pnl", "max_drawdown")
    vals = out[by].astype(float)
    n = len(out)
    fig = plt.figure(figsize=(11, 0.46 * n + 1.7))
    nice = {"net_pnl": "net P&L", "hit_rate": "hit rate", "return_on_committed": "return on committed capital",
            "max_drawdown": "max drawdown", "entries": "entries"}.get(by, by)
    top = header(fig, f"Strategies ranked by {nice}", f"{rng} · {scenario} · hypothetical backtests, each strategy separate")
    ax = fig.add_axes([0.25, 0.6 / fig.get_figheight(), 0.62, top - 0.6 / fig.get_figheight()])
    y = list(range(n))[::-1]
    if by == "max_drawdown":
        colors = [RED] * n                       # drawdown is always a loss
    elif is_money or by == "return_on_committed":
        colors = [pnl_color(v) for v in vals]
    else:
        colors = [SERIES[0]] * n                 # hit rate / entries: magnitude, not profit
    ax.barh(y, vals, height=0.72, color=colors, edgecolor=BG, linewidth=2)
    ax.set_yticks(y, out["strategy_id"], color=TEXT, fontsize=9)
    ax.axvline(0, color=MUTED, linewidth=0.9)
    ax.grid(True, axis="x", color=GRID)
    ax.grid(False, axis="y")
    ax.spines["bottom"].set_visible(False)
    span = (vals.max() - min(vals.min(), 0)) or 1
    for yi, v in zip(y, vals):
        if by == "net_pnl":
            label = signed(v)
        elif by == "max_drawdown":
            label = f"-${v:,.2f}"
        elif by in ("hit_rate", "return_on_committed"):
            label = f"{v:+.1%}" if by == "return_on_committed" else f"{v:.0%}"
        else:
            label = f"{v:,.0f}"
        ax.text(v + span * 0.012 if v >= 0 else v - span * 0.012, yi, label, va="center",
                ha="left" if v >= 0 else "right", color=TEXT, fontsize=9, fontweight="bold")
    left_pad = span * (0.16 if vals.min() < 0 else 0.04)   # room for "-$5.30" left of a losing bar
    ax.set_xlim(min(vals.min(), 0) - left_pad, max(vals.max(), 0) + span * 0.16)
    if is_money:
        ax.xaxis.set_major_formatter(_money_fmt)
    elif by in ("hit_rate", "return_on_committed"):
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0%}"))
    return fig


def paper_chart(eq, rng: str) -> plt.Figure:
    """eq: daily equity rows (date, account_id, carrying_equity). 1-3 accounts overlaid, more -> small multiples."""
    accts = sorted(eq["account_id"].unique(),
                   key=lambda a: -eq[eq["account_id"] == a].sort_values("date")["carrying_equity"].iloc[-1])
    short = lambda a: a.replace("_1000_OBSERVATION", "").replace("CANDIDATE_", "")
    if len(accts) <= 3:
        fig = plt.figure(figsize=(11, 6))
        top = header(fig, "Paper accounts", f"Equity · {rng} · each started at $1,000 · paper trading, not real money")
        ax = fig.add_axes([0.07, 0.08, 0.80, top - 0.08])
        for a, color in zip(accts, SERIES if len(accts) > 1 else [None]):
            g = eq[eq["account_id"] == a].sort_values("date")
            x, y = g["date"].values, g["carrying_equity"].values
            c = color or pnl_color(y[-1] - 1000)
            ax.plot(x, y, color=c, linewidth=2, label=short(a))
            ax.plot(x[-1:], y[-1:], "o", color=c, markersize=8, markeredgecolor=BG, markeredgewidth=2)
            ax.annotate(f"${y[-1]:,.2f}", (x[-1], y[-1]), xytext=(8, 0), textcoords="offset points",
                        color=TEXT, fontsize=9, fontweight="bold", va="center")
        ax.axhline(1000, color=MUTED, linewidth=0.9, linestyle=(0, (3, 3)))
        style_ax(ax, dates_x=True)
        if len(accts) > 1:
            ax.legend(loc="upper left")
        return fig
    return _multiples(
        [(short(a), eq[eq["account_id"] == a].sort_values("date")) for a in accts],
        lambda g: (g["date"].values, g["carrying_equity"].values, 1000.0),
        "Paper accounts", f"Equity · {rng} · each started at $1,000 · dashed line = $1,000 · paper trading, not real money",
        final_label=lambda y, base: f"${y[-1]:,.0f}  {signed(y[-1] - base)}")


def _multiples(items, xy, title: str, subtitle: str, final_label=None) -> plt.Figure:
    """Small multiples: one panel per series, colored by profit/loss vs its baseline, shared y-scale."""
    n = len(items)
    cols = 4 if n > 6 else 3 if n > 4 else 2
    rows = math.ceil(n / cols)
    fig = plt.figure(figsize=(12, 2.05 * rows + 1.3))
    top = header(fig, title, subtitle) - 0.35 / fig.get_figheight()  # room for the first row's panel titles
    gs = fig.add_gridspec(rows, cols, hspace=0.55, wspace=0.18, left=0.05, right=0.985, top=top, bottom=0.05)
    data = [(name, *xy(g)) for name, g in items]
    lo = min(min(y.min(), base) for _, _, y, base in data)
    hi = max(max(y.max(), base) for _, _, y, base in data)
    pad = (hi - lo) * 0.08 or 1
    for i, (name, x, y, base) in enumerate(data):
        ax = fig.add_subplot(gs[i // cols, i % cols])
        c = pnl_color(y[-1] - base)
        ax.fill_between(x, base, y, color=c, alpha=0.14, linewidth=0)
        ax.plot(x, y, color=c, linewidth=1.6)
        ax.axhline(base, color=MUTED, linewidth=0.8, linestyle=(0, (3, 3)))
        ax.set_ylim(lo - pad, hi + pad)
        style_ax(ax, dates_x=True)
        ax.tick_params(labelsize=7)
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=3))
        ax.set_title(name[:30], fontsize=8.5, color=TEXT, pad=14)
        lab = final_label(y, base) if final_label else signed(y[-1] - base)
        ax.text(0, 1.02, lab, transform=ax.transAxes, fontsize=8, color=MUTED, va="bottom")
        if i % cols:
            ax.tick_params(labelleft=False)
    return fig


def _bar_width(dates) -> float:
    """Bar width in days: ~70% of the typical gap between matches, capped so bars never touch."""
    import numpy as np
    d = np.sort(np.asarray(dates, dtype="datetime64[s]").astype("int64")) / 86400.0
    gaps = np.diff(d)
    gaps = gaps[gaps > 0]
    return float(min(0.7 * np.median(gaps), 0.35)) if len(gaps) else 0.3
