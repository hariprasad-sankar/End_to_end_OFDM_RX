"""Fine sync before and after: where the start lands, and packet errors against the CFO.

    python -m sweeps.sync                 # 9 dB SINR, offsets from 0 to 400 kHz
    python -m sweeps.sync --packets 200   # quicker, noisier

Before: LTS symbol 1 against symbol 2. Now: a rough frequency correction from the STS,
then the received LTS against the known one. Both decode the same received samples, with
the fixed-point detector and a random channel phase. Results go to results/ as CSV files,
and as a figure if matplotlib is installed.
"""

import argparse
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from sweeps.output import RESULTS, save
from sweeps.plot_style import INK, MUTED, headline, mark, new_figure, save_figure, style_axes
from sweeps.sinr import DET_WINDOW
from sweeps.tracking import PairSync
from wifi_phy import AP, Channel
from wifi_phy.params import N_SD
from wifi_phy.receiver import Receiver

SAMPLE_RATE_KHZ = 20e3
WORST_KHZ = 232  # 802.11a: 20 ppm per radio, so 40 ppm of 5.8 GHz
OFFSETS_KHZ = (0, 50, 100, 140, 170, 200, 232, 300, 400)
VERSIONS = {"before": PairSync(fxp=True), "now": Receiver(fxp=True)}
STYLES = {
    "before": dict(color="#f47230", marker="s", ls="--", label="Before: LTS 1 against LTS 2"),
    "now": dict(color="#00b894", marker="^", ls="-", label="Now: rough CFO, then known LTS"),
}


def run_point(job):
    """Return (offset, {version: start errors}, {version: packets with wrong bits})."""
    khz, sinr_db, n_packets, seed = job
    rng = np.random.default_rng(seed)
    ap = AP(rng)
    starts, damaged = {name: [] for name in VERSIONS}, dict.fromkeys(VERSIONS, 0)
    for _ in range(n_packets):
        channel = Channel(rng, sinr_db, cfo=khz / SAMPLE_RATE_KHZ, phase=rng.uniform(0, 2 * np.pi))
        bits = ap.random_bits()
        samples = channel.packet_transmission(ap.send(bits))
        try:
            results = {
                name: rx.receive(samples, bits.size // N_SD, channel.packet_start)
                for name, rx in VERSIONS.items()
            }
        except RuntimeError:  # nothing detected, or detected far too late
            continue
        if abs(results["now"].detected - channel.packet_start) > DET_WINDOW:
            continue
        for name, result in results.items():
            starts[name].append(result.edge - channel.packet_start)
            damaged[name] += not np.array_equal(result.bits, bits)
    return khz, starts, damaged


def plot(starts, rows, sinr_db, path):
    fig, (ax_start, ax_cfo) = new_figure(2, (14, 5.6))
    errors = np.arange(-20, 21)
    for name, width, alpha in (("now", 0.95, 0.5), ("before", 0.95, 1)):
        share = [100 * np.mean(np.array(starts[name]) == e) for e in errors]
        ax_start.bar(errors, share, width, color=STYLES[name]["color"], alpha=alpha, label=STYLES[name]["label"])
    for name, text in (("now", "now"), ("before", "before")):
        exact = 100 * np.mean(np.array(starts[name]) == 0)
        mark(ax_start, 0, exact, f"{text}: {exact:.0f}% exact", (30, -14), STYLES[name]["color"])
    style_axes(ax_start, "Fine sync result minus true start (samples)", "Where the start lands (% of detected packets, all offsets)")
    ax_start.set_ylim(0, 108)
    ax_start.legend(frameon=False, labelcolor=INK, loc="upper left")

    khz = [row["cfo_khz"] for row in rows]
    for name, style in STYLES.items():
        ax_cfo.plot(khz, [100 * row[f"damaged_{name}"] for row in rows], lw=2, ms=6, **style)
    style_axes(ax_cfo, "Frequency offset (kHz)", "Detected packets with any bit wrong (%)")
    ax_cfo.set_ylim(-3, 112)
    ax_cfo.axvline(WORST_KHZ, color=MUTED, lw=1.2, ls=":")
    ax_cfo.text(WORST_KHZ + 5, 50, f"802.11a worst case,\n{WORST_KHZ} kHz", color=MUTED)
    worst = next((row for row in rows if row["cfo_khz"] == WORST_KHZ), None)
    if worst:
        for name, offset in (("before", (25, -28)), ("now", (25, 28))):
            share = 100 * worst[f"damaged_{name}"]
            mark(ax_cfo, WORST_KHZ, share, f"{share:.0f}%", offset, STYLES[name]["color"])
        headline(
            fig,
            f"The receiver now works at any 802.11a frequency offset: {100 * worst['damaged_now']:.0f}% of"
            f" packets have wrong bits at {WORST_KHZ} kHz, not {100 * worst['damaged_before']:.0f}%"
            f" ({sinr_db:g} dB SINR)",
        )
    save_figure(fig, path, "start", "damaged")


def main():
    parser = argparse.ArgumentParser(description="Fine sync before and after")
    parser.add_argument("--sinr", type=float, default=9, help="SINR in dB")
    parser.add_argument("--packets", type=int, default=1000, help="packets per offset")
    parser.add_argument("--jobs", type=int, default=6, help="processes to use")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()

    parts = 4
    jobs = [
        (khz, args.sinr, args.packets // parts, 100 * k + part)
        for k, khz in enumerate(OFFSETS_KHZ)
        for part in range(parts)
    ]
    with Pool(args.jobs) as pool:
        results = pool.map(run_point, jobs, chunksize=1)
    starts = {name: [e for _, s, _ in results for e in s[name]] for name in VERSIONS}
    rows = []
    for khz in OFFSETS_KHZ:
        mine = [(s, d) for k, s, d in results if k == khz]
        found = sum(len(s["now"]) for s, _ in mine)
        row = dict(cfo_khz=khz, sinr_db=args.sinr, found=found)
        for name in VERSIONS:
            row[f"exact_{name}"] = sum(s[name].count(0) for s, _ in mine) / found
            row[f"damaged_{name}"] = sum(d[name] for _, d in mine) / found
        rows.append(row)
        print("  ".join(f"{k}={v:.4g}" for k, v in row.items()))
    for name, errors in starts.items():
        print(f"{name}: {len(errors)} packets, start error {min(errors)} to {max(errors)}")

    save(args.out, "sync_sweep", rows, lambda path: plot(starts, rows, args.sinr, path))


if __name__ == "__main__":
    main()
