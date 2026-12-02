"""Research figures for daily curves and leave-one-pillar-out evaluation."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from curve import Curve, METHODS

LABEL = {"log_discount": "Log-linear discount", "linear_zero": "Linear zero"}
COLORS = ("#00686c", "#aa481b")


def style(ax):
    ax.grid(axis="y", color="#dce2e5", linewidth=.7)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)


def plot_curves(row):
    points = sorted((m/12, q) for m, q in row.par_percent.items() if q is not None)
    if not points:
        raise ValueError(f"No published pillars on {row.day}")
    knots, par = np.asarray(points).T
    t = np.unique(np.r_[np.geomspace(knots[0], knots[-1], 500), knots])
    fig, panels = plt.subplots(2, 2, figsize=(10, 6), sharex=True, layout="constrained")
    rates, dfs, spread, fwds = panels.flat
    zeros = []
    for method, color, ls in zip(METHODS, COLORS, ("-", "--")):
        curve = Curve(row.par_percent, method)
        z = np.array([curve.zero_percent(u) for u in t])
        zeros.append(z)
        opts = dict(color=color, ls=ls, lw=1.8)
        rates.plot(t, z, label=LABEL[method], **opts)
        dfs.plot(t, [curve.discount(u) for u in t], **opts)
        for left, right, f, g in curve.forward_segments():
            if left >= knots[0]:
                fwds.plot([left, right], [100*f, 100*g], **opts)
    rates.scatter(knots, par, color="#263747", s=18, label="Published par", zorder=4)
    delta = (zeros[1] - zeros[0])*100
    spread.plot(t, delta, color=COLORS[1])
    spread.fill_between(t, delta, 0, color=COLORS[1], alpha=.13)
    spread.axhline(0, color="#394957", lw=.7)
    for ax, title, unit in zip(panels.flat,
            ("Par and zero yields", "Present value of one dollar", "Linear zero minus log-linear discount",
             "Instantaneous forward within each segment"),
            ("Annual rate (%)", "Discount factor", "Zero spread (bp)", "Annual rate (%)")):
        style(ax)
        ax.set_title(title, loc="left", fontsize=11, weight="bold")
        ax.set_ylabel(unit, fontsize=9)
        ax.set_xscale("log")
        ticks = [(m/12, f"{m}m" if m < 12 else f"{m//12}y")
                 for m in (1, 3, 6, 12, 24, 60, 120, 360) if knots[0] <= m/12 <= knots[-1]]
        ax.set_xticks([x for x,_ in ticks], [s for _,s in ticks])
        ax.minorticks_off()
    for ax in panels[1]:
        ax.set_xlabel("Maturity (log scale)")
    fig.suptitle(f"US Treasury curve   /   {row.day}", x=.01, ha="left", weight="bold")
    fig.legend(*rates.get_legend_handles_labels(), loc="outside lower center", ncol=3, frameon=False)
    return fig


def plot_errors(records):
    fig, ax = plt.subplots(figsize=(9, 4.8), layout="constrained")
    tenors = sorted({r[1] for r in records})
    for i, method in enumerate(METHODS):
        group = [r for r in records if r[0] == method]
        x = np.arange(len(tenors)) + (i-.5)*.24
        means, lows, highs = np.asarray([[r[3], r[4] if r[4] != "" else np.nan,
                                           r[5] if r[5] != "" else np.nan] for r in group]).T
        ax.vlines(x, lows, highs, color=COLORS[i], lw=1.6)
        ax.scatter(x, means, marker=("o", "D")[i], color=COLORS[i], label=LABEL[method], s=32)
    labels = [f"{m:g}m" if m < 12 else f"{m/12:g}y" for m in tenors]
    ax.set_xticks(np.arange(len(tenors)), labels)
    ax.set(xlabel="Withheld maturity", ylabel="Mean absolute error (bp)", ylim=(0, None))
    ax.set_title("Recovering a missing par yield", loc="left", weight="bold", fontsize=15, pad=12)
    ax.legend(frameon=False, loc="upper left")
    fig.supxlabel("Vertical lines show pointwise 95% block-bootstrap intervals.", fontsize=9)
    style(ax)
    return fig
