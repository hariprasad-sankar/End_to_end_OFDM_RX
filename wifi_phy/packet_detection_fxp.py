"""Fixed-point packet detector: a bit-accurate model of packet_detection() in packet_detection.py.

Design and reasons: design/packet_detector_fxp_design.md. Every signal is a signed 2's
complement integer. Qm.n has m integer bits including the sign and n fraction bits,
so the stored integer is value * 2^n. Formats for the 5-bit input:

    x  Q1.4    p, q  Q2.8    sums  Q6.8    r, e  Q6.6    |r|^2, e^2  Q11.6

x is rounded and clipped. The products and the sums of 16 are exact. The sums are then
rounded once to give r and e; rounding each product instead would add 16 small errors
in the same direction and bias the test. The squares are rounded as well. All rounding
is to nearest, with halves going up.
"""

import numpy as np

X_FRAC = 4  # fraction bits of x; x has 1 + X_FRAC bits
R_FRAC = 6  # fraction bits of r and e
SQ_FRAC = 6  # fraction bits of |r|^2 and e^2
WINDOW = 16  # STS period and sum length
RUN = 32  # passes in a row that declare a packet


def quantize(x, frac=X_FRAC):
    """Round I and Q to Q1.frac integers, clipped symmetrically (+-15 for Q1.4)."""
    limit = 2**frac - 1

    def one(v):
        return np.clip(np.floor(v * 2**frac + 0.5), -limit, limit).astype(np.int64)

    return one(x.real), one(x.imag)


def _fits(v, bits, name):
    """Return v, or raise if any value needs more than `bits` signed bits."""
    if v.size and (v.min() < -(2 ** (bits - 1)) or v.max() >= 2 ** (bits - 1)):
        raise OverflowError(f"{name} does not fit in {bits} bits")
    return v


def _round_off(v, shift):
    """Drop the last `shift` bits, rounding to nearest (halves go up)."""
    return (v + (1 << (shift - 1))) >> shift if shift > 0 else v


def window_sums(x, x_frac=X_FRAC, r_frac=R_FRAC):
    """Return (r_re, r_im, e) for every window, as integers with r_frac fraction bits.

    r[n] is the sum of x[k+16] conj(x[k]) for k = n..n+15, and e[n] is the energy.
    """
    xi, xq = quantize(x, x_frac)
    i, q, i16, q16 = xi[WINDOW:], xq[WINDOW:], xi[:-WINDOW], xq[:-WINDOW]

    # p = x[n] conj(x[n-16]) and q = |x[n]|^2, exact
    p_frac = 2 * x_frac
    p_re = _fits(i * i16 + q * q16, 2 + p_frac, "p")
    p_im = _fits(q * i16 - i * q16, 2 + p_frac, "p")
    energy = _fits(i * i + q * q, 2 + p_frac, "q")

    # Sums of 16, exact, then rounded to r_frac fraction bits. As in the float version,
    # the last two windows are dropped.
    r_frac = min(r_frac, p_frac)
    ones = np.ones(WINDOW, np.int64)

    def window_sum(v, name):
        total = _fits(np.convolve(v, ones, "valid")[:-2], 6 + p_frac, f"sum of {name}")
        return _fits(_round_off(total, p_frac - r_frac), 6 + r_frac, name)

    return window_sum(p_re, "r"), window_sum(p_im, "r"), window_sum(energy, "e")


def packet_detection_fxp(x, x_frac=X_FRAC, r_frac=R_FRAC):
    """Return (detected, r2, e2, passed) for AGC output x (full scale +-1).

    detected is the first index of the first RUN passes in a row, or None, with the
    same indexing as packet_detection(). r2 and e2 are Q11.6 integers.
    """
    r_re, r_im, e = window_sums(x, x_frac, r_frac)

    # Squares, rounded from 2 * r_frac fraction bits to SQ_FRAC
    shift = 2 * min(r_frac, 2 * x_frac) - SQ_FRAC
    r2 = _fits(_round_off(r_re * r_re + r_im * r_im, shift), 11 + SQ_FRAC, "|r|^2")
    e2 = _fits(_round_off(e * e, shift), 11 + SQ_FRAC, "e^2")

    # |r| / e > sqrt(1/2) = 0.707, squared: a 1-bit shift and no multiplier
    passed = (r2 << 1) > e2
    runs = np.flatnonzero(np.convolve(passed, np.ones(RUN, int), "valid") == RUN)
    return (int(runs[0]) if runs.size else None), r2, e2, passed
