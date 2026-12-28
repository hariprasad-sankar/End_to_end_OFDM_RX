"""Compare packet detectors over SINR: float, fixed point with 4-bit x, and with 5-bit x.

    python -m sweeps.detector               # 20 to -3 dB in 1 dB steps, 3000 packets each

Only the AGC and the detector run, on the same received samples for every detector. A
packet counts as detected if the detected start is within 16 samples of the true one.
Results go to results/ as a CSV file, and as a figure if matplotlib is installed.
"""

import argparse
from pathlib import Path

import numpy as np

from sweeps.output import RESULTS, save
from sweeps.plot_style import FLOAT, FXP4, FXP5, INK, MUTED, crossing, headline, mark, new_figure, style_axes
from wifi_phy import AP, Channel
from wifi_phy.packet_detection import packet_detection
from wifi_phy.packet_detection_fxp import packet_detection_fxp
from wifi_phy.receiver import Receiver

DET_WINDOW = 16
KEY_SINR = 9  # marked in the figure
N_SAMPLES = 600  # enough to hold the idle samples and the preamble

DETECTORS = {
    "float": lambda x: packet_detection(x)[0],
    "fxp_x4": lambda x: packet_detection_fxp(x, x_frac=3)[0],
    "fxp_x5": lambda x: packet_detection_fxp(x, x_frac=4)[0],  # sums rounded to Q6.6
    "fxp_x5_exact": lambda x: packet_detection_fxp(x, x_frac=4, r_frac=8)[0],  # not rounded
}
STYLES = {"float": FLOAT, "fxp_x5": FXP5, "fxp_x4": FXP4}


def run_point(sinr_db, n_packets, rng):
    """Return the detection rate of each detector at this SINR."""
    ap, channel, receiver = AP(rng), Channel(rng, sinr_db), Receiver()
    start = channel.packet_start
    hits = dict.fromkeys(DETECTORS, 0)
    for _ in range(n_packets):
        samples = channel.packet_transmission(ap.send(ap.random_bits()))[:N_SAMPLES]
        samples, _ = receiver.agc(samples, start)
        for name, detect in DETECTORS.items():
            detected = detect(samples)
            hits[name] += detected is not None and abs(detected - start) <= DET_WINDOW
    return {name: count / n_packets for name, count in hits.items()}


def plot(rows, path):
    fig, ax = new_figure()
    sinr = [row["sinr_db"] for row in rows]
    rates = {name: [100 * row[name] for row in rows] for name in STYLES}
    for name, style in STYLES.items():
        ax.plot(sinr, rates[name], lw=2, ms=6, **style)
    style_axes(ax, "SINR (dB)", "Packets detected (%)")
    ax.set_xticks(range(int(min(sinr)), int(max(sinr)) + 1, 1))
    ax.set_ylim(-3, 105)
    ax.set_yticks(range(0, 101, 10))
    ax.legend(frameon=False, labelcolor=INK, loc="upper left")

    half = {name: crossing(sinr, rates[name], 50) for name in STYLES}
    if KEY_SINR in sinr and None not in half.values():
        at_key = {name: rates[name][sinr.index(KEY_SINR)] for name in STYLES}
        offsets = {"float": (-95, 12), "fxp_x5": (45, -22), "fxp_x4": (35, -40)}
        for name, style in STYLES.items():
            mark(ax, KEY_SINR, at_key[name], f"{at_key[name]:.1f}%", offsets[name], style["color"])
        ax.axhline(50, color=MUTED, lw=1, ls=":")
        loss = {name: half[name] - half["float"] for name in ("fxp_x5", "fxp_x4")}
        text = "Extra SINR to find 50%, against float:\n" + "\n".join(
            f"   {STYLES[name]['label'].split(' (')[0]}: {db:.1f} dB" for name, db in loss.items()
        )
        ax.text(10.5, 38, text, color=INK, fontsize=10.5, va="center", linespacing=1.6)
        headline(
            fig,
            f"5-bit x finds {at_key['fxp_x5']:.0f}% of packets at {KEY_SINR} dB SINR,"
            f" within {loss['fxp_x5']:.1f} dB of float",
        )
    fig.savefig(path, dpi=150)


def main():
    parser = argparse.ArgumentParser(description="Detection rate against SINR")
    parser.add_argument("--start", type=int, default=20, help="first SINR in dB")
    parser.add_argument("--stop", type=int, default=-3, help="last SINR in dB")
    parser.add_argument("--packets", type=int, default=3000, help="packets per SINR")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    rng = np.random.default_rng(args.seed)
    rows = []
    print("Packets detected (%)")
    print(f"{'SINR':>5}" + "".join(f"{name:>14}" for name in DETECTORS))
    for sinr_db in range(args.start, args.stop - 1, -1):
        rates = run_point(sinr_db, args.packets, rng)
        rows.append(dict(sinr_db=sinr_db, packets=args.packets, **rates))
        print(f"{sinr_db:>5}" + "".join(f"{100 * r:>14.1f}" for r in rates.values()), flush=True)

    save(args.out, "detector_sweep", rows, lambda path: plot(rows, path))


if __name__ == "__main__":
    main()
