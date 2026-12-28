"""End-to-end 802.11-style OFDM link: AP -> channel -> STA.

    python main.py               # with channel impairments and noise
    python main.py --no-noise    # ideal channel
    python main.py --sinr 20     # SINR in dB (default 30)
    python main.py --fxp         # use the fixed-point packet detector
    python main.py --plot        # also show the figures (needs matplotlib)

Python port of matlab/main.m. Indices are 0-based here, so MATLAB sample 101 is
sample 100.
"""

import argparse

import numpy as np

from wifi_phy import AP, STA, Channel
from wifi_phy.channel import NOISE_DB
from wifi_phy.params import N_SD
from wifi_phy.receiver import SYNC_BACKOFF


def main():
    parser = argparse.ArgumentParser(description="End-to-end OFDM link simulation")
    parser.add_argument(
        "--no-noise", action="store_true", help="skip the channel impairments and noise"
    )
    parser.add_argument("--fxp", action="store_true", help="use the fixed-point packet detector")
    parser.add_argument("--sinr", type=float, default=30, help="SINR in dB (default 30)")
    parser.add_argument("--seed", type=int, help="random seed, for repeatable runs")
    parser.add_argument("--plot", action="store_true", help="show the figures")
    args = parser.parse_args()

    rng = np.random.default_rng(args.seed)
    ap, channel, sta = AP(rng), Channel(rng, args.sinr), STA(fxp=args.fxp)

    bits = ap.random_bits()
    packet = ap.send(bits)

    samples = result = None
    if args.no_noise:
        rx_bits, symbols = sta.rx.receive_ideal(packet)
    else:
        samples = channel.packet_transmission(packet)
        result = sta.receive(samples, bits.size // N_SD, channel.packet_start)
        rx_bits, symbols = result.bits, result.symbols
        print(f"SINR: {channel.sinr_db:g} dB (signal {channel.scale_db:g} dB, noise {NOISE_DB} dB)")
        print(f"AGC gain: {result.agc_gain:.3g}")
        print(f"Packet detected near sample: {result.detected}")
        print(f"Rough frequency offset, from the STS: {result.rough_f:.6g} cycles/sample")
        print(f"Fine sync edge: {result.edge} (actual start {channel.packet_start})")
        print(f"Decoding from sample: {result.start} ({SYNC_BACKOFF} before the edge)")
        print(f"Total frequency offset, with the LTS: {result.delta_f:.6g} cycles/sample")

    errors = np.count_nonzero(rx_bits != bits)
    print(f"Bit errors: {errors} of {bits.size}")
    print(f"Success rate: {1 - errors / bits.size:.4f}")

    if args.plot:
        from wifi_phy.plots import plot_results

        plot_results(packet, symbols, errors, bits.size, channel, samples, result)


if __name__ == "__main__":
    main()
