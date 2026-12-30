"""Sweep the SINR and measure detection rate, bit errors and packet errors.

    python -m sweeps.sinr                   # 20 to -3 dB in 1 dB steps, 500 packets each
    python -m sweeps.sinr --packets 50      # quicker, noisier

Both packet detectors see the same received samples. Results go to results/ as a CSV
file, and as a figure if matplotlib is installed.

A packet counts as detected if the detected start is within DET_WINDOW samples of the
true one. BER covers detected packets only, since a missed packet has no bits to compare.
The packet error rate covers all packets: one is lost if missed or if any bit is wrong.
"""

import argparse
import math
from pathlib import Path

import numpy as np

from sweeps.output import RESULTS, save
from sweeps.plot_style import FLOAT, FXP5, INK, MUTED, headline, mark, new_figure, save_figure, style_axes
from wifi_phy import AP, STA, Channel
from wifi_phy.params import ACTIVE_BINS, N_FFT, N_SD

DET_WINDOW = 16
DETECTORS = ("float", "fxp")


def theory_ber(sinr_db):
    """BPSK bit error rate with perfect timing, frequency and channel knowledge.

    Only the active bins carry signal but noise fills all of them, so the SINR per
    subcarrier is higher than per time sample by N_FFT / N_active (0.9 dB).
    """
    per_subcarrier = 10 ** (sinr_db / 10) * N_FFT / ACTIVE_BINS.size
    return 0.5 * math.erfc(math.sqrt(per_subcarrier))


def run_point(sinr_db, n_packets, rng):
    """Return one result row per detector at this SINR."""
    ap, channel = AP(rng), Channel(rng, sinr_db)
    stas = {"float": STA(fxp=False), "fxp": STA(fxp=True)}
    detected, bit_errors, lost = ({name: 0 for name in DETECTORS} for _ in range(3))
    for _ in range(n_packets):
        bits = ap.random_bits()
        samples = channel.packet_transmission(ap.send(bits))
        for name, sta in stas.items():
            try:
                result = sta.receive(samples, bits.size // N_SD, channel.packet_start)
                found = abs(result.detected - channel.packet_start) <= DET_WINDOW
            except RuntimeError:  # nothing detected, or detected far too late
                found = False
            errors = np.count_nonzero(result.bits != bits) if found else 0
            detected[name] += found
            bit_errors[name] += errors
            lost[name] += not found or errors > 0
    return [
        dict(
            sinr_db=sinr_db,
            detector=name,
            packets=n_packets,
            detected=detected[name],
            detection_rate=detected[name] / n_packets,
            bit_errors=bit_errors[name],
            bits=detected[name] * bits.size,
            ber=bit_errors[name] / (detected[name] * bits.size) if detected[name] else "",
            per=lost[name] / n_packets,
            theory_ber=theory_ber(sinr_db),
        )
        for name in DETECTORS
    ]


def plot(rows, path):
    styles = {
        "float": {**FLOAT, "label": "Float detector"},
        "fxp": {**FXP5, "label": "5-bit detector (this design)"},
    }
    sinr = sorted({row["sinr_db"] for row in rows})
    fig, axes = new_figure(3, (15, 5.1))
    panels = (
        (axes[0], "detection_rate", 100, "Packets detected (%)"),
        (axes[1], "ber", 1, "Bit error rate, detected packets only"),
        (axes[2], "per", 100, "Packets lost (%): missed or any bit wrong"),
    )
    for ax, key, factor, title in panels:
        for name, style in styles.items():
            points = [
                (r["sinr_db"], factor * r[key])
                for r in rows
                if r["detector"] == name and r[key] != "" and not (key == "ber" and r[key] == 0)
            ]
            if points:
                ax.plot(*zip(*points), lw=2, ms=6, **style)
        style_axes(ax, "SINR (dB)", title)
        ax.set_xlim(min(sinr) - 0.5, max(sinr) + 0.7)
        if key != "ber":
            ax.set_ylim(-3, 105)
    fine = np.linspace(min(sinr), max(sinr), 200)
    theory = [theory_ber(s) for s in fine]
    axes[1].plot(fine, theory, color=MUTED, lw=2, ls=":", label="Theory, ideal receiver")
    axes[1].set_yscale("log")
    axes[1].set_ylim(1e-6, 1.5)
    axes[0].legend(frameon=False, labelcolor=INK, loc="lower right")

    fxp = {r["sinr_db"]: r for r in rows if r["detector"] == "fxp"}
    top, color = fxp[max(sinr)], styles["fxp"]["color"]
    if 10 in fxp:
        rate = 100 * fxp[10]["detection_rate"]
        mark(axes[0], 10, rate, f"{rate:.0f}% at 10 dB", (20, -40), color)
    if top["ber"]:
        mark(axes[1], top["sinr_db"], top["ber"], f"{top['ber']:.2f} at {top['sinr_db']:g} dB", (-15, -45), color, "right")
        headline(
            fig,
            f"The detector is not the limit: bit error rate is still {top['ber']:.2f}"
            f" at {top['sinr_db']:g} dB with either detector",
        )
        mark(axes[2], top["sinr_db"], 100 * top["per"], f"{100 * top['per']:.0f}% lost at {top['sinr_db']:g} dB", (-30, -40), color, "right")
    else:
        good = next((s for s in sorted(fxp) if fxp[s]["per"] <= 0.1), None)
        if good is not None:
            mark(axes[2], good, 100 * fxp[good]["per"], f"{100 * fxp[good]['per']:.1f}% lost at {good:g} dB", (20, 45), color)
            headline(fig, f"The full receiver loses under 10% of packets from {good:g} dB SINR up")
    mark(axes[1], 8, theory_ber(8), f"ideal receiver:\n{theory_ber(8):.0e} at 8 dB", (-28, -32), ha="right")
    save_figure(fig, path, "detected", "ber", "lost")


def main():
    parser = argparse.ArgumentParser(description="Detection, BER and PER against SINR")
    parser.add_argument("--start", type=float, default=20, help="first SINR in dB")
    parser.add_argument("--stop", type=float, default=-3, help="last SINR in dB")
    parser.add_argument("--step", type=float, default=1, help="step size in dB")
    parser.add_argument("--packets", type=int, default=500, help="packets per SINR")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    n_steps = int(round(abs(args.start - args.stop) / args.step))
    rng = np.random.default_rng(args.seed)
    rows = []
    print(f"{'SINR':>5} | {'detected %':^15} | {'BER of detected':^19} | {'lost %':^15} | theory")
    print(f"{'dB':>5} | {'float':>7} {'fxp':>7} | {'float':>9} {'fxp':>9} | {'float':>7} {'fxp':>7} | BER")
    for sinr_db in np.linspace(args.start, args.stop, n_steps + 1).tolist():
        point = run_point(sinr_db, args.packets, rng)
        rows += point
        f, x = point
        ber = [f"{r['ber']:.2e}" if r["ber"] != "" else "-" for r in point]
        print(
            f"{sinr_db:>5g} | {100 * f['detection_rate']:>7.1f} {100 * x['detection_rate']:>7.1f}"
            f" | {ber[0]:>9} {ber[1]:>9} | {100 * f['per']:>7.1f} {100 * x['per']:>7.1f}"
            f" | {f['theory_ber']:.1e}",
            flush=True,
        )

    save(args.out, "sinr_sweep", rows, lambda path: plot(rows, path))


if __name__ == "__main__":
    main()
