"""Checks for cordic.py, and for the rough frequency offset that uses it."""

import cmath
import math

import numpy as np

from wifi_phy import AP, Channel
from wifi_phy.cordic import ATAN_TABLE_DEG, FRAC, compute_angle_float, compute_angle_fxp
from wifi_phy.params import N_SD
from wifi_phy.receiver import Receiver


def worst_error(angle_of, size):
    """Largest error in degrees over -90..90, for points of this magnitude."""
    points = [cmath.rect(size, math.radians(d)) for d in np.arange(-90, 90.1, 0.25)]
    return max(abs(angle_of(r) - math.degrees(cmath.phase(r))) for r in points)


def test_table():
    assert np.allclose(ATAN_TABLE_DEG, [math.degrees(math.atan(2.0**-i)) for i in range(12)])


def test_float_angle():
    assert worst_error(compute_angle_float, 1) < 0.03


def test_fxp_angle():
    """The detector's r is about 0.9 and at most 28.1. Overflow would raise an error."""
    for size, limit in ((0.6, 4), (1, 3), (4, 1.5), (28.1, 1)):
        assert worst_error(lambda r: compute_angle_fxp(r) / 2**FRAC, size) < limit
    assert isinstance(compute_angle_fxp(0.5 + 0.866j), int)


def test_fxp_rough_offset_has_the_right_sign_and_size():
    rng = np.random.default_rng(1)
    ap = AP(rng)
    for khz in (-300, -232, -50, 0, 50, 232, 300):
        channel = Channel(rng, sinr_db=40, cfo=khz / 20e3, phase=rng.uniform(0, 2 * np.pi))
        samples = channel.packet_transmission(ap.send(np.zeros(N_SD, int)))
        result = Receiver(fxp=True).receive(samples, 1, channel.packet_start)
        assert abs(result.rough_f * 20e3 - khz) < 20
