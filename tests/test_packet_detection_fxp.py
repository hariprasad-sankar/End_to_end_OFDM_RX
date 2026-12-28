"""Checks for packet_detection_fxp.py. Run from the project folder:

    python -m tests.test_packet_detection_fxp

or use pytest. Add --table to the command above to also print detection rates against floating point.
"""

import sys

import numpy as np

from wifi_phy import AP, STA, Channel
from wifi_phy.packet_detection import packet_detection
from wifi_phy.packet_detection_fxp import packet_detection_fxp, quantize
from wifi_phy.params import N_SD
from wifi_phy.receiver import Receiver

START = Channel(None).packet_start
CFO = Channel(None).cfo


def make_rx(rng, rms, snr_db, n=480):
    """Idle samples then the start of a packet, at the given rms, with noise on I and Q."""
    ap = AP(rng)
    packet = ap.send(ap.random_bits())
    packet = packet[:n] / np.sqrt(np.mean(np.abs(packet[:160]) ** 2))
    x = np.concatenate([np.zeros(START), packet]) * np.exp(1j * rng.uniform(0, 2 * np.pi))
    x = x * np.exp(-2j * np.pi * CFO * np.arange(x.size))
    noise = (rng.standard_normal(x.size) + 1j * rng.standard_normal(x.size)) / np.sqrt(2)
    return rms * (x + noise * 10 ** (-snr_db / 20))


def streaming(x, x_frac):
    """The same detector one sample at a time in plain integers, as hardware would
    run it, with running sums and a counter. Written separately as a cross-check."""
    xi, xq = (v.tolist() for v in quantize(x, x_frac))
    drop = 2 * x_frac - 6  # back to 6 fraction bits
    half = (1 << drop) >> 1
    terms, r_re, r_im, e, count = [], 0, 0, 0, 0
    for n in range(16, len(xi) - 2):
        i, q, i16, q16 = xi[n], xq[n], xi[n - 16], xq[n - 16]
        new = (i * i16 + q * q16, q * i16 - i * q16, i * i + q * q)
        old = terms[-16] if len(terms) >= 16 else (0, 0, 0)
        terms.append(new)
        r_re, r_im, e = r_re + new[0] - old[0], r_im + new[1] - old[1], e + new[2] - old[2]
        if len(terms) < 16:
            continue
        rr, ri, ee = ((v + half) >> drop for v in (r_re, r_im, e))
        r2, e2 = (rr**2 + ri**2 + 32) >> 6, (ee**2 + 32) >> 6
        count = count + 1 if 2 * r2 > e2 else 0
        if count == 32:
            return n - 31 - 31  # 31 to the window start, 31 to the first pass
    return None


def test_quantize():
    x = np.array([0, 0.0625, -0.0625, 0.25, 2, -2, -1]) + 0j
    assert quantize(x, 3)[0].tolist() == [0, 1, 0, 2, 7, -7, -7]
    assert quantize(x, 4)[0].tolist() == [0, 1, -1, 4, 15, -15, -15]


def test_worst_case_does_not_overflow():
    # Largest |r|^2 and e^2 in Q11.6: 600.25 for 4-bit x, 791.02 for 5-bit x
    for x_frac, largest in ((3, 38416), (4, 50625)):
        _, r2, e2, _ = packet_detection_fxp(np.full(200, 1 + 1j), x_frac)
        assert r2.max() == e2.max() == largest


def test_silence_is_not_a_packet():
    assert packet_detection_fxp(np.zeros(500, complex))[0] is None


def test_noise_is_not_a_packet():
    rng = np.random.default_rng(5)
    for rms in (0.05, 0.125, 0.25, 0.5):
        noise = rng.standard_normal(400000).view(complex) * rms / np.sqrt(2)
        for x_frac in (3, 4):
            assert packet_detection_fxp(noise, x_frac)[0] is None


def test_matches_streaming():
    rng = np.random.default_rng(2)
    found = 0
    for k in range(300):
        x = make_rx(rng, (0.125, 0.25, 0.5)[k % 3], (8, 12, 20, 30)[k % 4])
        for x_frac in (3, 4):
            detected = packet_detection_fxp(x, x_frac)[0]
            found += detected is not None
            assert detected == streaming(x, x_frac)
    assert 0 < found < 600  # both outcomes were exercised


def test_finds_clean_packet():
    rng = np.random.default_rng(1)
    for _ in range(100):
        detected = packet_detection_fxp(make_rx(rng, 0.25, 30))[0]
        assert detected is not None and abs(detected - START) <= 16


def test_full_receiver():
    for seed in range(20):
        rng = np.random.default_rng(seed)
        ap = AP(rng)
        bits = ap.random_bits()
        channel = Channel(rng, sinr_db=60)
        samples = channel.packet_transmission(ap.send(bits))
        result = STA(fxp=True).receive(samples, bits.size // N_SD, channel.packet_start)
        assert np.array_equal(result.bits, bits)


def test_works_at_any_frequency_offset():
    """Rounding each product instead of the sums fails this at some angles of r."""
    rng = np.random.default_rng(6)
    ap = AP(rng)
    packet = ap.send(ap.random_bits())[:480]
    for angle in (0, 66, -66, 180):  # of r, in degrees
        channel = Channel(rng, sinr_db=12, cfo=-angle / 360 / 16)
        hits = 0
        for _ in range(300):
            x, _ = Receiver().agc(channel.packet_transmission(packet), channel.packet_start)
            detected = packet_detection_fxp(x)[0]
            hits += detected is not None and abs(detected - channel.packet_start) <= 16
        assert hits / 300 > 0.88


def print_table(n=1000):
    rng = np.random.default_rng(7)
    print("\nDetection rate (%), within 16 samples of the true start")
    print(f"{'rms':>6} {'SNR':>5} {'float':>7} {'4-bit x':>8} {'5-bit x':>8}")
    for rms in (0.5, 0.25, 0.125):
        for snr in (12, 15, 20, 30):
            hits = np.zeros(3)
            for _ in range(n):
                x = make_rx(rng, rms, snr)
                for k, d in enumerate(
                    (
                        packet_detection(x)[0],
                        packet_detection_fxp(x, x_frac=3)[0],
                        packet_detection_fxp(x, x_frac=4)[0],
                    )
                ):
                    hits[k] += d is not None and abs(d - START) <= 16
            a, b, c = 100 * hits / n
            print(f"{rms:>6} {snr:>5} {a:>7.1f} {b:>8.1f} {c:>8.1f}")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok ", name)
    if "--table" in sys.argv:
        print_table()
