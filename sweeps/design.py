"""Studies behind the fixed-point detector's design choices.

    python -m sweeps.design                 # all three
    python -m sweeps.design threshold       # one of: rounding, level, threshold

rounding   where the two extra fraction bits are dropped, against the angle of r
level      rms of x, as if the AGC set the wrong level
threshold  0.75 against 0.707, over SINR

Every packet gets a random channel phase. Results go to results/ as CSV files, and as
figures if matplotlib is installed.
"""

import argparse
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sweeps.detector import DET_WINDOW
from sweeps.output import RESULTS, save
from sweeps.plot_style import FLOAT, FXP4, FXP5, INK, MUTED, crossing, headline, mark, new_figure, style_axes
from wifi_phy import AP, Channel
from wifi_phy.packet_detection import DET_THRESHOLD, packet_detection
from wifi_phy.packet_detection_fxp import RUN, packet_detection_fxp, quantize
from wifi_phy.receiver import AGC_TARGET_RMS, Receiver

SINR_DB = 12  # for rounding and level
NOISE_FLOOR_DBM = -91  # 20 MHz thermal noise (-101 dBm) and a 10 dB noise figure
SENSITIVITY_DBM = -82  # 802.11a, 6 Mbps: at most 10% packet loss


def first_run(passed):
    """First index of the first RUN passes in a row, or None."""
    runs = np.flatnonzero(np.convolve(passed, np.ones(RUN, int), "valid") == RUN)
    return int(runs[0]) if runs.size else None


def round_products(x, truncate):
    """The 5-bit detector, but dropping 2 bits from each product instead of each sum."""
    xi, xq = quantize(x)
    i, q, i16, q16 = xi[16:], xq[16:], xi[:-16], xq[:-16]
    half = 0 if truncate else 2
    r_re, r_im, e = (
        np.convolve((v + half) >> 2, np.ones(16, np.int64), "valid")[:-2]
        for v in (i * i16 + q * q16, q * i16 - i * q16, i * i + q * q)
    )
    r2, e2 = (r_re**2 + r_im**2 + 32) >> 6, (e**2 + 32) >> 6
    return first_run(2 * r2 > e2)


def with_thresholds(x):
    metric = packet_detection(x)[3]
    _, r2, e2, _ = packet_detection_fxp(x)
    return {
        "float_old": first_run(metric > 0.75),
        "float_new": first_run(metric > DET_THRESHOLD),
        "fxp_old": first_run(16 * r2 > 9 * e2),
        "fxp_new": first_run(2 * r2 > e2),
    }


# Study: (values of x, packets per point, function returning {detector: detected start})
STUDIES = {
    "rounding": (
        tuple(range(-180, 181, 30)),
        2000,
        lambda x: {
            "float": packet_detection(x)[0],
            "after_sum": packet_detection_fxp(x)[0],
            "round_each": round_products(x, truncate=False),
            "truncate_each": round_products(x, truncate=True),
        },
    ),
    "level": (
        (0.0625, 0.088, 0.125, 0.177, 0.25, 0.354, 0.5, 0.707),
        2000,
        lambda x: {
            "float": packet_detection(x)[0],
            "fxp_x5": packet_detection_fxp(x)[0],
            "fxp_x4": packet_detection_fxp(x, x_frac=3)[0],
        },
    ),
    "threshold": (tuple(range(3, 16)), 3000, with_thresholds),
}


def run_point(job):
    """Return one row: the study's value and the detection rate of each detector."""
    study, value, seed = job
    _, n_packets, detect = STUDIES[study]
    rng = np.random.default_rng(seed)
    ap, receiver = AP(rng), Receiver()
    # The angle of r is minus the phase the frequency offset adds over 16 samples.
    options = dict(cfo=-value / 360 / 16) if study == "rounding" else {}
    sinr_db = value if study == "threshold" else SINR_DB
    scale = value / AGC_TARGET_RMS if study == "level" else 1
    hits = {}
    for _ in range(n_packets):
        channel = Channel(rng, sinr_db, phase=rng.uniform(0, 2 * np.pi), **options)
        packet = ap.send(ap.random_bits())[:480]  # preamble and two data symbols
        samples, _ = receiver.agc(channel.packet_transmission(packet), channel.packet_start)
        for name, start in detect(scale * samples).items():
            found = start is not None and abs(start - channel.packet_start) <= DET_WINDOW
            hits[name] = hits.get(name, 0) + found
    return {study: value, "packets": n_packets, **{k: v / n_packets for k, v in hits.items()}}


def plot_rounding(rows, path):
    styles = {
        "float": FLOAT,
        "after_sum": {**FXP5, "label": "Round after the sum (this design)"},
        "round_each": dict(color="#f2a600", marker="D", ls="--", label="Round each product"),
        "truncate_each": dict(color="#d6409f", marker="v", ls=":", label="Truncate each product"),
    }
    fig, ax = new_figure()
    angle = [row["rounding"] for row in rows]
    rates = {name: [100 * row[name] for row in rows] for name in styles}
    for name, style in styles.items():
        ax.plot(angle, rates[name], lw=2, ms=6, **style)
    style_axes(ax, "Angle of r, set by the frequency offset (degrees)", f"Packets detected (%) at {SINR_DB} dB SINR")
    ax.set_xticks(angle)
    lows = {name: min(rates[name]) for name in styles}
    ax.set_ylim(np.floor(min(lows.values())) - 7, 101)
    for name, offset in (("after_sum", (0, -38)), ("round_each", (45, -30)), ("truncate_each", (55, -14))):
        # Mark the lowest point, away from the edges when there is a tie.
        k = min(range(len(angle)), key=lambda i: (rates[name][i], abs(angle[i])))
        side = -1 if angle[k] > 90 else 1
        mark(ax, angle[k], lows[name], f"lowest: {lows[name]:.1f}%", (side * offset[0], offset[1]), styles[name]["color"], "center")
    ax.legend(frameon=False, labelcolor=INK, loc="lower left", ncols=2)
    headline(fig, f"Rounding after the sum works at every angle: at least {lows['after_sum']:.1f}% found")
    fig.savefig(path, dpi=150)


