"""BER after each receiver fix: frequency estimate, pilot tracking, channel
estimate, fine sync.

    python -m sweeps.tracking                 # 20 to 5 dB, 2000 packets per point
    python -m sweeps.tracking --packets 200   # quicker, noisier

All versions decode the same received samples, with the fixed-point detector and a random
channel phase. Only packets found within DET_WINDOW samples of the true start count.
Results go to results/ as a CSV file, and as a figure if matplotlib is installed.
"""

import argparse
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sweeps.output import RESULTS, save
from sweeps.plot_style import INK, MUTED, headline, mark, new_figure, save_figure, style_axes
from sweeps.sinr import DET_WINDOW, theory_ber
from wifi_phy import AP, Channel
from wifi_phy.params import ACTIVE_BINS, L_SEQ, N_FFT, N_LTS, N_LTS_GUARD, N_SD, N_STS, to_fft_order
from wifi_phy.receiver import Receiver

KEY_SINR = 20  # marked in the figure for the first two versions
LOW_SINR = 9  # and for the others
OLD_SEARCH, OLD_TOL = 10, 0.01  # settings of the fine sync used before


class PairSync(Receiver):
    """The fine sync used before: LTS symbol 1 against symbol 2, with no rough frequency
    correction. The cyclic prefix makes every early shift match, so the last shift
    within OLD_TOL of the best is used."""

    def rough_freq_est(self, rx, detected):
        return 0.0

    def packet_sync(self, rx, coarse_start):
        shifts = np.arange(-OLD_SEARCH, OLD_SEARCH + 1)
        metric = np.zeros(shifts.size)
        for i, s in enumerate(shifts):
            ref = coarse_start + s + N_STS + N_LTS_GUARD
            if ref < 0 or ref + 2 * N_FFT > rx.size:
                continue
            first = rx[ref : ref + N_FFT]
            second = rx[ref + N_FFT : ref + 2 * N_FFT]
            r = np.sum(first * second.conj())
            e = np.sum(np.abs(first) ** 2)
            if e > 0:
                metric[i] = np.abs(r) / e
        best = np.flatnonzero(metric >= metric.max() - OLD_TOL)[-1]
        return coarse_start + int(shifts[best]), shifts, metric


class OneLts(PairSync):
    """The channel estimate used before: the first LTS symbol only."""

    def channel_estimation(self, rx, ltf_start):
        first = ltf_start + N_LTS_GUARD
        h = np.zeros(N_FFT, complex)
        y = np.fft.fft(rx[first : first + N_FFT])
        h[ACTIVE_BINS] = y[ACTIVE_BINS] / to_fft_order(L_SEQ)[ACTIVE_BINS]
        return h


class OldReceiver(OneLts):
    """The frequency estimate used before: the mean of imag(x[n] / x[n+64])."""

    def freq_offset_est(self, rx, ltf_start):
        lts = rx[ltf_start + N_LTS_GUARD : ltf_start + N_LTS]
        return np.mean((lts[:N_FFT] / lts[N_FFT:]).imag) / (2 * np.pi * N_FFT)


VERSIONS = {
    "before": OldReceiver(fxp=True, pilot_tracking=False),
    "estimate": OneLts(fxp=True, pilot_tracking=False),
    "tracking": OneLts(fxp=True),
    "channel": PairSync(fxp=True),
    "sync": Receiver(fxp=True),
}
STYLES = {
    "before": dict(color="#f47230", marker="s", ls="--", label="Before"),
    "estimate": dict(color="#257de0", marker="o", ls="-", label="1. Better frequency estimate"),
    "tracking": dict(color="#f2a600", marker="D", ls="--", label="2. Plus pilot tracking"),
    "channel": dict(color="#d6409f", marker="v", ls="-.", label="3. Plus both LTS symbols for H"),
    "sync": dict(color="#00b894", marker="^", ls="-", label="4. Plus rough CFO and known LTS (now)"),
}


