"""Step-by-step figures for the link."""

import matplotlib.pyplot as plt
import numpy as np

from .packet_detection import DET_RUN, DET_THRESHOLD, packet_detection
from .params import ACTIVE_BINS, DATA_BINS, N_FFT, N_LTS, N_LTS_GUARD, N_STS, PILOT_BINS, TX_SCALE
from .receiver import SYNC_BACKOFF


def plot_results(packet, symbols, errors, n_bits, channel, rx=None, result=None):
    """One figure, one subplot per processing step, in order. Each title gives
    the step and, on the second line, its key result."""
    plt.rcParams["axes.grid"] = True
    plt.rcParams["axes.titlesize"] = 10
    if rx is None:
        fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), layout="constrained")
        ax_sts, ax_spec, ax_const = axes
    else:
        fig, axes = plt.subplots(3, 3, figsize=(15, 12), layout="constrained")
        (
            ax_sts,
            ax_spec,
            ax_det,
            ax_metric,
            ax_sync,
            ax_cfo,
            ax_hmag,
            ax_hph,
            ax_const,
        ) = axes.ravel()
    fig.suptitle("OFDM link, step by step", fontweight="bold")

    # 1. Transmitter: preamble
    ax_sts.plot(np.abs(packet[:N_STS]))
    ax_sts.set(
        title="1. TX: short training sequence (STS)\n10 repeats of 16 samples",
        xlabel="Sample",
        ylabel="Magnitude",
    )

    # 2. Transmitter: data symbol spectrum
    ax_spec.plot(np.abs(np.fft.fft(packet[-N_FFT:])))
    ax_spec.set(
        title=f"2. TX: spectrum of one OFDM symbol\n"
        f"{DATA_BINS.size} data + {PILOT_BINS.size} pilot bins, rest null",
        xlabel="FFT bin",
        ylabel="Magnitude",
    )

    if rx is not None:
        _, r, e, det_metric = packet_detection(rx)
        detected, edge, start = result.detected, result.edge, result.start
        view = slice(0, min(500, r.size))

        # 3. Detection: self-correlation and energy
        ax_det.plot(np.abs(r[view]), label="|r| (16-sample self-correlation)")
        ax_det.plot(e[view], "--", label="e (energy)")
        ax_det.set(
            title="3. RX detection: |r| and e\n|r| rises to meet e during the STS",
            xlabel="Sample",
        )
        ax_det.legend(fontsize=8)

        # 4. Detection: metric and threshold
        ax_metric.plot(det_metric[view], label="|r| / e")
        ax_metric.axhline(
            DET_THRESHOLD, color="C3", ls="--", label=f"threshold {DET_THRESHOLD:.3f}"
        )
        ax_metric.axvline(detected, color="C2", ls=":", label=f"detected {detected}")
        ax_metric.set(
            title=f"4. RX detection: |r| / e > {DET_THRESHOLD:.3f} for {DET_RUN} samples\n"
            f"Packet detected at sample {detected}",
            xlabel="Sample",
            ylim=(0, 1.3),
        )
        ax_metric.legend(fontsize=8, loc="lower right")

        # 5. Fine sync: received LTS vs the known LTS
        shifts, sync_metric = result.sync_shifts, result.sync_metric
        s_edge = edge - detected
        ax_sync.stem(shifts, sync_metric)
        ax_sync.stem(
            [s_edge], [sync_metric[shifts == s_edge][0]], linefmt="C3", markerfmt="C3o"
        )
        ax_sync.set(
            title=f"5. RX fine sync: received LTS vs known LTS\n"
            f"Edge s = {s_edge:+d} -> start {edge}; decode from {start} "
            f"({SYNC_BACKOFF} early)",
            xlabel=f"Shift s from detected sample {detected}",
            ylabel="Correlation magnitude",
        )

        # 6. Frequency offset: per-sample estimates from the two LTS symbols
        ltf_start = start + N_STS
        lts = rx[ltf_start + N_LTS_GUARD : ltf_start + N_LTS]
        per_sample = (lts[:N_FFT] / lts[N_FFT:]).imag / (2 * np.pi * N_FFT)
        ax_cfo.plot(per_sample, ".", label="per-sample estimate")
        ax_cfo.axhline(result.delta_f, color="C3", label="used, STS and LTS")
        ax_cfo.set(
            title=f"6. RX frequency offset from LTS\n"
            f"delta_f = {result.delta_f:.4g} cycles/sample (channel {channel.cfo:g})",
            xlabel="Sample in LTS symbol",
            ylabel="Cycles/sample",
        )
        ax_cfo.legend(fontsize=8)

        # 7-8. Channel estimate
        h = result.h
        mag = np.abs(h[ACTIVE_BINS]).mean()
        true_mag = TX_SCALE * channel.scale * result.agc_gain
        bins = np.arange(1, 27)
        slope, offset = np.polyfit(bins, np.unwrap(np.angle(h[bins])), 1)
        early = -slope * N_FFT / (2 * np.pi)
        ax_hmag.plot(np.abs(h))
        ax_hmag.set(
            title=f"7. RX channel estimate: magnitude\nmean |H| = {mag:.3g} "
            f"(channel and AGC {true_mag:.3g})",
            xlabel="FFT bin",
        )
        ax_hph.plot(np.angle(h))
        ax_hph.set(
            title=f"8. RX channel estimate: phase\n"
            f"phase {np.angle(np.exp(1j * offset)):.2f} rad (channel {channel.phase:.2f}); "
            f"slope = window {early:.1f} samples early",
            xlabel="FFT bin",
            ylabel="Radians",
        )

    # 9. Decision
    points = symbols[DATA_BINS].ravel()
    ax_const.scatter(points.real, points.imag, s=6, alpha=0.5)
    ax_const.set(
        title=f"9. {'RX equalized' if rx is not None else 'Received'} data symbols "
        f"(BPSK)\nBit errors {errors} of {n_bits} "
        f"(success {1 - errors / n_bits:.4f})",
        xlabel="I",
        ylabel="Q",
        xlim=(-1.5, 1.5),
        ylim=(-1.5, 1.5),
        aspect="equal",
    )
    plt.show()