def plot_level(rows, path):
    styles = {"float": FLOAT, "fxp_x5": FXP5, "fxp_x4": FXP4}
    fig, ax = new_figure()
    rms = [row["level"] for row in rows]
    rates = {name: [100 * row[name] for row in rows] for name in styles}
    for name, style in styles.items():
        ax.plot(rms, rates[name], lw=2, ms=6, **style)
    style_axes(ax, "rms of x (full scale is 1)", f"Packets detected (%) at {SINR_DB} dB SINR")
    ax.set_xscale("log")
    ax.set_xticks(rms, [f"{v:g}" for v in rms])
    ax.minorticks_off()
    ax.set_ylim(-3, 108)
    ax.axvline(AGC_TARGET_RMS, color=MUTED, lw=1.2, ls=":")
    ax.text(AGC_TARGET_RMS * 1.03, 4, "AGC target", color=MUTED)
    target, half = rms.index(0.25), rms.index(0.125)
    for name, offsets in (("fxp_x5", ((25, -34), (-20, 22))), ("fxp_x4", ((25, -45), (25, -20)))):
        for k, offset in zip((target, half), offsets):
            mark(ax, rms[k], rates[name][k], f"{rates[name][k]:.1f}%", offset if name == "fxp_x5" or k == half else (25, -62), styles[name]["color"], "left" if offset[0] > 0 else "right")
    ax.legend(frameon=False, labelcolor=INK, loc="lower right")
    headline(fig, f"At half the AGC target level, 5-bit x still finds {rates['fxp_x5'][half]:.0f}%; 4-bit x drops to {rates['fxp_x4'][half]:.0f}%")
    fig.savefig(path, dpi=150)


def plot_threshold(rows, path):
    old = dict(ls="--", mfc="white")
    styles = {
        "float_new": {**FLOAT, "label": "Float, 0.707"},
        "fxp_new": {**FXP5, "ls": "-", "label": "5-bit x, 0.707 (this design)"},
        "float_old": {**FLOAT, **old, "label": "Float, 0.75"},
        "fxp_old": {**FXP5, **old, "label": "5-bit x, 0.75"},
    }
    fig, ax = new_figure()
    sinr = [row["threshold"] for row in rows]
    rates = {name: [100 * row[name] for row in rows] for name in styles}
    for name, style in styles.items():
        ax.plot(sinr, rates[name], lw=2, ms=6, **style)
    style_axes(ax, "SINR (dB), and signal level with a 10 dB noise figure (dBm)", "Packets detected (%)")
    ax.set_xticks(sinr, [f"{s}\n{NOISE_FLOOR_DBM + s}" for s in sinr])
    ax.set_ylim(-3, 105)
    ax.set_yticks(range(0, 101, 10))
    need = SENSITIVITY_DBM - NOISE_FLOOR_DBM
    ax.axvline(need, color=MUTED, lw=1.2, ls=":")
    ax.text(need + 0.12, 2, f"{SENSITIVITY_DBM} dBm: 802.11a sensitivity,\nneeds 90%", color=MUTED)
    k = sinr.index(need)
    mark(ax, need, rates["fxp_new"][k], f"{rates['fxp_new'][k]:.0f}% with 0.707", (-28, 24), styles["fxp_new"]["color"], "right")
    mark(ax, need, rates["fxp_old"][k], f"{rates['fxp_old'][k]:.0f}% with 0.75", (45, -22), styles["fxp_old"]["color"])
    ax.legend(frameon=False, labelcolor=INK, loc="upper left")
    gain = crossing(sinr, rates["fxp_old"], 90) - crossing(sinr, rates["fxp_new"], 90)
    headline(fig, f"A 0.707 threshold needs {gain:.1f} dB less SINR than 0.75 to find 90% of packets")
    fig.savefig(path, dpi=150)


PLOTS = {"rounding": plot_rounding, "level": plot_level, "threshold": plot_threshold}


def main():
    parser = argparse.ArgumentParser(description="Studies behind the detector design")
    parser.add_argument("studies", nargs="*", help="rounding, level, threshold (default: all)")
    parser.add_argument("--jobs", type=int, default=6, help="processes to use")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    names = args.studies or list(STUDIES)
    if set(names) - set(STUDIES):
        parser.error(f"choose from {', '.join(STUDIES)}")

    jobs = [(name, value, 100 * list(STUDIES).index(name) + k) for name in names for k, value in enumerate(STUDIES[name][0])]
    with Pool(args.jobs) as pool:
        results = pool.map(run_point, jobs, chunksize=1)
    for name in names:
        rows = [row for job, row in zip(jobs, results) if job[0] == name]
        save(args.out, f"design_{name}", rows, lambda path: PLOTS[name](rows, path))


if __name__ == "__main__":
    main()