def run_point(job):
    """Return one row: BER and share of damaged packets for each version."""
    sinr_db, n_packets, seed = job
    rng = np.random.default_rng(seed)
    ap = AP(rng)
    found, errors, damaged = 0, dict.fromkeys(VERSIONS, 0), dict.fromkeys(VERSIONS, 0)
    for _ in range(n_packets):
        channel = Channel(rng, sinr_db, phase=rng.uniform(0, 2 * np.pi))
        bits = ap.random_bits()
        samples = channel.packet_transmission(ap.send(bits))
        try:
            results = {
                name: rx.receive(samples, bits.size // N_SD, channel.packet_start)
                for name, rx in VERSIONS.items()
            }
        except RuntimeError:  # nothing detected, or detected far too late
            continue
        if abs(results["before"].detected - channel.packet_start) > DET_WINDOW:
            continue
        found += 1
        for name, result in results.items():
            wrong = np.count_nonzero(result.bits != bits)
            errors[name] += wrong
            damaged[name] += wrong > 0
    row = dict(sinr_db=sinr_db, packets=n_packets, found=found)
    for name in VERSIONS:
        row[f"ber_{name}"] = errors[name] / (found * bits.size) if found else ""
        row[f"damaged_{name}"] = damaged[name] / found if found else ""
    return row | dict(theory_ber=theory_ber(sinr_db))


def plot(rows, path):
    fig, (ax_ber, ax_packets) = new_figure(2, (14, 5.6))
    rows = [row for row in rows if row["found"]]
    sinr = [row["sinr_db"] for row in rows]
    for name, style in STYLES.items():
        # A log axis cannot show 0, so points without any error are left out.
        points = [(r["sinr_db"], r[f"ber_{name}"]) for r in rows if r[f"ber_{name}"] > 0]
        ax_ber.plot(*zip(*points), lw=2, ms=6, **style)
        ax_packets.plot(sinr, [100 * r[f"damaged_{name}"] for r in rows], lw=2, ms=6, **style)
    fine = np.linspace(min(sinr), max(sinr), 200)
    ax_ber.plot(fine, [theory_ber(s) for s in fine], color=MUTED, lw=2, ls=":", label="Theory, ideal receiver")
    ax_ber.set_yscale("log")
    ax_ber.set_ylim(1e-7, 1.5)
    style_axes(ax_ber, "SINR (dB)", "Bit error rate, detected packets only")
    style_axes(ax_packets, "SINR (dB)", "Detected packets with any bit wrong (%)")
    ax_packets.set_ylim(-3, 105)
    for ax in (ax_ber, ax_packets):
        ax.set_xticks(sinr)
    ax_ber.legend(frameon=False, labelcolor=INK, loc="upper right", bbox_to_anchor=(1, 0.62))

    key = next((row for row in rows if row["sinr_db"] == KEY_SINR), None)
    if key:
        for name, offset in (("before", (-60, 22)), ("estimate", (-60, -32))):
            ber = key[f"ber_{name}"]
            if ber:
                mark(ax_ber, KEY_SINR, ber, f"{ber:.2f}", offset, STYLES[name]["color"], "right")
        for name, offset in (("before", (-5, 45)), ("estimate", (-40, -28))):
            share = 100 * key[f"damaged_{name}"]
            mark(ax_packets, KEY_SINR, share, f"{share:.0f}%", offset, STYLES[name]["color"], "right")
    low = next((row for row in rows if row["sinr_db"] == LOW_SINR), None)
    if low:
        for name, offset in (("tracking", (28, 30)), ("sync", (-35, -5))):
            share = 100 * low[f"damaged_{name}"]
            side = "left" if offset[0] > 0 else "right"
            mark(ax_packets, LOW_SINR, share, f"{share:.0f}%", offset, STYLES[name]["color"], side)
        if low["ber_sync"]:
            for name, offset in (("tracking", (30, 18)), ("sync", (-45, -22))):
                ber = low[f"ber_{name}"]
                side = "left" if offset[0] > 0 else "right"
                mark(ax_ber, LOW_SINR, ber, f"{ber:.0e}", offset, STYLES[name]["color"], side)
        headline(
            fig,
            f"With all four fixes, {100 * low['damaged_sync']:.0f}% of the detected packets have"
            f" wrong bits at {LOW_SINR} dB, instead of {100 * low['damaged_before']:.0f}%",
        )
    save_figure(fig, path, "ber", "damaged")


def main():
    parser = argparse.ArgumentParser(description="BER after each receiver fix")
    parser.add_argument("--start", type=int, default=20, help="first SINR in dB")
    parser.add_argument("--stop", type=int, default=5, help="last SINR in dB")
    parser.add_argument("--packets", type=int, default=2000, help="packets per SINR")
    parser.add_argument("--jobs", type=int, default=6, help="processes to use")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    jobs = [(s, args.packets, s + 1000) for s in range(args.start, args.stop - 1, -1)]
    with Pool(args.jobs) as pool:
        rows = pool.map(run_point, jobs, chunksize=1)
    print(f"{'SINR':>5} {'found':>6} | BER: " + " ".join(f"{n:>9}" for n in VERSIONS) + f" {'theory':>9}")
    for r in rows:
        bers = [r[f"ber_{name}"] for name in VERSIONS] + [r["theory_ber"]]
        print(f"{r['sinr_db']:>5} {r['found']:>6} |      " + " ".join(f"{b:>9.2e}" if b != "" else f"{'-':>9}" for b in bers))

    save(args.out, "tracking_sweep", rows, lambda path: plot(rows, path))


if __name__ == "__main__":
    main()
