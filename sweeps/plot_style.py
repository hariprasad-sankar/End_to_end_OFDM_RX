"""Shared look of the result figures. Colors follow the detector, not the figure."""

INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
FLOAT = dict(color="#257de0", marker="o", ls="-", label="Float")
FXP5 = dict(color="#00b894", marker="^", ls="-.", label="5-bit x (this design)")
FXP4 = dict(color="#f47230", marker="s", ls="--", label="4-bit x")


def new_figure(n_panels=1, size=(9, 5.5)):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt.subplots(1, n_panels, figsize=size, layout="constrained")


def style_axes(ax, xlabel, title=None):
    ax.set_xlabel(xlabel, color=MUTED)
    if title:
        ax.set_title(title, color=INK, fontsize=11, loc="left")
    ax.tick_params(colors=MUTED)
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)


def save_figure(fig, path, *panels):
    """Save the figure. With panel names, also save each panel alone as path_name.png."""
    fig.savefig(path, dpi=150)
    if not panels:
        return
    axes = list(fig.axes)
    fig.suptitle("")
    fig.set_size_inches(9, 5.5)
    for name, ax in zip(panels, axes, strict=True):
        for other in axes:
            other.set_visible(other is ax)
        ax.set_subplotspec(fig.add_gridspec(1, 1)[0])
        if ax.get_legend() is None:
            ax.legend(frameon=False, labelcolor=INK, loc="best")
        fig.savefig(path.with_name(f"{path.stem}_{name}.png"), dpi=150)


def headline(fig, text):
    """Put the main finding above the figure."""
    fig.suptitle(text, color=INK, fontsize=13, fontweight="bold", x=0.01, ha="left")


def mark(ax, x, y, text, offset, color=INK, ha="left"):
    """Ring a key point and label it. offset is in points from the ring."""
    ax.plot([x], [y], "o", ms=13, mfc="none", mec=INK, mew=1.4, zorder=5)
    ax.annotate(
        text, (x, y), offset, textcoords="offset points", color=INK, fontsize=10.5,
        fontweight="bold", ha=ha, va="center", zorder=6,
        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=color, lw=1.2),
        arrowprops=dict(arrowstyle="-", color=MUTED, lw=1, shrinkB=7),
    )  # fmt: skip


def crossing(x, y, level):
    """x where the rising curve y(x) first reaches level, by linear interpolation, or None."""
    points = sorted(zip(x, y))
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if y0 < level <= y1:
            return x0 + (level - y0) * (x1 - x0) / (y1 - y0)
    return None
