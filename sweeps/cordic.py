"""Studies behind the fixed-point rough frequency offset, which uses CORDIC.

    python -m sweeps.cordic                 # all three
    python -m sweeps.cordic steps           # one of: steps, products, receiver

steps      number of CORDIC steps, against an exact angle of the same r
products   how many products are added to get r, and the bits of x
receiver   offset error and packet loss over SINR, against the floating-point estimate

Every packet gets a random channel phase and a random offset up to the 802.11a limit.
Results go to results/ as CSV files, and as figures if matplotlib is installed.
"""

import argparse
import cmath
import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sweeps.output import RESULTS, save
from sweeps.plot_style import FLOAT, FXP4, FXP5, INK, MUTED, headline, mark, new_figure, save_figure, style_axes
from sweeps.sinr import DET_WINDOW
from sweeps.sync import SAMPLE_RATE_KHZ, WORST_KHZ
from wifi_phy import AP, Channel
from wifi_phy.cordic import FRAC, N_ITER_FXP, compute_angle_fxp
from wifi_phy.packet_detection_fxp import R_FRAC, quantize, window_sums
from wifi_phy.params import N_SD
from wifi_phy.receiver import STS_LEN, STS_WAIT, Receiver

SINR_DB = 9  # for steps and products
STEPS = tuple(range(3, 11))
PRODUCTS = (16, 32, 48, 64)
WIDTHS = {"fxp_x4": 3, "fxp_x5": 4, "float": None}  # fraction bits of x
SINRS = tuple(range(6, 16))
FINE_LIMIT_KHZ = 156  # what the fine estimate can still correct
KHZ_PER_DEGREE = SAMPLE_RATE_KHZ / 360 / STS_LEN
FXP = Receiver(fxp=True)


class FloatRough(Receiver):
    """Fixed-point detector, with the floating-point estimate from 5 STS copies."""

    def rough_freq_est(self, rx, detected):
        return Receiver(fxp=False).rough_freq_est(rx, detected)


VERSIONS = {"float": FloatRough(fxp=True), "fxp": FXP}


def packets(rng, sinr_db, n_packets, n_samples=None):
    """Yield (offset in kHz, bits, received samples, channel) for each packet."""
    ap = AP(rng)
    for _ in range(n_packets):
        khz = rng.uniform(-WORST_KHZ, WORST_KHZ)
        channel = Channel(rng, sinr_db, cfo=khz / SAMPLE_RATE_KHZ, phase=rng.uniform(0, 2 * np.pi))
        bits = ap.random_bits()
        yield khz, bits, channel.packet_transmission(ap.send(bits)[:n_samples]), channel


def found_packets(rng, n_packets):
    """Yield (offset in kHz, AGC output, detected) for the packets the detector finds."""
    for khz, _, samples, channel in packets(rng, SINR_DB, n_packets, n_samples=480):
        x, _ = FXP.agc(samples, channel.packet_start)
        detected = FXP.packet_detection(x)
        if detected is not None and abs(detected - channel.packet_start) <= DET_WINDOW:
            yield khz, x, detected


def run_steps(job):
    """Return the offset errors in kHz: {number of steps, or "exact": list}."""
    seed, n_packets = job
    errors = {name: [] for name in ("exact", *STEPS)}
    for khz, x, detected in found_packets(np.random.default_rng(seed), n_packets):
        r_re, r_im, _ = window_sums(x)
        r = complex(r_re[detected + STS_WAIT], r_im[detected + STS_WAIT]) / 2**R_FRAC
        errors["exact"].append(-math.degrees(cmath.phase(r)) * KHZ_PER_DEGREE - khz)
        for n in STEPS:
            errors[n].append(-compute_angle_fxp(r, n) / 2**FRAC * KHZ_PER_DEGREE - khz)
    return errors


def run_products(job):
    """Return the offset errors in kHz with an exact angle: {(width, products): list}."""
    seed, n_packets = job
    errors = {(name, n): [] for name in WIDTHS for n in PRODUCTS}
    for khz, x, detected in found_packets(np.random.default_rng(seed), n_packets):
        for (name, n), values in errors.items():
            sts = x[detected + STS_WAIT :][: n + STS_LEN]
            if WIDTHS[name]:
                i, q = quantize(sts, WIDTHS[name])
                sts = i + 1j * q
            r = np.sum(sts[:-STS_LEN] * sts[STS_LEN:].conj())
            values.append(math.degrees(cmath.phase(r)) * KHZ_PER_DEGREE - khz)
    return errors


