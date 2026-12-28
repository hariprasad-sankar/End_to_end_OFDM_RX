"""Check that the detectors find the packet start for any number of idle samples before it.

    python -m sweeps.padding                # at 12 dB SINR, 1500 packets per point
    python -m sweeps.padding --sinr 20

Writes results/padding_sweep_<SINR>dB.csv, and a figure if matplotlib is installed.
"""

import argparse
from pathlib import Path

import numpy as np

from sweeps.detector import DET_WINDOW, DETECTORS
from sweeps.output import RESULTS, save
from sweeps.plot_style import FLOAT, FXP4, FXP5, INK, MUTED, headline, mark, new_figure, style_axes
from wifi_phy import AP, Channel
from wifi_phy.receiver import Receiver

PADDINGS = (0, 8, 16, 50, 100, 137, 500, 1000)
STYLES = {"float": FLOAT, "fxp_x5": FXP5, "fxp_x4": FXP4}


def run_point(n_idle, sinr_db, n_packets, rng):
    """Return one result row per detector for this padding."""
    ap, receiver = AP(rng), Receiver()
    errors = {name: [] for name in DETECTORS}
    for _ in range(n_packets):
        phase = rng.uniform(0, 2 * np.pi)
        channel = Channel(rng, sinr_db, phase=phase, n_idle=n_idle)
        packet = ap.send(ap.random_bits())[:480]  # preamble and two data symbols
        samples, _ = receiver.agc(channel.packet_transmission(packet), n_idle)
        for name, detect in DETECTORS.items():
            detected = detect(samples)
            if detected is not None and abs(detected - n_idle) <= DET_WINDOW:
                errors[name].append(detected - n_idle)
    return [
        dict(
            n_idle=n_idle,
            sinr_db=sinr_db,
            detector=name,
            packets=n_packets,
            detection_rate=len(e) / n_packets,
            start_error_mean=np.mean(e) if e else "",
            start_error_std=np.std(e) if e else "",
        )
        for name, e in errors.items()
    ]


def plot(rows, sinr_db, path):
    fig, (ax_rate, ax_error) = new_figure(2, (14, 5.3))
    x = np.arange(len(PADDINGS))
    lowest = 100
    for k, (name, style) in enumerate(STYLES.items()):
        mine = [row for row in rows if row["detector"] == name]
        rate = [100 * r["detection_rate"] for r in mine]
        lowest = min(lowest, *rate)
        ax_rate.plot(x, rate, lw=2, ms=6, **style)
        found = [(i, r) for i, r in zip(x, mine) if r["start_error_mean"] != ""]
        at = [i + 0.2 * (k - 1) for i, _ in found]
        mean = [r["start_error_mean"] for _, r in found]
        std = [r["start_error_std"] for _, r in found]
        ax_error.errorbar(at, mean, yerr=std, ms=6, lw=2, **{**style, "ls": "none"})
        if name == "fxp_x5":
            low, error = min(rate), (mean, std)
            worst = int(np.argmin(rate))
    style_axes(ax_rate, "Idle samples before the packet", f"Start found within {DET_WINDOW} samples (%)")
    style_axes(ax_error, "Idle samples before the packet", "Start error, in samples (mean and std)")
    ax_rate.set_ylim(min(90, np.floor(lowest) - 5), 101)
    ax_error.axhline(0, color=MUTED, lw=1)
    for ax in (ax_rate, ax_error):
        ax.set_xticks(x, PADDINGS)
    ax_rate.legend(frameon=False, labelcolor=INK, loc="lower right", ncols=3)

    color = STYLES["fxp_x5"]["color"]
    mark(ax_rate, worst, low, f"lowest: {low:.1f}%", (25, -38), color)
    k = PADDINGS.index(100)
    label = f"{error[0][k]:+.1f} ± {error[1][k]:.1f} samples".replace("-", "−")
    mark(ax_error, k, error[0][k], label, (0, -75), color, ha="center")
    ax_error.set_ylim(bottom=-7)
    headline(
        fig,
        f"Packets are found at any padding: 5-bit x finds at least {low:.1f}%"
        f" ({sinr_db:g} dB SINR)",
    )
    fig.savefig(path, dpi=150)


def main():
    parser = argparse.ArgumentParser(description="Start estimate against padding length")
    parser.add_argument("--sinr", type=float, default=12, help="SINR in dB")
    parser.add_argument("--packets", type=int, default=1500, help="packets per padding")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    rng = np.random.default_rng(args.seed)
    rows = [row for n in PADDINGS for row in run_point(n, args.sinr, args.packets, rng)]
    save(args.out, f"padding_sweep_{args.sinr:g}dB", rows, lambda path: plot(rows, args.sinr, path))


if __name__ == "__main__":
    main()
