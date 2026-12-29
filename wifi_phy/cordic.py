import numpy
import math

import math

# Radians (recommended for CORDIC / math operations)
ATAN_TABLE_RAD = [
    0.785398163397,
    0.463647609001,
    0.244978663127,
    0.124354994547,
    0.062418809996,
    0.031239833430,
    0.015623728620,
    0.007812341060,
    0.003906230132,
    0.001953122516,
    0.000976562190,
    0.000488281211,
]

# Degrees
ATAN_TABLE_DEG = [
    45.0,
    26.56505118,
    14.03624347,
    7.12501635,
    3.57633437,
    1.78991061,
    0.89517371,
    0.44761417,
    0.22381050,
    0.11190568,
    0.05595289,
    0.02797645,
]


def compute_angle_float(r):
    N_ITER = 12
    x0, y0 = r.real, r.imag
    current_iter = 0
    xi, yi = x0, y0
    zi = 0
    si = 1
    while current_iter < N_ITER:
        if yi > 0:
            si = -1
        else:
            si = 1
        xold = xi
        xi = xi - si * (2 ** (-current_iter)) * yi
        yi = yi + si * (2 ** (-current_iter)) * xold
        zi = zi - si * ATAN_TABLE_DEG[current_iter]
        current_iter += 1

    return zi


# Fixed-point formats: a value v is stored as the integer v * 2^6
FRAC = 6
X_BITS = 13  # Q7.6: x grows by up to 1.65, so it needs 1 more bit than r
Y_BITS = 12  # Q6.6, same as r
Z_BITS = 14  # Q8.6, degrees: z can reach 99.9, and Q7.6 stops at 64
N_ITER_FXP = 7  # the last turn is 0.9 degrees

ATAN_TABLE_FXP = [math.floor(a * 2**FRAC + 0.5) for a in ATAN_TABLE_DEG]


def fits(v, bits):
    """Return v, or raise if it does not fit in a signed number of this many bits."""
    if not -(2 ** (bits - 1)) <= v < 2 ** (bits - 1):
        raise OverflowError(f"{v} does not fit in {bits} bits")
    return v


def compute_angle_fxp(r, n_iter=N_ITER_FXP):
    """Return the angle of r as a Q8.6 integer: degrees * 64.

    r is Q6.6. Everything in the loop is an integer, and uses only shifts, adds and the
    table. Works for angles up to +-99 degrees, which is +-340 kHz for the rough CFO.
    """
    xi = fits(math.floor(r.real * 2**FRAC + 0.5), Y_BITS)
    yi = fits(math.floor(r.imag * 2**FRAC + 0.5), Y_BITS)
    zi = 0
    for i in range(n_iter):
        xold = xi
        if yi > 0:  # si = -1: turn clockwise
            xi = xi + (yi >> i)
            yi = yi - (xold >> i)
            zi = zi + ATAN_TABLE_FXP[i]
        else:  # si = +1: turn counterclockwise
            xi = xi - (yi >> i)
            yi = yi + (xold >> i)
            zi = zi - ATAN_TABLE_FXP[i]
        fits(xi, X_BITS)
        fits(yi, Y_BITS)
        fits(zi, Z_BITS)
    return zi


if __name__ == "__main__":
    r = 0.5 + 0.866j
    z = compute_angle_float(r)
    print(z)
    print(compute_angle_fxp(r) / 2**FRAC)