def run_receiver(job):
    """Return (SINR, packets, {version: offset errors}, {version: packets lost})."""
    sinr_db, seed, n_packets = job
    errors, lost = {name: [] for name in VERSIONS}, dict.fromkeys(VERSIONS, 0)
    for khz, bits, samples, channel in packets(np.random.default_rng(seed), sinr_db, n_packets):
        for name, receiver in VERSIONS.items():
            try:
                result = receiver.receive(samples, bits.size // N_SD, channel.packet_start)
            except RuntimeError:  # nothing detected, or detected far too late
                lost[name] += 1
                continue
            if abs(result.detected - channel.packet_start) > DET_WINDOW:
                lost[name] += 1
                continue
            errors[name].append(result.rough_f * SAMPLE_RATE_KHZ - khz)
            lost[name] += not np.array_equal(result.bits, bits)
    return sinr_db, n_packets, errors, lost


def merge(parts):
    return {name: np.concatenate([part[name] for part in parts]) for name in parts[0]}


def spread(errors):
    return dict(std_khz=float(np.std(errors)), worst_khz=float(np.abs(errors).max()))


def study_steps(pool, n_packets):
    errors = merge(pool.map(run_steps, [(seed, n_packets // 8) for seed in range(8)]))
    return [dict(steps=n, packets=e.size, **spread(e)) for n, e in errors.items()]


def study_products(pool, n_packets):
    errors = merge(pool.map(run_products, [(100 + seed, n_packets // 8) for seed in range(8)]))
    return [dict(x=x, products=n, packets=e.size, **spread(e)) for (x, n), e in errors.items()]


def study_receiver(pool, n_packets):
    parts = 4
    jobs = [(s, 1000 * s + k, n_packets // parts) for s in SINRS for k in range(parts)]
    results, rows = pool.map(run_receiver, jobs, chunksize=1), []
    for sinr_db in SINRS:
        mine = [r for r in results if r[0] == sinr_db]
        total, errors = sum(r[1] for r in mine), merge([r[2] for r in mine])
        for name in VERSIONS:
            lost = sum(r[3][name] for r in mine)
            rows.append(dict(sinr_db=sinr_db, rough=name, packets=total, **spread(errors[name]), lost=lost / total))
    return rows


def plot_steps(rows, path):
    fig, ax = new_figure()
    exact = next(row for row in rows if row["steps"] == "exact")["std_khz"]
    rows = [row for row in rows if row["steps"] != "exact"]
    ax.axhline(exact, color=FLOAT["color"], lw=2, ls="--", label="Exact angle of the same r")
    ax.plot([r["steps"] for r in rows], [r["std_khz"] for r in rows], lw=2, ms=6, **{**FXP5, "label": "CORDIC in fixed point"})
    chosen = next(row for row in rows if row["steps"] == N_ITER_FXP)["std_khz"]
    mark(ax, N_ITER_FXP, chosen, f"{N_ITER_FXP} steps (this design): {chosen:.1f} kHz", (0, 60), FXP5["color"], "center")
    ax.text(STEPS[0], exact - 0.4, f"exact: {exact:.1f} kHz", color=MUTED, va="top")
    style_axes(ax, "CORDIC steps", f"Rough frequency offset error, standard deviation (kHz), at {SINR_DB} dB SINR")
    ax.set_ylim(0, None)
    ax.set_xticks(STEPS)
    ax.legend(frameon=False, labelcolor=INK, loc="lower right")
    headline(fig, f"{N_ITER_FXP} CORDIC steps are enough: {chosen:.1f} kHz of error, and an exact angle gives {exact:.1f}")
    fig.savefig(path, dpi=150)


def plot_products(rows, path):
    fig, ax = new_figure()
    value = {(row["x"], row["products"]): row["std_khz"] for row in rows}
    for name, style in (("fxp_x4", FXP4), ("fxp_x5", {**FXP5, "label": "5-bit x (this design: 16 products)"}), ("float", FLOAT)):
        ax.plot(PRODUCTS, [value[name, n] for n in PRODUCTS], lw=2, ms=6, **style)
    used, more = value["fxp_x5", 16], value["fxp_x5", 64]
    mark(ax, 16, used, f"detector's r: {used:.0f} kHz", (45, 24), FXP5["color"])
    mark(ax, 64, more, f"4 sums of 16: {more:.0f} kHz", (-75, 50), FXP5["color"], "center")
    style_axes(ax, "Products added", f"Rough frequency offset error, standard deviation (kHz), at {SINR_DB} dB SINR")
    ax.set_xticks(PRODUCTS)
    ax.set_ylim(0, None)
    ax.legend(frameon=False, labelcolor=INK, loc="lower left")
    headline(fig, f"The detector's sum of 16 is accurate enough: {used:.0f} kHz, and the fine estimate handles {FINE_LIMIT_KHZ}")
    fig.savefig(path, dpi=150)


def plot_receiver(rows, path):
    fig, (ax_error, ax_lost) = new_figure(2, (14, 5.6))
    styles = {
        "float": {**FLOAT, "label": "Float, 5 STS copies"},
        "fxp": {**FXP5, "label": "CORDIC on the detector's r"},
    }
    of = {name: [row for row in rows if row["rough"] == name] for name in styles}
    for name, style in styles.items():
        size = 10 if name == "float" else 6  # the loss curves lie on top of each other
        ax_error.plot(SINRS, [row["worst_khz"] for row in of[name]], lw=2, ms=6, **style)
        ax_lost.plot(SINRS, [100 * row["lost"] for row in of[name]], lw=2, ms=size, **style)
    ax_error.axhline(FINE_LIMIT_KHZ, color=MUTED, lw=1.2, ls=":")
    ax_error.text(SINRS[-1], FINE_LIMIT_KHZ + 3, f"limit of the fine estimate: {FINE_LIMIT_KHZ} kHz", color=MUTED, ha="right")
    style_axes(ax_error, "SINR (dB)", "Largest rough frequency offset error seen (kHz)")
    style_axes(ax_lost, "SINR (dB)", "Packets lost (%)")
    ax_error.set_ylim(0, FINE_LIMIT_KHZ + 25)
    ax_error.legend(frameon=False, labelcolor=INK, loc="upper right", bbox_to_anchor=(1, 0.82))
    ax_lost.legend(frameon=False, labelcolor=INK, loc="upper right")
    at = {name: next(row for row in of[name] if row["sinr_db"] == SINR_DB) for name in styles}
    mark(ax_error, SINR_DB, at["fxp"]["worst_khz"], f"{at['fxp']['worst_khz']:.0f} kHz", (25, 22), styles["fxp"]["color"])
    mark(ax_error, SINR_DB, at["float"]["worst_khz"], f"{at['float']['worst_khz']:.0f} kHz", (25, 22), styles["float"]["color"])
    float_lost, fxp_lost = (100 * at[name]["lost"] for name in styles)
    mark(ax_lost, SINR_DB, fxp_lost, f"float {float_lost:.1f}%, CORDIC {fxp_lost:.1f}%", (30, 30), styles["fxp"]["color"])
    gap = max(abs(a["lost"] - b["lost"]) for a, b in zip(of["float"], of["fxp"]))
    finding = "the packet loss is the same" if gap == 0 else f"the packet loss changes by at most {100 * gap:.2f} points"
    headline(fig, f"CORDIC on the detector's r is less accurate, but {finding}")
    save_figure(fig, path, "error", "lost")


# Study: (packets, function returning the rows, function drawing the figure)
STUDIES = {
    "steps": (16000, study_steps, plot_steps),
    "products": (16000, study_products, plot_products),
    "receiver": (3000, study_receiver, plot_receiver),  # per SINR
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("study", nargs="*", choices=[*STUDIES, []], help="default: all")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    with Pool(args.jobs) as pool:
        for name in args.study or STUDIES:
            n_packets, study, draw = STUDIES[name]
            rows = study(pool, n_packets)
            save(args.out, f"cordic_{name}", rows, lambda path: draw(rows, path))


if __name__ == "__main__":
    main()
